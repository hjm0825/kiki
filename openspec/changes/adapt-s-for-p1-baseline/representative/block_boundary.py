"""S08 只读复核。原始日志消费范围、两路主机时间与 SDK 回执必须同时吻合。"""
from datetime import datetime,timedelta,timezone
import re

from review_index import check,digest,read,sha

ZONE=timezone(timedelta(hours=8))


def bounds(root,token,slot,stamp,*,clock_limits=None):
    # 保留已有三元返回及原末帧口径。新观测复核另取两路样本各自的统计。
    offsets=[]
    channels={}
    for name,labels in (('pressure',['mono_ns','wall_ns']),('native-waits',['monotonic_ns','wall_ns'])):
        doc=read(root/name/f'{slot}-{token}.json')
        samples=doc['samples']
        check(doc['token']==token and doc['slot']==slot and doc['stage']==root.name and doc['columns'][:2]==labels
              and samples[0][0]<stamp<samples[-1][0] and all(a[0]<b[0] for a,b in zip(samples,samples[1:])),
              '两路时钟未覆盖同次末帧')
        if clock_limits is not None:
            check(all(type(mono) is int and type(wall) is int for mono,wall,*_ in samples),
                  f'{name} 缺少整数纳秒时钟')
            values=[wall-mono for mono,wall,*rest in samples]
            channels[name]=dict(samples=len(samples),first_mono_ns=samples[0][0],last_mono_ns=samples[-1][0],
                                min_sample_upper_ns=min(values),max_sample_upper_ns=max(values))
        offsets.extend(wall-mono for mono,wall,*rest in samples)
    if clock_limits is not None:
        check(isinstance(clock_limits,dict) and not clock_limits,'两路时钟旁证必须传空字典')
        clock_limits.update(channels)
    return stamp+min(offsets),stamp+max(offsets),len(offsets)


def verify(run,reported,counts,indices):
    from recording_storage import open_binary,logs
    from pilot_readback import decode
    topic='/nav_error_code'
    received=[]
    for frame in run.frames({'motion','navigation','decision','wire:'+topic}):
        for r in frame.get('wire',{}).get(topic,[]):
            check(r['source']=='S.monitor' and r['type']=='std_msgs/msg/Int16'
                  and r['observed_sdk_ms']<=frame['sim_ms'] and r['clock']=='raw_only','导航错误码来源')
            received.append((decode(r).data,r['sequence'],r['monotonic_ns']))
    end=frame['monotonic_ns']
    cut=frame['planning_log_read']['offset']
    root=run.path.parents[4]
    lo,hi,n=bounds(root,run.run_id,run.manifest['campaign']['slot'],end)
    check(reported['stamp']==end and reported['end_ms']==frame['sim_ms']==run.manifest['last_ms']
          and reported['offset']==cut and digest(received)==reported['errors_sha256'],'末帧或错误码原件错位')
    file,=logs(run.path,'glog/*/move_base/move_base_2*')
    with open_binary(run.path,'native-planning.log') as stream:
        native=stream.read()
    with open_binary(run.path,str(file.relative_to(run.path))) as stream:
        lines=stream.read().split(b'\n')
    check(0<cut<len(native) and native[cut-1]==10 and len(native)-cut==reported['tail_bytes']
          and sha(native[cut:])==reported['tail_sha256'],'规划日志末帧读取位置或尾部原件不同')
    codes=[]
    waits=[]
    times=[]
    mirrored=[]
    start=datetime.fromtimestamp(lo/1e9,ZONE)
    for line_no,raw in enumerate(lines,1):
        if not re.search(rb'move_base\.cpp:(3226|3227|3274|3299)\] ',raw):
            continue
        date=next(day for day in (start,start+timedelta(days=1),start-timedelta(days=1))
                  if day.strftime('%m%d')==raw[1:5].decode())
        h,m,s=map(int,raw[6:14].split(b':'))
        stamp=int(date.replace(hour=h,minute=m,second=s,microsecond=0).timestamp())*10**9+int(raw[15:21])*1000
        check(stamp+1000<lo or stamp>hi+1000,'主机时钟无法区分末帧前后')
        if stamp>hi:
            times.append((line_no,stamp,raw))
        else:
            check(not times,'收尾日志时钟倒序')
            if b'error_code:' in raw:
                codes.append(int(raw.split(b'error_code:')[-1]))
            if b'error_obstacle_stop' in raw:
                waits.append(line_no)
        mirrored.append(raw)
    def mirror(part):
        return [line.split(b'] ',1)[1] for line in part.split(b'\n')
                if line.startswith(b'[move_base-') and re.search(rb'move_base\.cpp:(3226|3227|3274|3299)\] ',line)]
    check(times and mirror(native[:cut])==mirrored[:-len(times)] and mirror(native[cut:])==mirrored[-len(times):],
          '日志消费边界与两路时钟分段不一致')
    later=[(line,stamp) for line,stamp,raw in times if b'error_obstacle_stop' in raw]
    check(later and len(later)==reported['after_calls']==len(indices)-len(counts)
          and later[0][0]==reported['first_line'] and later[-1][0]==reported['last_line']
          and sum(b'error_code:' in r for _,_,r in times)==reported['after_cycles']
          and sum(b'and replan globalpath' in r for _,_,r in times)==reported['after_sleep']
          and codes==[x[0] for x in received] and len(codes)==reported['cycles']
          and len(waits)==reported['observed']==len(counts)==codes.count(4),'窗口内分支、回调和错误码错位')
    seq=[]
    used=0
    for code,order,clock in received:
        seq.append((order,clock))
        if code==4:
            seq.append((counts[used]['sequence'],counts[used]['monotonic_ns']))
            used+=1
    check(all(a[0]<b[0] and a[1]<b[1]<=end for a,b in zip(seq,seq[1:])),'等待与错误码回执交错')
    return dict(calls=len(later),pairs=n,cut=cut,wall_bounds_ns=[lo,hi],
                first_after_ns=later[0][1]-hi,last_after_ns=later[-1][1]-lo,
                observed=len(counts),error_codes=len(codes),proof=digest(reported))


def original():
    from block_review import one
    from history import read_run
    from review_index import EVIDENCE,source_directory
    root=source_directory('s-q11-dpi40csk')
    proof=read(EVIDENCE/'position-4246.json')
    run=read_run(root/'S/runs/tad-sim/runs',proof['original'])
    trace=read(EVIDENCE/'wait-count-4246.json')
    replay=read(root/'verified/replay-4246.json')
    check(run.locked and run.status=='complete' and run.manifest['campaign']['slot']==proof['slot']==4246
          and proof['platform']==proof['algorithm']=='证据不足' and digest(proof)==replay['proof']
          and digest(trace)==proof['trace'] and proof['original']==replay['token']==run.run_id,
          '4246 旁证与原判或身份错配')
    report=one(3682,run,trace,replay)
    check(digest(report)=='8e5fc8ed6c9151e150dc1e2cd294703ed7f2971abf4b79690fc95bfef72e9563',
          '4246 窗口、等待及停稳复算变化')
    return dict(source=root.name,slot=4246,token=run.run_id,proof=digest(proof),report=report)


if __name__=='__main__':
    import argparse
    import json
    from review_index import HERE
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--save',action='store_true')
    args=cli.parse_args()
    path=HERE/'wait-4246.json'
    result=original()
    if args.save and not path.exists():
        with path.open('x',encoding='utf8') as stream:
            json.dump(result,stream,ensure_ascii=False,allow_nan=False,indent=2)
            stream.write('\n')
    check(digest(read(path))==digest(result),'4246 窗外日志复算凭证不同')
    print(result['report']['after_frame'])
