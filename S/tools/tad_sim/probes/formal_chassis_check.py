"""回读已关闭试跑中 S 发送的底盘模式。无 ROS 节点或写操作。"""
from collections import Counter
import json
from pathlib import Path

from formal import PLAN,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file
from view_messages import CDR

TOPIC = '/chassis/state'


def read(record,at):
    require(record['source']=='S.tx' and record['type']=='std_msgs/msg/UInt8MultiArray'
            and record['observed_sdk_ms']==at,'底盘模式来源或时间')
    c = CDR(record['cdr_zlib'])
    require((c.num(),c.num(),c.num())==(0,0,1),'底盘模式数组布局')
    mode = c.num('B')
    require(c.i==len(c.data),'底盘模式尾部')
    return mode


RISK = ('/up_control_stop','/up_control_stop_all','/trouble/diagnose')


def scalar(record,at,topic):
    require(topic in RISK,'未知标量话题')
    bits = 16 if topic==RISK[-1] else 8
    require(record['source']=='S.tx' and record['type']==f'std_msgs/msg/UInt{bits}'
            and record['observed_sdk_ms']==at,'标量来源或时间')
    c = CDR(record['cdr_zlib'])
    value = c.num('H' if bits==16 else 'B')
    require(len(c.data) in (bits//8,4),'标量消息长度')
    c.finish()
    return value


def check(*,risk=False):
    root = ROOT.parent/PILOT/'runs'
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'试跑索引')
    records = []
    for token,v in sorted(reviews.items(),key=lambda p:p[1]['slot']):
        if v['slot'] in (19,27):
            continue
        require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'活动库')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and run.manifest['campaign']['slot']==v['slot'] and
                v['audit']=='verified' and run.manifest['mode']=='pilot','试跑身份')
        stream = []
        changes = []
        topics = (TOPIC,)+RISK if risk else (TOPIC,)
        extra = {k:[] for k in topics[1:]}
        for i,f in enumerate(run.frames({'wire:'+k for k in topics})):
            t = f['sdk_ms']
            entries = f.get('wire',{}).get(TOPIC,[])
            require(i*50==t==f['sim_ms'] and len(entries)==1,'底盘发送数或时钟 '+str((v['slot'],i,len(entries))))
            msg, = entries
            mode = read(msg,t)
            for k in extra:
                signal, = f['wire'][k]
                require(not extra[k] or extra[k][-1][1]<signal['sequence'],'风险序号')
                extra[k].append((t,signal['sequence'],scalar(signal,t,k)))
            require(not stream or msg['sequence']>stream[-1][1],'发送序号倒退')
            if stream and mode!=stream[-1][2]:
                changes.append(dict(ms=t,mode=mode))
            stream.append((t,msg['sequence'],mode))
        require(stream,'空底盘流')
        records.append(dict(slot=v['slot'],token=token,manifest=digest_file(run.path/'manifest.json'),
            frames=len(stream),modes=Counter(str(z[2]) for z in stream),changes=changes,stream=digest(stream)))
        if risk:
            records[-1]['risk'] = {k:dict(counts=Counter(str(r[2]) for r in vs),digest=digest(vs))
                                   for k,vs in extra.items()}
    require(len(records)==27,'试跑数量')
    return dict(plan=PLAN,records=records,formal_executed=0,scope='试跑 S.tx，不证明 LP 实收或人工接管。')


if __name__=='__main__':
    import sys
    print(json.dumps(check(risk=sys.argv[1:]==['--risk']),ensure_ascii=False,indent=2))
