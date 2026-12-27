"""Q26 试跑读回。实际障碍和观测、等待计数、清障动作与车辆响应分别核对。"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from types import SimpleNamespace

import yaml

from adapter.editable_world import ego_box,object_id
from first_trace import T100
from formal import BATCH,approved,digest,require
from formal_archive import ReadLedger
from formal_blockage import WALL,parking,preflight
from formal_gate import DOCS,PILOT,_stamp
from formal_gaps import MOVE,material,citations
from history import read_run
from pilot import BUNDLE,INITIAL,validate
from probes.isolated import ROOT
from recording_storage import logs,open_log
from release_store import digest_file
from site_map import SiteMap

COUNT='/obstime_count'


def timing(rec,t,ms):
    require(rec['source']=='S.monitor' and rec['clock']=='raw_only' and rec['clock_origin_ms']==1000
            and rec['sdk_ms'] is None and rec['ros_ns'] is None and t%50==0
            and 0<=t<=rec['observed_sdk_ms']<=ms,'监视原文和 SDK 观察时钟')


def counted(rec,ms,msg,index,wait):
    header=msg.header
    t=header.stamp.sec*1000+header.stamp.nanosec/1_000_000-rec['clock_origin_ms']
    timing(rec,t,ms)
    # 冻结版本 wait_count_ 初值 -1。首个 fetch_add 返回 -1。
    seconds=(index+1)//10
    require(rec['type']=='geometry_msgs/msg/PointStamped' and not header.frame_id and wait==5000.
            and (msg.point.x,msg.point.y,msg.point.z)==(wait,seconds,wait-seconds),'原始等待参数、计数值或余量')
    return dict(frame_ms=ms,observed_ms=rec['observed_sdk_ms'],stamp_ms=int(t),sequence=rec['sequence'],
                monotonic_ns=rec['monotonic_ns'],payload_sha256=digest(rec['cdr_zlib']),
                point=[msg.point.x,msg.point.y,msg.point.z],branch_index=index)


def branches(run,counts):
    entries=[]
    sleeps=[]
    for path in logs(run.path,'glog/*/move_base/move_base_2*'):
        with open_log(run.path,path) as stream:
            for n,line in enumerate(stream,1):
                require('obs wait over. start replan' not in line,'等待超时重规划，须另核')
                if 'error_obstacle_stop' in line:
                    entries.append(dict(file=str(path.relative_to(run.path)),line=n))
                if 'sleep ' in line and 'and replan globalpath' in line:
                    item=re.search(r'sleep (\d+) of 5000 seconds, and replan globalpath',line)
                    require(item is not None,'原始等待值日志')
                    sleeps.append(dict(file=str(path.relative_to(run.path)),line=n,count=int(item[1])))
    require(len(counts)==len(entries)>0 and len(sleeps)==len(entries[::10]),'等待分支、消息或日志计数缺失')
    for entry,rec in zip(entries[::10],sleeps):
        i=rec['count']*10
        require(entry==entries[i] and rec['file']==entry['file'] and rec['line']>entry['line']
                and (i+1==len(entries) or rec['line']<entries[i+1]['line']),'分支日志次序')
    for a,b in zip(counts,counts[1:]):
        require(a['sequence']<b['sequence'] and a['monotonic_ns']<b['monotonic_ns']
                and a['stamp_ms']<b['stamp_ms'],'等待消息次序')
    return dict(calls=len(entries),first=entries[0],last=entries[-1],logged=sleeps,timeout_replan_logs=0,
                intervals_ms=Counter(b['stamp_ms']-a['stamp_ms'] for a,b in zip(counts,counts[1:])))


def evidence(run,review,row,shape):
    from pilot_readback import decode,OBJECTS
    wait=run.manifest['binding']['planning']['values']['move_base/obs_time']
    delay=row['params']['clear_after_ms']
    counter=[]
    actions=[]
    counts=Counter()
    times={}
    prior=False
    low=stopped=due=None
    def mark(k,t):
        times.setdefault(k,t)
    channels={'motion','world','observation','decision','control','wire:'+COUNT,'wire:'+OBJECTS}
    for index,f in enumerate(run.frames(channels)):
        ms=index*50
        w=f['world']
        o=f['observation']
        require(ms==f['sim_ms']==f['sdk_ms']==w['ms']==o['sample_ms']==o['delivered_ms']
                and w['token']==run.run_id and not f['collision'],'时刻、任务或碰撞')
        pose=SimpleNamespace(**{k:f[k] for k in ('x','y','yaw','speed')})
        corners=ego_box(pose,shape)
        require(all(507<y<513 for x,y in corners),'车身离开原道路')
        if f['task_start_ms']==ms:
            mark('dispatch',ms)
        if abs(pose.speed)>.05:
            require(f['control']['accepted'] and times.get('dispatch',ms)<ms,'起步次序或运动中拒控')
            mark('started',ms)
            if 'removed' in times:
                mark('restart',ms)
        if min(x for x,y in corners)>206:
            mark('passed',ms)
        tracker=f['outputs'].get('tracker') or {}
        if (f['control']['accepted'] and tracker.get('sequence')==f['control']['sequence']
                and tracker['reason']=='planner_stop' and 'started' in times):
            mark('planner_stop',ms)
        # 世界事件先以本步开始时的实体和本步实际姿态计时，再更新对象和感知。
        dx,dy=204-pose.x,510-pose.y
        near=prior and 0<=dx<=25 and abs(dy)<=3
        if 'removed' not in times:
            if near and 'started' in times and abs(pose.speed)<=.05:
                if low is None:
                    low=ms
                if ms==low+1000:
                    stopped=parking(pose,shape)
                    mark('stopped',ms)
                    due=ms+delay
            else:
                require(due is None,'清障前停车条件失效')
                low=None
        if ms==due:
            mark('removed',ms)
        c=w['clearances']['q26_clear']
        require(c==dict(started_ms=times.get('started'),target_valid=prior,near=near,forward_m=dx,lateral_m=dy,
                        low_ms=low,confirmed_ms=times.get('stopped'),trigger_ms=times.get('removed')),
                '同一实体、里程、连续停稳与清障时刻')
        expected=[] if 'removed' in times else [object_id(WALL)]
        require([a['id'] for a in w['entities']]==expected,'全幅阻塞物与清障后世界不符')
        if expected:
            v,=w['entities']
            require(v['source']=='S' and v['created_ms']==0 and v['kind']=='static' and v['speed']==0
                    and all(v[k]==WALL[k] for k in ('x','y','yaw','length','width','height')),'阻塞物形状或代次')
        prior=bool(expected)
        actions.extend(w['results'])
        if ms==due:
            e,=w['events']
            a=e['actions']['remove']
            require(e['trigger_ms']==ms and e['occurrence']==1 and e['event']=='q26_clear'
                    and a['status']=='done' and a['observation_source']=='sdk_world'
                    and a['requested_ms']==a['sent_ms']==a['effective_ms']==a['observed_ms']==a['completed_ms']==ms,
                    '清障请求、执行及世界确认')
        ids=o['capture']['ids']
        require(ids==[a['id'] for a in o['objects']] and (not ids or ids==expected)
                and o['state']==('observed' if ids else 'empty'),'障碍观测身份')
        if ids:
            mark('visible',ms)
        elif 'removed' in times:
            mark('empty',ms)
        elif 'visible' in times:
            raise ValueError('清障前观测中断')
        wire=f.get('wire',{})
        records=wire.get(OBJECTS,[])
        if records:
            mark('first_wire',ms)
        require(len(records)==int('first_wire' in times),'障碍转发重复或中断')
        for r in records:
            msg=decode(r)
            t=msg.header.timestamp*1000-r['clock_origin_ms']
            timing(r,round(t),ms)
            require(abs(t-ms)<1e-5 and [obj.obstacle_id for obj in msg.obstacles]==[str(i) for i in ids]
                    and r['type']=='ld_local_decision_output_msgs/msg/ObstacleInfoArrayMsg','障碍原文、时刻或报文编号')
            if ids:
                mark('forwarded_objects',ms)
            elif 'removed' in times:
                mark('empty_wire',ms)
            counts['objects' if ids else 'empty']+=1
        for r in wire.get(COUNT,[]):
            counter.append(counted(r,ms,decode(r),len(counter),wait))
    mark('last',ms)
    require(f['arrived'] and index+1==review['count']==run.manifest['frame_count']
            and review['frames']=={k:v for k,v in times.items() if k not in ('first_wire','empty_wire')}
            and times['forwarded_objects']==times['visible']<times['stopped']<due
            and due==times['empty']==times['empty_wire']<times['restart']<times['passed']<ms,
            '实际清障、原文转发、起步或通过')
    require(actions==review['actions'] and c==review['clock']
            and [(a['effective_ms'],a['command'],a['error']) for a in actions]==[(0,WALL,''),(due,dict(op='remove',id=26),'')],
            '动作或最终时钟')
    records=branches(run,counter)
    times.update(low=low,boundary=times['stopped']+10000,first_count=counter[0]['stamp_ms'],last_count=counter[-1]['stamp_ms'])
    samples=[]
    for t in sorted(set(times.values())|{due-50,due+50,counter[0]['frame_ms'],counter[-1]['frame_ms']}):
        sample=run.at(t,observed=True)
        require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==t,'阻塞关键帧')
        f=sample['frame']
        samples.append(dict(ms=t,x_m=f['x'],speed=f['speed'],ids=f['observation']['capture']['ids'],
                            actual=[o['id'] for o in f['world']['entities']],tracking=f.get('tracker_reason')))
    return dict(frames=index+1,stopped=stopped,marks=times,wait=wait,raw_counts=counter,branches=records,
                posted=counts,samples=samples,registration=None,candidate_submission=None)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅检查已关闭实例')
    repo=ROOT.parent
    state=closed/'S/runs/tad-sim'
    stamp=_stamp(repo)
    before=digest_file(state/'batches.sqlite')
    with ReadLedger(state).transaction() as db:
        require(json.loads(db.execute('SELECT rules FROM batches WHERE id=?',(BATCH,)).fetchone()[0])['evidence']==stamp,
                '试跑监视值变化')
    site=SiteMap.load(state,BUNDLE)
    rows=approved(state)[0]
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    data=preflight(site,rows,shape)
    by_cid={digest(r):r for r in rows if r['clause']=='Q26.2'}
    docs=[json.loads(p.read_bytes()) for p in (repo/DOCS/'pilot/reviews').glob('*.json')]
    checks=[]
    for d in sorted(docs,key=lambda it:it['slot']):
        if d['slot'] not in (22,23,24):
            continue
        root=repo/PILOT/'runs'
        require(not any((root/d['run_id']/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑未关闭')
        run=read_run(root,d['run_id'])
        m=run.manifest
        info=m['pilot']
        row=by_cid[info['condition_sha256']]
        delay=row['params']['clear_after_ms']
        require(run.status=='complete' and run.locked and m['recording']=='locked' and m['mode']=='pilot'
                and m['campaign']['versions']==INITIAL and m['campaign']['slot']==d['slot']
                and d['config']==info and info==dict(validate(m['snapshot'],m['binding'],row),
                   plan=info['plan'],admission=info['admission']) and d['audit']=='verified'
                and [v['id'] for v in d['road']]==[a['name'] for a in data['paths']['A']['links']]
                and m['snapshot']['map_sha256']==site.bundle.map_sha256
                and m['snapshot']['xodr_sha256']==site.bundle.xodr_sha256,'阻塞试跑身份或原路')
        record=evidence(run,d,row,shape)
        checks.append(dict(slot=d['slot'],wait_ms=delay,cid=digest(row),token=run.run_id,
                           manifest=digest_file(run.path/'manifest.json'),review_digest=digest(d),**record))
    require([(e['slot'],e['wait_ms']) for e in checks]==[(22,5000),(23,10000),(24,10050)]
            and _stamp(repo)==stamp and digest_file(state/'batches.sqlite')==before,'原件变化或试跑覆盖不符')
    _,identity=material(repo)
    spans=citations(repo,dict(blockage=dict(source=[(MOVE,3273,3309)])))
    return dict(data,closed=closed.name,monitor=stamp,pilot=checks,planning=identity,code=spans['blockage']['source'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve()),ensure_ascii=False,allow_nan=False))
