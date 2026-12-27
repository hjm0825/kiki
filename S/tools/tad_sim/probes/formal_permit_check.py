"""Q23 试跑复查，把出站许可、原文回显、回调判断和停车过程分别列证。"""
import argparse
from collections import Counter
import json
from pathlib import Path

import yaml

from adapter.traffic_permits import TOPIC,REPLY,ORIGIN_MS,wire
from first_trace import T100
from formal import BATCH,approved,digest,require
from formal_archive import ReadLedger
from formal_gate import DOCS,PILOT,_stamp
from formal_gaps import MOVE,material,citations
from formal_permits import preflight,prepare,ZONE
from history import read_run
from pilot import INITIAL,BUNDLE,validate
from probes.isolated import ROOT
from recording_storage import logs,open_log
from release_store import digest_file
from site_map import SiteMap


def message(rec,ms,topic,decode):
    msg=decode(rec)
    header=msg.header
    t=header.stamp.sec*1000+header.stamp.nanosec//1000000-ORIGIN_MS
    raw=dict(header=dict(frame_id=header.frame_id,stamp=dict(sec=header.stamp.sec,nanosec=header.stamp.nanosec)),
             point={k:getattr(msg.point,k) for k in 'xyz'})
    require(rec['type']=='geometry_msgs/msg/PointStamped' and rec['source']==('S.tx' if topic==TOPIC else 'S.rx')
            and rec['clock_origin_ms']==ORIGIN_MS and rec['ros_ns']==(t+ORIGIN_MS)*1000000
            and 0<=t==rec['sdk_ms']<=rec['observed_sdk_ms']<=ms and raw==wire(ZONE,t),'许可原文、消息来源或时钟')
    return dict(topic=topic,sample_ms=ms,observed_ms=rec['observed_sdk_ms'],stamp_ms=t,
                monotonic_ns=rec['monotonic_ns'],sequence=rec['sequence'],payload_sha256=digest(rec['cdr_zlib']),
                raw=raw)


def pair(sends,replies,tx,rx):
    require(len(sends)==len(tx)<=1 and len(replies)==len(rx)<=len(tx),'试跑许可及应答数量')
    if tx:
        s=sends[0]
        sent=tx[0]
        require(s['seq']==1 and s['sent_ms']==sent['stamp_ms']==sent['sample_ms']
                and s['raw']==sent['raw'] and not s['replay_seq'],'发送原文或时刻')
    if rx:
        a=rx[0]
        r=replies[0]
        require(a['raw']==sent['raw']==r['raw'] and a['sequence']>sent['sequence']
                and sent['monotonic_ns']<a['monotonic_ns']<=r['monotonic_ns']
                and a['observed_ms']==r['observed_ms'] and a['sample_ms']==r['frame_ms']
                and r['seq']==1 and r['candidates']==[1],'回显顺序、内容、访问或时刻')


