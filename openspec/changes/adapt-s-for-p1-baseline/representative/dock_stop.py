"""3518 与独立诊断 4229 的许可早于换段。分别核实控制授权、规划故障及区域许可。"""
import argparse
from collections import Counter
import json
import math

from diagnostic_review import inspect
from narrow_review import extents
from permit_review import GLOBAL,REGIONAL,REPLY,messages
from review_index import EVIDENCE,HERE,check,digest,read,sha,source_directory

SOURCE='s-q11-lx78f4s3'
SLOT=3518
DIAGNOSTIC=4229
SOURCES={SLOT:SOURCE,DIAGNOSTIC:'s-q11-70ywb3rd'}


def navigation(trace):
    signal,change,*tail=trace
    check(signal.get('topic')==REGIONAL and signal['area']=='s_23' and signal['zone']==23
          and signal['run'] and not signal['wait'] and change['curve_end']=='localcurve end. currentcurve_ 1, curvenum 2'
          and tail and all(q.get('check')=='wait' for q in tail)
          and all(a['line']<b['line'] for a,b in zip(trace,trace[1:])), '回调、换段和等待顺序异常')
    return dict(callback=signal,curve_end=change,first_wait=tail[0],last_wait=tail[-1],waits=len(tail))


def evidence_logs(run):
    from formal_permit_conflict import callbacks
    from recording_storage import logs,open_log
    root=run.path
    file,=logs(root,'glog/move_base*')
    with open_log(root,file) as stream:
        trace=list(callbacks(stream))
    nav=dict(navigation(trace),file=str(file.relative_to(root)),trace_sha256=digest(trace))
    detail={}
    for name,patterns in [('move_base',{
            'regional':'robot_area_id: s_23, msg_id: s_23, traffic_wait: 0, traffic_run_: 1',
            'change':'Switching to next curve: 2','denied':'instop point no traffic allow',
            'allowed':'traffic allow run'}),
            ('local_path_planner',{'invalid':'ERRORCODE034 [障碍检测路径无效] resolution=0.05, effective_size=599, near_idx=598',
             'hold':'[规划保持] reason=3','zero100':'computeVelocityCommands失败, 已发布零速轨迹: error_code=100,',
             'zero4':'computeVelocityCommands失败, 已发布零速轨迹: error_code=4,'})]:
        path,=logs(root,'glog/*/'+name+'/*')
        hits={k:[] for k in patterns}
        with open_log(root,path) as stream:
            for i,line in enumerate(stream,1):
                for key,needle in patterns.items():
                    if needle in line:
                        hits[key].append(i)
        detail[name]=dict(file=str(path.relative_to(root)),hits=hits)
    events=detail['move_base']['hits']
    call,=events['regional']
    change,=events['change']
    check(call<change<events['denied'][0] and not events['allowed']
          and len(events['denied'])==nav['waits'],'独立导航日志不相符')
    errors=detail['local_path_planner']['hits']
    count=1 if run.manifest['campaign']['slot']==DIAGNOSTIC else 2
    check(len(errors['zero4'])==count and len(errors['invalid'])==12 and len(errors['hold'])==len(errors['zero100'])==11
          and errors['invalid'][0]<errors['hold'][0]<errors['zero100'][0],'路径末端与规划故障记录变化')
    return dict(navigation=nav,modules=detail)


