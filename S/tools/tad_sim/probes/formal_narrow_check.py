"""Q21 直墙预检及三份已关闭试跑的独立解码，不能用于替代正式运行。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.adapter_core import Pose2D,map_to_base
from adapter.editable_world import box,ego_box
from adapter.visibility import View
from first_cases import observation
from first_trace import T100,sensor
from formal import digest,require,approved,PLAN,INITIAL
from formal_archive import ReadLedger
from formal_gate import DOCS,PILOT,_stamp
from formal_narrow import ORIGIN,ROAD,sections,inputs,matches,family,survey
import formal_passage
from formal_scene import BUNDLE
from history import read_run
from pilot import geometry,validate
from probes.formal_safety import scan
from probes.isolated import ROOT
from probes.formal_placement import placement
from release_store import digest_file
from site_map import SiteMap

DECISION='/local_decision/narrow_passage_markers'
PLANNER='/local_planner/narrow_entry_marker'
PATH='/local_planner/narrow_safe_centerline'
TOPICS=(DECISION,PLANNER,PATH)


def read(path):
    return json.loads(path.read_bytes())


def observed(frame):
    """比较帧上对象与点云边界，不把送出的观测等同为 P1 的回执。"""
    ids,counts,objects,cloud=sensor(frame)
    pose=Pose2D(frame['x'],frame['y'],frame['yaw'])
    require(set(ids)<={o['id'] for o in frame['objects']},'非真值对象')
    for item in objects:
        corners=[map_to_base(pair,pose) for pair in box(item)]
        require(all(-5.00001<=x<=25.00001 and -10.00001<=y<=10.00001 for x,y in corners),
                '录制对象出现视野以外的墙端')
    require(all(-5.00001<=v[0]<=25.00001 and -10.00001<=v[1]<=10.00001 for v in cloud),'点云超出视野')
    return dict(ms=frame['sim_ms'],ids=ids,counts=counts,
                objects=[{k:r[k] for k in ('id','x','y','length','width')} for r in objects])


def markers(topic,record,t):
    from pilot_readback import decode,stamp
    msg=decode(record)
    require(record['source']=='S.monitor' and 0<=record['observed_sdk_ms']<=t,'原始消息来源或接收帧')
    if topic==PATH:
        if not msg.poses:
            return
        points=[[p.pose.position.x,p.pose.position.y] for p in msg.poses]
        require(msg.header.frame_id in ('map','/map') and all(math.isfinite(x) for p in points for x in p),
                '中心线坐标系或位姿')
        header=msg.header
        key='lp_centerline'
        detail=dict(count=len(points),first=points[0],last=points[-1],points_sha256=digest(points))
    else:
        namespace,point_id=('narrow_passage',1) if topic==DECISION else ('narrow_entry',0)
        active={m.id:m for m in msg.markers if m.ns==namespace and m.action==0}
        if point_id not in active:
            return
        marker=active[point_id]
        header=marker.header
        require(marker.type==2 and 2 in active and header.frame_id in ('map','/map')
                and active[2].header==header,'入口标志与文本')
        label=active[2].text
        key='ld_entry' if topic==DECISION else 'lp_entry'
        ready=('PATH_READY' in label if topic==DECISION else label.startswith('entry READY '))
        require(ready or ('ATTRIBUTES_ONLY' in label if topic==DECISION else label.startswith('entry OBSERVING ')),
                '入口就绪状态不明确')
        detail=dict(point=[marker.pose.position.x,marker.pose.position.y],label=label,ready=ready)
    source=stamp(header.stamp)-record['clock_origin_ms']
    require(0<=source<=t,'算法消息源时刻')
    return key,dict(topic=topic,ms=t,source_ms=source,observed_ms=record['observed_sdk_ms'],
                    sequence=record['sequence'],payload_sha256=digest(record['cdr_zlib']),**detail)


def measure(run,row):
    """为固定直墙和旋转门洞提取观测、P1 输出和运动记录。无路径消息时保留缺口。"""
    ox,oy=ORIGIN
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    snap=run.manifest['snapshot']
    passage=None
    if formal_passage.supported(row):
        passage=formal_passage.Passage(row,snap['barriers'],shape)
    else:
        profile=sections(row)
        start,finish=profile[0][0],profile[-1][1]
        require([e['command'] for e in snap['barriers']]==[e['command'] for e in inputs(row)['barriers']],
                '预检与重放的实际墙体几何不符')
    marks={}
    first={}
    readbacks=Counter()
    speed=[]
    interior=[]
    def stream():
        for f in run.frames({'motion','control','world','decision','observation',*('wire:'+t for t in TOPICS)}):
            t=f['sim_ms']
            pose=SimpleNamespace(x=f['x'],y=f['y'],yaw=f['yaw'])
            poly=ego_box(pose,shape)
            front=max(x for x,_ in poly)-ox
            rear=min(x for x,_ in poly)-ox
            if passage:
                passage.observe(f)
                distance=passage.samples[-1]['front_to_entry_m']
                if passage.blind and passage.blind[-1]==t:
                    sample=observed(f)
                    interior.append(dict(ms=t,ids=sample['ids'],counts=sample['counts']))
            else:
                distance=start-front
            def mark(name):
                marks.setdefault(name,dict(ms=t,front_s_m=front,rear_s_m=rear,speed_mps=f['speed'],
                                 offset_m=pose.y-oy,yaw_rad=pose.yaw,front_to_entry_m=distance))
            if ('entry' in passage.marks if passage else front>=start):
                mark('gate_entry')
            if ('cleared' in passage.marks if passage else rear>finish):
                mark('passed')
            if not passage and front>=start and rear<=finish:
                speed.append(abs(f['speed']))
            if f['observation']['capture']['ids']:
                mark('visible')
            if abs(f['speed'])>.05:
                require(f['control']['accepted'] and f['outputs']['applied_task']==run.run_id+'/1','运动中拒控')
            for topic in TOPICS:
                for record in f.get('wire',{}).get(topic,[]):
                    readbacks[topic]+=1
                    reply=markers(topic,record,t)
                    if reply is None:
                        continue
                    k,details=reply
                    mark(k)
                    first.setdefault(k,details)
                    if details.get('ready'):
                        mark(k+'_ready')
                        first.setdefault(k+'_ready',details)
            yield f
    result=scan(stream(),bounds=(ox,ox+100,oy-3,oy+3),shape=shape,barriers=snap['barriers'],
                token=run.run_id,epoch=read(run.path/'module-readback.json')['epoch'])
    require(result['frames']==run.manifest['frame_count'] and set(readbacks)==set(TOPICS),'帧数或窄道通道缺失')
    extra={}
    if passage:
        speed=[abs(v['speed_mps']) for v in passage.transit]
        extra['passage']=passage.result(result,marks)
        extra['passage']['interior_observations']=interior
    samples=[]
    for t in sorted({p['ms'] for p in marks.values()}):
        sample=run.at(t,observed=True)
        require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==t,'窄通道关键帧')
        samples.append(observed(sample['frame']))
    return dict(sweep=result,markers=marks,algorithm=first,messages=readbacks,observations=samples,**extra,
                transit_speed_mps=dict(low=min(speed),high=max(speed),count=len(speed)) if speed else None)


def preflight(state):
    rows,_,_,_=approved(state)
    view=View(observation())
    site=SiteMap.load(state,BUNDLE)
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    tests=[]
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        geometry(site,row)
        entries=inputs(row)['barriers']
        profile=sections(row)
        a,b=profile[0][0],profile[-1][1]
        checkpoints=sorted({10,a-10,(a+b)/2,b+10,90}|({46,50,54} if b-a==40 else set()))
        sampled=[survey(row,view,s) for s in checkpoints]
        require(not sampled[0]['visible'] and not sampled[-1]['visible'] and any(p['visible'] for p in sampled),
                '视域对照')
        if family(row)=='长直通道':
            inside=[p for p in sampled if p['s_m'] in (46,50,54)]
            require(len(inside)==3 and all(len(p['visible'])==2 and p['occupied']>0 and p['cloud_points']>0
                    and all(abs(v['front_m']-25)<1.e-7 and abs(v['rear_m']+5)<1.e-7 for v in p['visible'])
                    for p in inside),'通道中段不应暴露入口或出口')
        tests.append(dict(cid=digest(row),condition=row['id'],clause=row['clause'],family=family(row),
                          positions=[3*i+j for j in (1,2,3)],profile=profile,barriers=entries,visibility=sampled,
                          placement=placement(row,shape)))
    require(len(tests)==99 and len({n for r in tests for n in r['positions']})==297,'直墙覆盖')
    # 视域采样使用几何真值。若初始动作被拒，不得当作成功的场景实测。
    rejected=[r['cid'] for r in tests if not r['placement']['accepted']]
    return dict(scope=Counter(p['family'] for p in tests),survey=tests,plan=PLAN,bundle=BUNDLE,
                initialized=len(tests)-len(rejected),rejected=rejected,
                road=ROAD,origin=list(ORIGIN),formal_executed=0)


def check(closed):
    repo=ROOT.parent
    state=closed/'S/runs/tad-sim'
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '只核对已退出实例')
    stamp=_stamp(repo)
    with ReadLedger(state).transaction() as db:
        require(json.loads(db.execute('SELECT rules FROM batches').fetchone()[0])['evidence']==stamp,'原件监视值')
    data=preflight(state)
    rows={digest(row):row for row in approved(state)[0]}
    docs=[read(f) for f in (repo/DOCS/'pilot/reviews').glob('*.json')]
    results=[]
    for d in sorted(docs,key=lambda v:v['slot']):
        if d['slot'] not in (7,8,9):
            continue
        root=repo/PILOT/'runs'
        require(not any((root/d['run_id']/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑日志')
        run=read_run(root,d['run_id'])
        m=run.manifest
        info=m['pilot']
        row=rows[info['condition_sha256']]
        require(run.status=='complete' and run.locked and m['recording']=='locked' and m['mode']=='pilot'
                and m['campaign']['versions']==INITIAL and m['campaign']['slot']==d['slot']
                and d['config']==info and info==dict(validate(m['snapshot'],m['binding'],row),
                   plan=info['plan'],admission=info['admission']) and d['audit']=='verified','窄通道试跑身份')
        evidence=measure(run,row)
        sweep=evidence['sweep']
        near=min(v['lower_m'] for k,v in sweep['minimum'].items() if k.startswith('object_'))
        require(sweep['frames']==d['count'] and not sweep['violations'] and not sweep['unresolved']
                and abs(near-d['extrema']['static_sweep_lower_m']['value'])<1.e-8
                and all(evidence['markers'].get(k,{}).get('ms')==d['frames'].get(k)
                        for k in ('gate_entry','passed','visible')),'与原试跑净距或通过帧不一致')
        results.append(dict(slot=d['slot'],width_m=row['params']['width_m'],token=run.run_id,
                            manifest=digest_file(run.path/'manifest.json'),review_digest=digest(d),**evidence))
    require(len(results)==3 and [r['width_m'] for r in results]==[2.6,1.8,1.4] and _stamp(repo)==stamp,'试跑覆盖或原件变化')
    return dict(data,pilot=results,monitor=stamp)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve()),ensure_ascii=False,allow_nan=False))
