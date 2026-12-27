"""Q26 仅核实末帧之后的 move_base 日志。窗口内缺失或跨界不清仍停派。"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re

from formal import digest, require
from recording_storage import logs, open_binary


CODE='/nav_error_code'
# 冻结 P1 的四行依次为控制结果、错误码、等待入口和每十次日志。
LINE=re.compile(rb'^I(\d{4} \d\d:\d\d:\d\d\.\d{6}) +\d+ move_base\.cpp:(3226|3227|3274|3299)\] (.*)$')
ZONE=timezone(timedelta(hours=8))


def branch_rows(raw,*,native):
    rows=[]
    for n,line in enumerate(raw.split(b'\n'),1):
        if native:
            if not re.match(rb'^\[move_base-\d+\] ',line):
                continue
            line=line.split(b'] ',1)[1]
        match=LINE.fullmatch(line)
        if match:
            rows.append((n,line,int(match[2]),match[1].decode(),match[3]))
    return rows


def cycles(rows):
    """成功分支、错误码、等待入口和计数行不能在末帧边界两侧拆开。"""
    result=[]
    for line,raw,src,stamp,body in rows:
        if src==3226:
            require(re.fullmatch(rb'compute_velocity_command:[01] setlimitok:[01]',body),
                    '未知控制计算日志')
            result.append(dict(line=line,success=body==b'compute_velocity_command:1 setlimitok:1',
                               code=None,wait=None,sleep=False))
            continue
        require(result,'收尾跨越控制计算周期')
        q=result[-1]
        if src==3227:
            m=re.fullmatch(rb'error_code:(-?\d+)',body)
            require(m and q['code'] is None,'控制错误码内容或次序不符')
            q['code']=int(m[1])
        elif src==3274:
            require(q['code']==4 and not q['success'] and q['wait'] is None
                    and body==b'error_obstacle_stop','等待入口与控制分支不符')
            q['wait']=line
        else:
            require(q['wait'] and not q['sleep'] and
                    re.fullmatch(rb'sleep \d+ of 5000 seconds, and replan globalpath',body),
                    '等待计数行错位')
            q['sleep']=True
    require(all(q['code'] is not None and (q['code']==4)==bool(q['wait']) for q in result),
            '等待日志截断或缺失')
    return result


def partition(raw,glog,offset):
    require(type(offset) is int and 0<offset<len(raw) and raw[offset-1]==10,
            '末帧缺少完整的已读日志边界')
    before=branch_rows(raw[:offset],native=True)
    after=branch_rows(raw[offset:],native=True)
    rows=branch_rows(glog,native=False)
    require(before and after and [q[1] for q in rows]==[q[1] for q in before+after],
            '两份原始控制、错误与等待日志不符')
    return rows[:len(before)],rows[len(before):]


def align(prefix,errors,items):
    require(len(errors)==len(prefix) and [e[0] for e in errors]==[r['code'] for r in prefix],
            '已读控制周期与导航错误码原文不符')
    n=0
    previous=None
    for row,(code,seq,ns) in zip(prefix,errors):
        require(previous is None or previous[0]<seq and previous[1]<ns,'导航错误码或等待到达顺序不符')
        previous=seq,ns
        if row['wait']:
            require(code==4 and n<len(items),'等待分支缺少对应消息')
            rec=items[n]
            require(seq<rec['sequence'] and ns<rec['monotonic_ns'],'等待回调早于错误码')
            previous=rec['sequence'],rec['monotonic_ns']
            n+=1
    require(n==len(items),'已读分支和等待回调数量不符')


def wall_window(anchors,stamp,pre,post):
    # Journal 先采单调时钟、后取墙钟。启动前后偏移只用于定界，不移动仿真戳。
    offsets=[round(e['wall']*1e9)-e['ns'] for e in anchors]
    require(len(offsets)==2 and anchors[0]['ns']<anchors[1]['ns']<stamp,'派发时间锚点不足')
    return check_offsets(stamp,offsets,pre,post)


def check_offsets(stamp,offsets,pre,post):
    lo,hi=stamp+min(offsets),stamp+max(offsets)
    date=datetime.fromtimestamp(lo/1e9,ZONE)
    def ns(line):
        text=line[3]
        for days in (0,1,-1):
            day=date+timedelta(days=days)
            if day.strftime('%m%d')==text[:4]:
                t=datetime.strptime(str(day.year)+text,'%Y%m%d %H:%M:%S.%f').replace(tzinfo=ZONE)
                return int(t.timestamp())*10**9+t.microsecond*1000
        raise ValueError('等待日志日期错位')
    require(max(map(ns,pre))+1000<lo and min(map(ns,post))>hi+1000,
            '附加等待日志与末帧时序不清')
    return [lo,hi]


def monitor_offsets(root,slot,token,stamp):
    """两路采样在回读后才完整，取所有样本的时钟偏差范围，包含途中校时。"""
    from representative import read
    offsets=[]
    for name,clock in (('pressure','mono_ns'),('native-waits','monotonic_ns')):
        path=root/name/f'{slot}-{token}.json'
        require(not path.is_symlink() and path.resolve(strict=True)==root.resolve()/name/path.name,
                '末帧旁路时钟路径不符')
        doc=read(path)
        rows=doc['samples']
        require(doc['stage']==root.name and doc['slot']==slot and doc['token']==token
                and doc['columns'][:2]==[clock,'wall_ns'] and rows
                and all(type(a) is int and type(b) is int for a,b,*_ in rows)
                and rows[0][0]<stamp<rows[-1][0] and all(a[0]<b[0] for a,b in zip(rows,rows[1:])),
                '末帧缺少同车双路时钟覆盖')
        offsets.extend(wall-mono for mono,wall,*_ in rows)
    return offsets


def log_parts(path,offset):
    file,=logs(path,'glog/*/move_base/move_base_2*')
    with open_binary(path,'native-planning.log') as stream:
        raw=stream.read()
    with open_binary(path,str(file.relative_to(path))) as stream:
        glog=stream.read()
    before,after=partition(raw,glog,offset)
    return before,after,raw[offset:]


def verify_after(out,slot,token,waiting):
    from history import read_run
    tail=waiting['after_frame']
    stamp=tail['stamp']
    offsets=monitor_offsets(out,slot,token,stamp)
    run=read_run(out/'S/runs/tad-sim/runs',token)
    require(run.manifest['campaign']['slot']==slot and run.manifest['last_ms']==tail['end_ms'],
            '末帧与复核车次不符')
    before,after,unread=log_parts(run.path,tail['offset'])
    pre,post=cycles(before),cycles(after)
    later=[r['wait'] for r in post if r['wait']]
    require(len(unread)==tail['tail_bytes'] and sha256(unread).hexdigest()==tail['tail_sha256']
            and len(pre)==tail['cycles'] and len(post)==tail['after_cycles']
            and sum(bool(r['wait']) for r in pre)==tail['observed']==waiting['calls']
            and later and len(later)==tail['after_calls'] and later[0]==tail['first_line']
            and later[-1]==tail['last_line'] and sum(r['sleep'] for r in post)==tail['after_sleep'],
            '复核时末帧前后等待分支或日志原件变化')
    return check_offsets(stamp,offsets,before,after)


def boundary(run,items,total):
    from pilot_readback import decode
    from representative_guard import events
    path=run.path
    root=path.parents[4]
    slot=run.manifest['campaign']['slot']
    journal=events(root)
    i,=[j for j,e in enumerate(journal) if e['event']=='开始' and e['token']==run.run_id and e['slot']==slot]
    require(i>0 and journal[i-1]['event']=='发车写盘检查' and journal[i-1]['ok'],'本次实录缺发车时间依据')
    errors=[]
    for frame in run.frames({'motion','navigation','decision','wire:'+CODE}):
        for r in frame.get('wire',{}).get(CODE,[]):
            require(r['type']=='std_msgs/msg/Int16' and r['source']=='S.monitor'
                    and r['clock']=='raw_only' and r['observed_sdk_ms']<=frame['sim_ms'],
                    '导航错误码来源不符')
            errors.append((decode(r).data,r['sequence'],r['monotonic_ns']))
    end=frame['planning_log_read']
    stamp=frame['monotonic_ns']
    require(frame['sim_ms']==run.manifest['last_ms'] and end['offset']<=end['transferred']
            and errors and errors[-1][2]<stamp and all(q['monotonic_ns']<stamp for q in items),
            '末帧或回调接收边界不符')
    before,after,unread=log_parts(path,end['offset'])
    pre,post=cycles(before),cycles(after)
    align(pre,errors,items)
    later=[row['wait'] for row in post if row['wait']]
    require(later and len(later)+len(items)==total,'收尾等待日志不足以解释差额')
    window=wall_window(journal[i-1:i+1],stamp,before,after)
    return dict(end_ms=frame['sim_ms'],stamp=stamp,wall_bounds_ns=window,offset=end['offset'],
                tail_bytes=len(unread),tail_sha256=sha256(unread).hexdigest(),
                cycles=len(pre),errors_sha256=digest(errors),observed=len(items),
                after_cycles=len(post),after_calls=len(later),first_line=later[0],last_line=later[-1],
                after_sleep=sum(q['sleep'] for q in post))