def separate(d):
    diagnostic=d['slot']==DIAGNOSTIC
    planner=[item for item in d['severe'] if item['module']=='local_planner']
    fault=[v for v in planner if any(a['code']=='100' for a in v['active'])]
    stale=[v for v in planner if v not in fault]
    latest=d['final']['local_planner']
    issue,=latest['active']
    check(d['slot'] in SOURCES and latest['health']=='FAULT' and issue['code']=='100'
          and len(fault)==(242 if diagnostic else 243)
          and len(stale)==(3 if diagnostic else 0)
          and all(v['ms']<fault[0]['ms'] and len(v['active'])==1 and
                  v['active'][0]['code']=='WORK_PROGRESS_STALE' and v['active'][0]['id'] in d['first_inactive']
                  for v in stale) and
          all(v['instance']==latest['instance'] and v['active']==[issue] for v in fault)
          and fault[-1]['sequence']==latest['sequence'] and len(d['work_stalls'])==(5 if diagnostic else 2)
          and set(d['work_stalls'])==set(d['first_inactive']),'持续规划故障和已恢复事件混淆')
    return dict(fault=issue,first=fault[0]['ms'],last=fault[-1]['ms'],snapshots=len(fault),
                by_module=dict(Counter(v['module'] for v in d['severe'])),frames=len({v['ms'] for v in d['severe']}),
                active_codes=dict(Counter(q['code'] for v in d['severe'] for q in v['active'])),
                first_inactive=d['first_inactive'],emergency=d['emergency_messages'])


def read_motion(run):
    snap=run.manifest['snapshot']
    area=snap['business']['elements']
    check(snap['business_sha256']==digest(snap['business']) and area['A']['zone']==23 and
          area['A']['entries']=={'entry1':'A1'} and area['A1']['area']=='A' and area['A1']['points']==[[190.,370.]]
          and area['A']['points']==[[180.,367.],[210.,367.],[210.,373.],[180.,373.]],'许可实际区域改变')
    shape=extents(snap['ego_geometry'])
    packets={k:[] for k in (REGIONAL,REPLY,GLOBAL)}
    rows=[]
    checks=[]
    for i,f in enumerate(run.frames({'motion','control','navigation',*('wire:'+k for k in packets)})):
        t=f['sim_ms']
        check(t==i*50==f['sdk_ms'] and not f['collision'] and f['navigation']['task']==run.run_id+'/1','帧、任务或碰撞错误')
        for k,items in packets.items():
            items.extend(dict(ms=t,observed=at,raw=raw) for at,raw in messages(f,k))
        for e in f['navigation']['checks']:
            if e['kind'] in ('allow','wait'):
                check(t==e['read_ms'] and e['kind']=='wait','实收等待时刻或放行异常')
                checks.append(t)
        c=f['control']
        front=max(f['x']+a*math.cos(f['yaw'])-b*math.sin(f['yaw'])
                  for a in (shape['front'],-shape['rear']) for b in (shape['left'],-shape['right']))
        rows.append(dict(ms=t,x=f['x'],y=f['y'],speed=f['speed'],front=front,
                         throttle=c['throttle'],brake=c['brake'],accepted=c['accepted']))
    signal,=packets[REGIONAL]
    reply,=packets[REPLY]
    slot=run.manifest['campaign']['slot']
    sent,frames,waits,first,last={3518:(41800,3647,1143,61500,182250),
                                  4229:(36750,3648,1155,62700,182300)}[slot]
    check(not packets[GLOBAL] and signal['raw']==reply['raw'] and signal['raw']['point']['x']==23
          and signal['ms']==reply['ms']==sent and signal['ms']<=reply['observed']<=reply['ms'],'单发许可和回显不符')
    check(len(rows)==frames and len(checks)==waits and checks[0]==first and checks[-1]==last,'等待回执或帧数不全')
    return rows,dict(signal=signal,reply=reply,first_wait=checks[0],last_wait=checks[-1],waits=len(checks))


