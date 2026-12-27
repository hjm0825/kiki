"""S04 直道匀速跟车，分列前车源端、转发和动态决策。"""
from collections import Counter
import json
import re
from types import SimpleNamespace

import yaml

from adapter.editable_world import ego_box,object_id
from first_trace import T100
from formal import digest,require
from formal_follow import inputs
from formal_follow_window import FollowWindow
from probes.formal_ld_check import snapshots,reconcile
from recording_storage import logs,open_log


def dynamic_logs(path,key):
    inputs = snapshots(path)
    skips,results,called,omitted = {},{},{},Counter()
    examples = {}
    for file in logs(path,'glog/local_decision_2*'):
        with open_log(path,file) as stream:
            for i,line in enumerate(stream,1):
                if '[动态绕障]' not in line:
                    continue
                sample = dict(file=str(file.relative_to(path)),line=i)
                if '[目标输入异常]' in line:
                    fields = dict(re.findall(r'(\w+)=([^\s；]+)',line))
                    seq = int(fields['序号'])
                    require(seq not in skips and fields['目标ID']==key,'重复或错误目标')
                    skips[seq] = (fields['原因'],fields.get('端点钳制'))
                    examples.setdefault('异常',dict(sample,raw=line.strip()))
                elif '[决策结果]' in line:
                    seq = int(re.search(r'序号=(\d+)',line)[1])
                    require(seq not in results,'重复决策')
                    results[seq] = re.search(r'code=(\S+)',line)[1]
                elif '[最终融合]' in line:
                    fields = dict(re.findall(r'(\w+)=(\S+)',line))
                    seq = int(fields['seq'])
                    reason = fields['final_reason']
                    examples.setdefault(reason,dict(sample,raw=line.strip()))
                    if fields['dynamic_called']=='0':
                        omitted[reason] += 1
                    else:
                        require(fields['dynamic_called']=='1' and seq not in called,'重复融合序号')
                        called[seq] = (fields['raw_action'],fields['raw_reason'],reason)
    require(inputs and inputs.keys()==results.keys()==called.keys() and skips.keys()<=inputs.keys()
            and all(results[k]==called[k][1] for k in results),'日志序号或决策与融合不一致')
    require(all(inputs[k]['count']==1 for k in skips),'跳过对象时没有目标')
    combined = [(k,inputs[k],skips.get(k),called[k]) for k in sorted(inputs)]
    return inputs,skips,dict(snapshot_count=len(inputs),snapshot_objects=Counter(v['count'] for v in inputs.values()),
        skipped=Counter(str(v) for v in skips.values()),decisions=Counter(results.values()),
        evaluated=Counter(str(v) for v in called.values()),not_evaluated=omitted,
        examples=examples,sequence_digest=digest(combined))


def measured_gap(frame,actor,shape):
    poly = ego_box(SimpleNamespace(**{k:frame[k] for k in ('x','y','yaw')}),shape)
    require(all(398.5<=y<=401.5 for x,y in poly),'车身越界')
    return actor['x']-actor['length']/2-max(x for x,y in poly)


