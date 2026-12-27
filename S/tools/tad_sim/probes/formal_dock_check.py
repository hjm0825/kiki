"""Q24 两侧几何与精确输入复查。日志与实录分别汇总，不按显示小数反推分支时刻。"""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

import yaml

from adapter.adapter_core import Pose2D
from first_trace import T100
from formal import BATCH,approved,digest,require
from formal_archive import ReadLedger
from formal_dock import ORIGIN,TOPIC,preflight,clearance,decisions,expected
from formal_gate import DOCS,PILOT,_stamp
from formal_gaps import material,citations
from history import read_run
from pilot import INITIAL,BUNDLE,validate
from probes.isolated import ROOT
from recording_storage import logs,open_log
from release_store import digest_file
from site_map import SiteMap


def reports(folder,nominal):
    results=[]
    for path in sorted(logs(folder,'glog/*/move_base/move_base_2*')):
        with open_log(folder,path) as stream:
            pairs=list(decisions(stream))
        selected=[v for v in pairs if v['formatted_m']==nominal]
        if selected:
            outcomes=Counter(p['mps'] for p in selected)
            results.append(dict(file=str(path.relative_to(folder)),pairs=len(pairs),matching=len(selected),
                    targets=[dict(mps=v,count=n,first=next(t for t in selected if t['mps']==v))
                             for v,n in sorted(outcomes.items())],sequence_sha256=digest(pairs)))
    require(results,'缺少月台目标日志')
    return results


def outgoing(frame,decode):
    ms=frame['sim_ms']
    messages=frame['wire'].get(TOPIC,[])
    require(len(messages)==1,'月台每帧的原始发值缺失或重复')
    rec=messages[0]
    obs=frame['pilot_business']
    value=decode(rec).data
    require(rec['source']=='S.tx' and rec['type']=='std_msgs/msg/Float64'
            and rec['observed_sdk_ms']==obs['sent_ms']==ms and obs['topic']==TOPIC
            and value==obs['input_m'],'月台 Float64 原值、方向或时刻')
    return value,dict(ms=ms,value=value,hex=value.hex(),sequence=rec['sequence'],payload_sha256=digest(rec['cdr_zlib']))


def stats(pairs):
    values=[v for t,v in pairs]
    require(values,'无实测数值')
    return dict(count=len(values),minimum=min(values),median=median(values),maximum=max(values),
                max_ms=pairs[values.index(max(values))][0])