def motion(rows,send,slot=SLOT):
    entry=next(i for i,r in enumerate(rows) if r['x']>=180.)
    check(entry and rows[entry-1]['x']<180. and all(180.<=r['x']<190. and 367.<=r['y']<=373.
          for r in rows[entry:]),'入区后后轴越线或多次访问')
    stop=next(i for i in range(entry+20,len(rows)) if all(abs(r['speed'])<=.05 for r in rows[i-20:i+1]))
    drive=next(r for r in rows[stop:] if r['accepted'] and r['throttle']>0)
    moving=next(r for r in rows[stop:] if abs(r['speed'])>.05)
    furthest=max(r['front'] for r in rows if r['ms']<=send)
    check(rows[stop]['ms']+5000==send and drive['ms']<moving['ms']<send and furthest<190.,
          '单发时刻与许可前的运动不符')
    start,count,denied={3518:(60400,2439,[149300,149350,149400]),4229:(61650,2415,[])}[slot]
    tail=rows[start//50:]
    check(rows[start//50-1]['speed']>.05 and len(tail)==count and
          all(v['speed']==v['throttle']==0 and v['brake']==1 and v['x']==tail[0]['x'] for v in tail) and
          [v['ms'] for v in tail if not v['accepted']]==denied and
          all(v['accepted'] for v in tail[-658:]),'静止制动或第二段拒控错误')
    return dict(entry=rows[entry],confirmed=rows[stop],drive=drive,moving=moving,front_max_through_send=furthest,
                at_send=rows[send//50],stopped=tail[0],stationary_frames=len(tail),last=rows[-1],
                control_and_motion=digest(rows))


def verify(slot=SLOT):
    from history import read_run
    source=SOURCES[slot]
    origin=source_directory(source)
    ck=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    rec,=[r for r in ck['records'] if r['slot']==slot]
    run=read_run(origin/'S/runs/tad-sim/runs',rec['token'])
    diag=inspect(source,slot)
    if slot==SLOT:
        check(ck['recovery']['slot']==SLOT and ck['recovery']['retry']==4228,'原始停派或补测关联不符')
    else:
        sibling,=[r for r in ck['records'] if r['slot']==SLOT]
        original=read_run(source_directory(SOURCE)/'S/runs/tad-sim/runs',sibling['token'])
        campaign=run.manifest['campaign']
        check(campaign['kind']=='diagnostic' and campaign['rep']==1 and run.run_id!=original.run_id
              and campaign['cid']==original.manifest['campaign']['cid']
              and read(origin/f'verified/replay-{slot}.json')['platform']=='通过','独立诊断身份或平台结果不符')
    check(diag==read(HERE/f'diagnostics-{slot}.json') and diag['record']==rec and run.locked and
          run.manifest['campaign']['slot']==slot and run.run_id==rec['token'] and
          sha((run.path/'manifest.json').read_bytes())==rec['manifest_sha256'],'复核身份、告警或台账不符')
    rows,traffic=read_motion(run)
    alarms=separate(diag)
    if slot==SLOT:
        check([e['ms'] for e in alarms['emergency']]==[2550,2650] and
              all(rows[e['ms']//50]['speed']==0 and rows[e['ms']//50]['brake']==1 for e in alarms['emergency']),
              '紧停轨迹与实测运动不符')
    else:
        a,b,c=rows[27650//50:27750//50+1]
        check([e['ms'] for e in alarms['emergency']]==[27650,27750] and a['speed']>.05 and a['throttle']>0
              and all(v['accepted'] and v['brake']==1 and v['speed']==0 for v in (b,c)),
              '诊断紧停与下步实际制动不符')
        alarms['emergency_window']=[a,b,c]
    evidence=evidence_logs(run)
    check(evidence['navigation']['waits']==traffic['waits']+int(slot==SLOT),'已入帧与原日志等待总数不符')
    return dict(source=source,record=rec,alarms=alarms,traffic=traffic,
                motion=motion(rows,traffic['signal']['ms'],slot),logs=evidence)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save',action='store_true')
    parser.add_argument('--slot',type=int,choices=tuple(SOURCES),default=SLOT)
    args=parser.parse_args()
    report=verify(args.slot)
    out=HERE/f'dock-stop-{args.slot}.json'
    if args.save and not out.exists():
        with out.open('x',encoding='utf-8') as stream:
            json.dump(report,stream,ensure_ascii=False,allow_nan=False,indent=2)
            stream.write('\n')
    check(report==read(out),'月台许可停派原件变化')
    print(report['record']['slot'],report['motion']['front_max_through_send'],report['alarms']['active_codes'])