def trace(run,row):
    from first_wire import VIS,OBJECTS,visual,LD
    from pilot_readback import decode
    from pilot import validate
    m = run.manifest
    info = m['pilot']
    require(row['clause']=='Q22.2' and m['mode']=='pilot' and run.locked and run.status=='complete' and
            info==dict(validate(m['snapshot'],m['binding'],row),plan=info['plan'],admission=info['admission'])
            and run.outcome['status']=='observed','匀速试跑配置')
    script = inputs(row)
    require(script['draft']==m['snapshot']['business']['draft'],'前车布置')
    cmd = script['draft']['events']['q22_follow']['actions']['spawn']['command']
    key = str(object_id(cmd))
    module = json.loads((run.path/'module-readback.json').read_bytes())
    params = module['parameters']
    prefix = 'local_decision_node/dynamic_decision.'
    thresholds = [params[prefix+'algorithm.follow_'+k] for k in ('ratio','min','max')]
    require(module['token']==run.run_id and not module['differences'] and thresholds==[2.,.6,2.5] and
            params[prefix+'enabled'] is True and params[prefix+'topics.perception']=='/perception/prediction/objects',
            '实载跟车参数')
    source,skips,summary = dynamic_logs(run.path,key)
    published,joined,points,changes = {},{},{},[]
    counts,behavior,flags = Counter(),Counter(),Counter()
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    window = FollowWindow(row)
    gap_min = None
    for i,f in enumerate(run.frames({'world','observation','control','wire:'+VIS,'wire:'+LD,'wire:'+OBJECTS})):
        t = i*50
        stop = window.step(f)
        o = f['observation']
        require(f['sim_ms']==t==o['sample_ms']==o['delivered_ms']==o['capture']['ms'] and
                f['world']['token']==run.run_id and not f['collision'],'试跑时钟或车身接触')
        actor, = f['objects']
        require(str(actor['id'])==key and actor['source']=='S' and actor['created_ms']==0 and
                actor['source_ms']==t and actor['kind']=='vehicle' and
                all(actor[k]==cmd[k] for k in ('length','width','height','yaw','speed','y')) and
                abs(actor['x']-cmd['x']-cmd['speed']*t/1000)<1e-7,'前车位置、速度或代次')
        gap = measured_gap(f,actor,shape)
        if i==0:
            require(abs(gap-row['params']['gap_m'])<1e-5,'初始净距')
        gap_min = min(gap_min or (gap,t),(gap,t))
        ids = list(map(str,o['capture']['ids']))
        require(ids in ([],[key]) and ids==[str(a['id']) for a in o['objects']],'目标编号')
        published[t] = ids
        counts['visible'] += bool(ids)
        if ids!=published.get(t-50):
            changes.append(dict(ms=t,visible=bool(ids),gap_m=gap))
        if f['task_start_ms']==t:
            points['dispatch'] = t
        if abs(f['speed'])>.05:
            require(f['control']['accepted'],'运动中拒控')
            points.setdefault('started',t)
        for rec in f.get('wire',{}).get(OBJECTS,[]):
            require(rec['source']=='S.monitor' and 0<=rec['observed_sdk_ms']<=t,'转发记录来源')
            msg = decode(rec)
            at = round(msg.header.timestamp*1000)-rec['clock_origin_ms']
            require(published.get(at)==[v.obstacle_id for v in msg.obstacles],'转发与源帧不符')
            for target in msg.obstacles:
                flags[str((target.is_static,target.is_dynamic,round(target.obstacle_velocity,4)))] += 1
                points.setdefault('forwarded',t)
                counts['forwarded'] += 1
        for rec in f.get('wire',{}).get(VIS,[]):
            require(rec['source']=='S.monitor' and 0<=rec['observed_sdk_ms']<=t,'标记记录来源')
            marks = [v for v in decode(rec).markers if v.action==0]
            status = [v for v in marks if v.ns=='dynamic_decision/status']
            if not status:
                continue
            marker, = status
            sample = visual(marker,rec['clock_origin_ms'])
            if not sample:
                continue
            seq,at = sample['seq'],sample['sample_ms']
            labels = [v.text.split()[0][3:] for v in marks if v.ns.startswith('dynamic_decision/target/')
                      and v.ns.endswith('/label') and v.text.startswith('ID=')]
            require(seq not in joined and at in published and seq in source,'动态决策标记序号或感知时刻')
            status = reconcile(sample,labels,source[seq],published[at],t)
            counts[status] += 1
            joined[seq] = dict(source_ms=at,received_ms=sample['received_ms'],ms=t,labels=labels,
                               objects=published[at],skipped=seq in skips)
        for rec in f.get('wire',{}).get(LD,[]):
            require(rec['source']=='S.rx' and 0<=rec['observed_sdk_ms']<=t,'决策来源')
            decision = decode(rec).behavior_decision
            behavior[str((decision.decision_valid,decision.behavior_type,decision.need_stop,
                          decision.target_obstacle_id,decision.decision_reason))] += 1
    require(stop and all(run.outcome[k]==v for k,v in stop.items()) and window.dispatch==points['dispatch']
            and window.limit==info['observation_ms']==t,'前车起算或试跑结束状态')
    require(t==m['last_ms']==90000 and len(published)==m['frame_count']==1801 and points['dispatch']>0,
            '前车从零时刻运动，观察窗没有按派发时刻延后')
    return dict(slot=m['campaign']['slot'],token=run.run_id,condition=row['id'],cid=digest(row),window_ms=t,
                dispatch_clock_end_ms=window.dispatch+t,extra_steps=window.dispatch//50,
                parameters=thresholds,marks=points,changes=changes,counts=counts,flags=flags,summary=summary,
                min_gap_m=gap_min[0],min_ms=gap_min[1],final_gap_m=gap,behavior=behavior,
                unpaired=sorted(source.keys()-joined.keys()),joined_digest=digest(joined),
                first_pair=next(iter(joined.values()),None),stable_follow=None)