def measure(run,review,row,geometry,shape):
    from pilot_readback import decode
    m=run.manifest
    p=row['params']
    nominal=p['clearance_m']
    threshold=expected(nominal)
    dock=m['snapshot']['business']['elements']['q24_dock']
    cfg=m['binding']['planning']['values']
    require(geometry['edge']==dock['points'] and geometry['side']=='左' and dock['mode']=='exact'
            and nominal==dock['distance'] and tuple(m['pilot']['origin_m'])==ORIGIN
            and [cfg[f'move_base/decider_param.dis_{key}_speed'] for key in (5,35,50,100)]==[0.,.1,.3,.5],
            '月台物体或实际分档配置')
    parallel=[]
    readings=[]
    speeds=[]
    targets=[]
    measured=[]
    rounded=[]
    frames=0
    for f in run.frames({'motion','plan','wire:'+TOPIC}):
        t=f['sim_ms']
        require(t==f['sdk_ms']==frames*50 and not f['collision'],'时钟或碰撞')
        frames+=1
        obs=f['pilot_business']
        c=clearance(Pose2D(f['x'],f['y'],f['yaw']),shape,'左',dock['points'])
        require(c['parallel']==obs['parallel'] and obs['side']=='左' and obs['kind']=='platform'
                and abs(c['distance_m']-obs['measured_m'])<1.e-8,'车身至月台边缘净距')
        d,proof=outgoing(f,decode)
        readings.append(proof)
        if c['parallel']:
            require(d==nominal and obs['source']=='S模拟精确输入','平行段精确输入变化')
            parallel.append((t,abs(f['speed'])))
            measured.append((t,c['distance_m']))
            if 35<=f['x']-ORIGIN[0]<=55:
                speeds.append((t,abs(f['speed'])))
                if f.get('target_speed') is not None:
                    targets.append((t,f['target_speed']))
        else:
            require(obs['source']=='S轮廓复算' and d==obs['measured_m'],'非平行段错误延用标称值')
        if d!=nominal and format(d,'.6g')==format(nominal,'.6g'):
            rounded.append(proof)
    require(parallel and frames==m['frame_count']==review['count'] and
            parallel[0][0]==review['frames']['parallel'] and
            parallel[-1][0]-parallel[0][0]==(len(parallel)-1)*50
            and review['statistics']['distance_m']==[dict(value=nominal,count=len(parallel))]
            and all(a['sequence']<b['sequence'] for a,b in zip(readings,readings[1:])),
            '原始发值或平行段覆盖不符')
    total=stats(parallel)
    require(total['maximum']==review['extrema']['parallel_speed_mps']['value']
            and total['max_ms']==review['extrema']['parallel_speed_mps']['ms'],'实速峰值或时刻不符')
    times={parallel[0][0],parallel[-1][0],parallel[0][0]-50,parallel[-1][0]+50,total['max_ms'],
           speeds[0][0],speeds[-1][0],stats(targets)['max_ms'],stats(speeds)['max_ms']}
    times.update(a['ms'] for a in rounded)
    samples=[]
    for t in sorted(times):
        sample=run.at(t,observed=True)
        require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==t,'月台关键时刻缺失')
        f=sample['frame']
        _,proof=outgoing(f,decode)
        require(proof==readings[int(t/50)],'时间轴与原始消息不一致')
        samples.append(dict(proof,s_m=f['x']-ORIGIN[0],speed_mps=f['speed'],target_mps=f.get('target_speed'),
                   valid=f.get('plan_valid'),plan_ms=f.get('plan_ms'),source=f['pilot_business']['source'],
                   geometry=clearance(Pose2D(f['x'],f['y'],f['yaw']),shape,'左',dock['points'])))
    return dict(nominal_m=nominal,limit_mps=threshold,parallel_ms=[parallel[0][0],parallel[-1][0]],
                parallel_speed=total,parallel_measured=stats(measured),central_speed=stats(speeds),
                central_target=stats(targets),frames=frames,wire_sha256=digest(readings),
                central_above_limit=sum(v>threshold for t,v in speeds),display_aliases=rounded,
                logs=reports(run.path,nominal),samples=samples)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '只读已关闭实例')
    state=closed/'S/runs/tad-sim'
    repo=ROOT.parent
    watch=_stamp(repo)
    before=digest_file(state/'batches.sqlite')
    with ReadLedger(state).transaction() as db:
        require(json.loads(db.execute('SELECT rules FROM batches WHERE id=?',(BATCH,)).fetchone()[0])['evidence']==watch,
                '试跑原件改变')
    rows=approved(state)[0]
    shape=yaml.safe_load(T100.read_bytes())['envelope_m']
    data=preflight(SiteMap.load(state,BUNDLE),rows,shape)
    layouts={r['cid']:r['geometry'] for r in data['conditions'] if 'geometry' in r}
    by_cid={digest(r):r for r in rows if r['category']=='S06'}
    docs=[json.loads(p.read_bytes()) for p in (repo/DOCS/'pilot/reviews').glob('*.json')]
    pilots=[]
    for d in sorted(docs,key=lambda it:it['slot']):
        if d['slot'] not in (16,17,18):
            continue
        root=repo/PILOT/'runs'
        require(not any((root/d['run_id']/('history.db'+s)).exists() for s in ('-wal','-journal')),'未关闭的试跑日志')
        run=read_run(root,d['run_id'])
        m=run.manifest
        info=m['pilot']
        cid=info['condition_sha256']
        row=by_cid[cid]
        require(run.status=='complete' and run.locked and m['recording']=='locked' and m['mode']=='pilot'
                and m['campaign']['versions']==INITIAL and m['campaign']['slot']==d['slot']
                and d['config']==info and info==dict(validate(m['snapshot'],m['binding'],row),
                   plan=info['plan'],admission=info['admission']) and d['audit']=='verified','月台试跑身份')
        detail=measure(run,d,row,layouts[cid],shape)
        pilots.append(dict(slot=d['slot'],cid=cid,token=run.run_id,manifest=digest_file(run.path/'manifest.json'),
                           review_digest=digest(d),**detail))
    _,identity=material(repo)
    spans=citations(repo,dict(dock=dict(source=[('decider/src/platform_scene_handler.cpp',9,42),
                                                ('move_base/config/move_base_params.yaml',35,38)])))
    require([p['nominal_m'] for p in pilots]==[.349,.35,.351] and _stamp(repo)==watch
            and digest_file(state/'batches.sqlite')==before,'试跑或台账检查失败')
    return dict(data,closed=closed.name,monitor=watch,pilot=pilots,vehicle=digest_file(T100),
                planning=identity,code=spans['dock']['source'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve()),ensure_ascii=False,allow_nan=False))