def evidence(run,review,row):
    from pilot_readback import decode
    manifest=run.manifest
    sends,replies,tx,rx=[],[],[],[]
    checks=Counter()
    times={}
    critical=set()
    def mark(k,ms):
        times.setdefault(k,ms)
    visit=None
    low=None
    last=None
    for index,f in enumerate(run.frames({'motion','world','navigation','control',
                                         'wire:'+TOPIC,'wire:'+REPLY})):
        ms=index*50
        w=f['world']
        require(f['sim_ms']==ms==f['sdk_ms']==w['ms'] and w['token']==run.run_id,'任务或时钟')
        x,y=f['x'],f['y']
        require(420.-1.5<=y<=420.+1.5 and not f['collision'],'试跑入口 1 的后轴位置或碰撞')
        p=w['permits']
        visit=p['visits']['A']
        inside=180.<=x<210.
        require(visit['inside']==inside,'后轴入区与访问回执不一致')
        if inside:
            mark('entered',ms)
            require(visit['zone']==ZONE and visit['entry']=='entry1' and visit['entry_candidates']==['entry1']
                    and visit['visit']==1 and visit['stop']=='A1' and visit['entered_ms']==times['entered'],
                    '入口及停车点与实际访问不符')
        if x>=190.:
            mark('passed_stop',ms)
        if abs(f['speed'])>.05:
            mark('started',ms)
            if 'stopped' in times:
                mark('resumed',ms)
            low=None
        elif 'started' in times:
            if low is None:
                low=ms
            if ms-low>=1000:
                mark('stopped',ms)
        sends.extend(p['sends'])
        replies.extend(p['replies'])
        for topic,items in ((TOPIC,tx),(REPLY,rx)):
            for rec in f.get('wire',{}).get(topic,[]):
                items.append(message(rec,ms,topic,decode))
                critical.add(ms)
        for c in f['navigation']['checks']:
            require(c['read_ms']==ms,'停车点日志接收时刻')
            checks[c['kind']]+=1
            mark('read_'+c['kind'],ms)
        last=f
    require(last and index+1==review['count']==manifest['frame_count'],'Traffic 回放总帧数')
    mark('last',ms)
    for k in ('entered','stopped','passed_stop','started','last'):
        require(times.get(k)==review['frames'].get(k),'试跑关键帧不一致 '+k)
    require(sends==review['sends'] and replies==review['replies'] and visit==review['visit'],
            '试跑许可或访问与原始记录不一致')
    pair(sends,replies,tx,rx)
    p=row['params']
    due=[] if p['mode']=='none' else [times['entered']+p['delay_s']*1000]
    require([r['sent_ms'] for r in sends]==due and all(r['metadata']==dict(
        request=row['id'],vehicle='Ego_001',visit=1) for r in sends),'试跑条件与实际发送不一致')
    logs_seen=[]
    control={}
    branch={'next':'Switching to next curve:','wait':'instop point no traffic allow','allow':'traffic allow run'}
    def source(path,n,line):
        return dict(file=str(path.relative_to(run.path)),line=n,text=line.strip())
    for path in logs(run.path,'glog/*/move_base/move_base_2*'):
        with open_log(run.path,path) as stream:
            for n,line in enumerate(stream,1):
                if 'robot_area_id:' in line or 'got run signal' in line or 'got wait signal' in line:
                    logs_seen.append(source(path,n,line))
                for kind,marker in branch.items():
                    if marker in line:
                        if kind not in control:
                            control[kind]=dict(count=0,first=source(path,n,line))
                        control[kind]['count']+=1
    require(sum('robot_area_id:' in a['text'] for a in logs_seen)==len(sends)
            and sum('got run signal' in a['text'] for a in logs_seen)==len(replies),'回调日志和原文回显数量')
    require(set(control)=={'next','wait'} and control['next']['count']==1 and
            control['next']['first']['file']==control['wait']['first']['file'] and
            control['next']['first']['line']+1==control['wait']['first']['line'] and
            all(v['file']==control['next']['first']['file'] and v['line']<control['next']['first']['line']
                for v in logs_seen),'未在同一份日志核实回调、切段和等待先后')
    if low is not None:
        critical.add(low)
    critical.update(times.values())
    samples=[]
    for t in sorted(critical):
        sample=run.at(t,observed=True)
        require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==t,'交通许可关键帧')
        f=sample['frame']
        samples.append(dict(ms=t,x_m=f['x'],y_m=f['y'],speed_mps=f['speed'],to_stop_m=190.-f['x'],
                            distance2_m2=(190.-f['x'])**2+(420.-f['y'])**2,
                            tracking=f.get('tracker_reason'),latest_check=f['navigation']['last_check']))
    return dict(frames=index+1,visit=visit,marks=times,final_low_ms=low,wire_sent=tx,wire_replies=rx,
                checks=checks,callbacks=logs_seen,control=control,samples=samples,sends=sends,replies=replies)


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
    data=preflight(site,rows,yaml.safe_load(T100.read_bytes())['envelope_m'])
    by_cid={digest(r):r for r in rows if r['category']=='S05'}
    docs=[json.loads(p.read_bytes()) for p in (repo/DOCS/'pilot/reviews').glob('*.json')]
    checks=[]
    for d in sorted(docs,key=lambda it:it['slot']):
        if d['slot'] not in (13,14,15):
            continue
        root=repo/PILOT/'runs'
        require(not any((root/d['run_id']/('history.db'+s)).exists() for s in ('-wal','-journal')),
                '试跑未关闭')
        run=read_run(root,d['run_id'])
        m=run.manifest
        info=m['pilot']
        row=by_cid[info['condition_sha256']]
        require(run.status=='complete' and run.locked and m['recording']=='locked' and m['mode']=='pilot'
                and m['campaign']['versions']==INITIAL and m['campaign']['slot']==d['slot']
                and d['config']==info and info==dict(validate(m['snapshot'],m['binding'],row),
                   plan=info['plan'],admission=info['admission']) and d['audit']=='verified','交通许可试跑身份')
        program=prepare(row,data['layout'])
        business=m['snapshot']['business']
        require(program['elements']==business['elements'] and program['events']==business['draft']['events']
                and d['business']==data['projected'],'交通许可几何、事件或投影与试跑不符')
        measured=evidence(run,d,row)
        checks.append(dict(slot=d['slot'],cid=digest(row),token=run.run_id,
                           manifest=digest_file(run.path/'manifest.json'),review_digest=digest(d),**measured))
    require([e['slot'] for e in checks]==[13,14,15] and _stamp(repo)==stamp
            and digest_file(state/'batches.sqlite')==before,'原件变化或试跑覆盖不符')
    _,identity=material(repo)
    spans=citations(repo,dict(permit=dict(source=[(MOVE,754,817),(MOVE,2756,2763),
                                                       (MOVE,3029,3044),(MOVE,3587,3613)])))
    return dict(data,closed=closed.name,monitor=stamp,pilot=checks,planning=identity,
                code=spans['permit']['source'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve()),ensure_ascii=False,allow_nan=False))
