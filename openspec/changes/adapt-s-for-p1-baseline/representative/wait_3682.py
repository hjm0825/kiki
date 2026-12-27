"""只读复核 3682。原判不变，用控制分支、错误码与消息三路定位首次误报。"""
import argparse
from collections import Counter
import json
import re

import block_review
from review_index import HERE,EVIDENCE,read,source_directory,digest,check


def decisions(path):
    from recording_storage import logs,open_log
    source,=logs(path,'glog/*/move_base/move_base_2*')
    pairs=[]
    command=None
    with open_log(path,source) as stream:
        for n,line in enumerate(stream,1):
            a=re.search(r'compute_velocity_command:([01]) setlimitok:([01])\s*$',line)
            if a:
                check(command is None,'上一轮未配对错误码')
                command=(n,a[1]=='1' and a[2]=='1')
            b=re.search(r'move_base.cpp:3227\] error_code:(-?\d+)\s*$',line)
            if b:
                check(command is not None,'错误码缺计算分支')
                pairs.append((*command,int(b[1])))
                command=None
    check(command is None and len(pairs)==1670,'控制周期数不符')
    return pairs


def compare(commands,errors,counts):
    check(len(commands)==len(errors) and [m[2] for m in commands]==[m[2] for m in errors],
          '导航错误码与计算日志不符')
    for a,b in zip(errors,errors[1:]):
        check(a[0]<b[0] and a[1]<b[1],'错误码顺序异常')
    items=[]
    differences=[]
    reset=None
    index=0
    for i,(line,ok,code) in enumerate(commands):
        if ok:
            index=0
            reset=line
        if code!=4:
            continue
        k=len(items)
        check(not ok and k<len(counts),'等待与控制成功混用或缺回调')
        item=counts[k]
        check(errors[i][0]<item['sequence'] and errors[i][1]<item['monotonic_ns']
              and item['branch_index']==index,'等待消息顺序或组内计数错位')
        items.append([line,reset,errors[i][0],item['sequence'],index])
        if (k+1)//10!=item['point'][1]:
            differences.append(dict(ordinal=k+1,within=index+1,reset_line=reset,error_sequence=errors[i][0],
                                    expected_by_old_reader=(k+1)//10,**item))
        index+=1
    check(len(items)==len(counts),'多余等待回调')
    return items,differences


def collect():
    from history import read_run
    from pilot_readback import decode
    root=source_directory('s-q11-lbh8_hsj')
    proof=read(EVIDENCE/'position-3682.json')
    run=read_run(root/'S/runs/tad-sim/runs',proof['original'])
    trace=read(EVIDENCE/'wait-count-3682.json')
    replay=read(root/'verified/replay-3682.json')
    check(run.locked and run.status=='complete' and run.manifest['campaign']['slot']==proof['slot']==3682
          and proof['platform']==proof['algorithm']=='证据不足' and digest(proof)==replay['proof']
          and digest(trace)==proof['trace'] and proof['original']==replay['token']==run.run_id,
          '3682 旁证与原判或身份错配')
    report=block_review.one(3682,run,trace,replay)
    _,groups,indices=block_review.counter_log(run.path)
    errors=[]
    counts=[]
    topic='/nav_error_code'
    for frame in run.frames({'motion','wire:'+topic,'wire:'+block_review.COUNT}):
        wire=frame.get('wire',{})
        for msg in wire.get(topic,[]):
            check(msg['source']=='S.monitor' and msg['type']=='std_msgs/msg/Int16'
                  and msg['clock']=='raw_only' and msg['observed_sdk_ms']<=frame['sim_ms'],'导航错误码来源')
            errors.append((msg['sequence'],msg['monotonic_ns'],decode(msg).data))
        for msg in wire.get(block_review.COUNT,[]):
            check(len(counts)<len(indices),'额外回调')
            counts.append(block_review.count_item(msg,decode(msg),frame['sim_ms'],indices[len(counts)][1]))
    block_review.callback_order(counts,indices)
    commands=decisions(run.path)
    items,diffs=compare(commands,errors,counts)
    check(digest(counts)==report['counts'] and report['groups']==groups
          and Counter(x[2] for x in errors)=={0:380,4:1290}
          and len(diffs)==950 and (diffs[0]['ordinal'],diffs[0]['within'],diffs[0]['sequence'])==(10,8,25271)
          and diffs[0]['stamp_ms']==41000 and diffs[0]['frame_ms']==41050
          and diffs[0]['point']==[5000.,0.,5000.],'等待计数首个误报或实录覆盖不同')
    return dict(source=root.name,slot=3682,token=run.run_id,proof=digest(proof),
                cycles=len(commands),command_digest=digest(commands),error_digest=digest(errors),
                error_counts=Counter(str(x[2]) for x in errors),paired=digest(items),
                old_disagreements=len(diffs),old_first=diffs[0],old_digest=digest(diffs),report=report)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--save',action='store_true')
    args=cli.parse_args()
    path=HERE/'wait-3682.json'
    data=collect()
    if args.save and not path.exists():
        with path.open('x',encoding='utf8') as stream:
            json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)
            stream.write('\n')
    check(digest(read(path))==digest(data),'独立复算内容变化')
    print(data['cycles'],data['error_counts'],data['old_disagreements'],data['old_first']['sequence'])
