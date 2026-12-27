"""从两帧执行回执按场次、任务和序号反查加加速度峰值对应的 C1 指令。"""
import json
import math

from formal import BATCH, require
from release_store import digest_file


CMD='/sim/control_cmd'
APPLIED='/sim/applied_control'
STATUS='/sim/tracker_status'
FIELDS=('throttle','brake','steer')


def _samples(run,channel,start,end):
    data=run.channel(channel,start,end)
    require(data['status']=='ok' or (channel=='wire:'+STATUS and data['status']=='unavailable'),
            '缺少原始通道 '+channel)
    for row in data['samples']:
        require(not row['gaps'] and start<=row['sim_ms']<=end,'通道缺帧或时刻')
        yield row


def _wire(run,topic,start,end,decode):
    for sample in _samples(run,'wire:'+topic,start,end):
        for rec in sample['value']:
            require(rec['source']==('S.tx' if topic==APPLIED else 'S.rx'),'收发方向 '+topic)
            yield sample['sim_ms'],rec,decode(rec)


def resolve(peak,control,applied,commands,statuses,epoch,task):
    """即使同帧已收到下一条状态，也只引用实际采用的指令。缺状态时留空。"""
    t=peak['ms']
    c=control['control']
    a=applied
    seq=c['sequence']
    require((a.scene_epoch,a.task_id,a.applied_frame)==(epoch,task,1+t//50)
            and (a.source_sequence,a.accepted,a.reason)==(seq,c['accepted'],c['reason'])
            and all(getattr(a,k)==c[k] for k in FIELDS)
            and all(c[k]==peak[k] for k in ('sequence','accepted','brake','throttle'))
            and control['tracker_reason']==peak['tracker'],'峰值帧执行回执或记录不符')
    out=dict(ms=t,accepted=a.accepted,sequence=seq,brake=a.brake,throttle=a.throttle,
             gate=a.reason,latest=control['tracker_reason'],matched=None)
    if not a.accepted:
        return out
    key=(epoch,task,seq)
    matches=commands.get(key,[])
    require(len(matches)==1,'实际采用的控制指令缺失或重复')
    at,ms,cmd=matches[0]
    require(at<=t and ms==c['sdk_source_ms'] and 0<=t-ms
            and all(getattr(cmd,k)==getattr(a,k) for k in FIELDS),'采用的控制指令时刻或施加量')
    out.update(command_ms=ms,command_frame_ms=at)
    seen=statuses.get(key,[])
    require(len(seen)<=1,'相同控制序号有多条跟踪状态')
    if seen:
        frame,observed,s=seen[0]
        require(isinstance(s['reason'],str) and s['reason'] and math.isfinite(s['sim_time']),
                '跟踪状态或时刻')
        out.update(matched=s['reason'],status_frame_ms=frame,observed_ms=observed,
                   status_sim_s=s['sim_time'],trajectory_s=s.get('trajectory_stamp'))
    return out


def check(run,peaks):
    from pilot_readback import decode,stamp
    token=run.run_id
    entry=peaks['entry']
    module=json.loads((run.path/'module-readback.json').read_bytes())
    epoch=module['epoch']
    task=token+'/1'
    require(run.locked and run.status=='complete' and run.manifest['mode']=='formal'
            and entry['campaign']==run.manifest['campaign'] and entry['campaign']['batch']==BATCH
            and entry['manifest']==digest_file(run.path/'manifest.json')
            and token==peaks['token']==module['token']==module['parameters']['c1_control/task_id']
            and epoch==module['parameters']['c1_control/scene_epoch'],'实录身份或场次')
    left,right=peaks['jerk_pair']
    a,b=left['ms'],right['ms']
    require(a+50==b==peaks['metrics']['jerk']['ms'] and 0<=a<b<=run.manifest['last_ms'],
            '加加速度相邻帧')
    start,end=max(0,a-500),min(run.manifest['last_ms'],b+500)
    commands,statuses,receipts={},{},{}
    for t,row,msg in _wire(run,CMD,start,b,decode):
        ms=stamp(msg.header.stamp)-row['clock_origin_ms']
        require(ms==row['sdk_ms'],'指令时钟')
        commands.setdefault((msg.scene_epoch,msg.task_id,msg.sequence),[]).append((t,ms,msg))
    for t,row,msg in _wire(run,STATUS,start,end,decode):
        s=json.loads(msg.data)
        key=(s['scene_epoch'],s['task_id'],s['sequence'])
        statuses.setdefault(key,[]).append((t,row['observed_sdk_ms'],s))
    for t,row,msg in _wire(run,APPLIED,a,b,decode):
        require(t==row['sdk_ms']==stamp(msg.header.stamp)-row['clock_origin_ms']
                and t not in receipts,'执行回执重复或时钟不符')
        receipts[t]=msg
    controls=list(_samples(run,'control',a,b))
    require([x['sim_ms'] for x in controls]==[a,b] and set(receipts)=={a,b}
            and all(x['source']=='S.control' for x in controls),'峰值两帧不全')
    pair=[resolve(p,c['value'],receipts[p['ms']],commands,statuses,epoch,task)
          for p,c in zip((left,right),controls)]
    return dict(entry=entry,token=token,epoch=epoch,task=task,window_ms=[start,end],pair=pair)
