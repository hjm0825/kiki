"""从保留的 SDK 与 ROS 原始记录重建统计表。仓库根目录运行。"""
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import argparse
import gzip
import hashlib
import json
import math
import re
import sys

sys.path.insert(0, str(Path('S/tools/tad_sim').resolve()))
from history import RecordedRun, _measure


def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1048576),b''):
            h.update(block)
    return h.hexdigest()


def vector(values):
    a = sorted(values)
    if not a:
        return None
    return [len(a),*[round(a[math.ceil(q*len(a))-1],5) for q in [.5,.95,1]]]


def inspect(path):
    messages = defaultdict(list)
    health = defaultdict(list)
    timings = defaultdict(list)
    conditions = defaultdict(list)
    seen = set()
    ld_valid_degraded = 0
    with gzip.open(path) as stream:
        for line in stream:
            wall,clock,topic,v = json.loads(line)
            if topic!='health':
                messages[topic].append((wall,clock,v))
                continue
            key = v['module_id']
            health[key].append((wall,clock,v['health'],v['work_completed_sequence'],v['snapshot_sequence']))
            for issue in v['issues']:
                if issue['active']:
                    conditions[key+'/'+issue['code']+'/'+issue['reason']].append(clock)
            raw = dict(zip(v['evidence_keys'],v['evidence_values']))
            if key=='local_decision' and v['health']=='DEGRADED' and raw.get('decision_valid')=='true':
                ld_valid_degraded += 1
            for tag,value in raw.items():
                if not tag.startswith('completed_phase/') or not tag.endswith('/call_token'):
                    continue
                if (key,value) in seen:
                    continue
                seen.add((key,value))
                tag = tag.removesuffix('call_token')
                phase = tag.split('/')[1]
                if phase in ['CONTROL_CYCLE','ROUTE_REQUEST'] or key=='local_planner':
                    timings[key+'/'+phase].append(int(raw[tag+'work_duration_ns'])/1e6)
                if phase=='CONTROL_CYCLE':
                    for field,num in raw.items():
                        if field.startswith(tag+'source/cycle_stage_ns/'):
                            timings[field.split('/')[-1]].append(int(num)/1e6)
    clocks = messages['clock']
    gaps = [[(b[0]-a[0])/1e6, b[2]-a[2], a[2]] for a,b in zip(clocks,clocks[1:])]
    issues={}
    for key,stamps in conditions.items():
        rows = health[key.split('/')[0]]
        valid = [v for v in stamps if v is not None]
        issues[key] = dict(n=len(stamps),first_ros_ms=valid[0] if valid else None,
            last_ros_ms=valid[-1] if valid else None,
            next_ok_ros_ms=next((r[1] for r in rows if r[2]=='OK' and r[1] is not None and
                                 (not valid or r[1]>valid[-1])),None))
    summary = dict(raw_sha256=digest(path), samples={k:len(v) for k,v in messages.items()},
        stage=Counter(v[1] for w,t,v in messages['result']),
        result_errors=Counter(v[5] for w,t,v in messages['result']),
        curves=[[t,v[2]] for w,t,v in messages['input'] if v[1]],
        feedback=[[t,v[1]] for w,t,v in messages['feedback']],
        health={k:dict(status=Counter(r[2] for r in rows),
                       stationary=sum(a[3]==b[3] and a[4]<b[4] for a,b in zip(rows,rows[1:])),
                       last=rows[-1][2]) for k,rows in health.items()},
        issues=issues,ld_valid_degraded=ld_valid_degraded,
        wall_step_ms=vector(g[0] for g in gaps), max_gap=max(gaps),
        clock_not_50ms=sum(g[1]!=50 for g in gaps),
        timings_ms={k:vector(v) for k,v in timings.items()})
    return summary, messages, health


def drive(folder):
    run = RecordedRun(folder)
    assert run.status=='complete'
    summary, topics, health = inspect(folder/'observation.jsonl.gz')
    with run.connect() as db:
        states = [json.loads(raw) for raw, in db.execute('select data from frames order by t')]
    last = states[-1]
    sdk = json.loads((folder/'sdk-execution.json').read_bytes())
    assert sdk['steps']==len(states)
    task = sdk['task_start_ms']
    manifest = run.manifest
    snapshot = manifest['snapshot']
    actual = {n:json.loads((folder/(n+'-processes.json')).read_bytes()) for n in ['planning','control']}
    assert len(actual['planning'])==5 and len(actual['control'])==1
    assert manifest['version']['id']=='P1_Planning' and manifest['control']['id']=='C1_Control'
    assert manifest['step_ms']==50 and snapshot['traffic_random_seed']==55
    assert all(v['sdk_ms']==i*50 for i,v in enumerate(states))
    result = dict(id=run.run_id, scene=snapshot['scene_name'], task_start_ms=task,
        sdk_end_ms=last['sdk_ms'], task_duration_ms=last['sdk_ms']-task,
        sdk_frames=len(states), gaps=1+last['sdk_ms']//50-len(states),
        plan_status=Counter(v['plan_status'] for v in states),
        tracker=Counter(v['tracker_reason'] or 'not_ready' for v in states),
        final_pose=[last['x'],last['y'],last['yaw']], final_speed=last['speed'],
        event_steps=[e['sim_ms']//50 for e in run.events],
        **_measure(run), ros=summary,
        raw_sha256={f:digest(folder/f) for f in ['history.db','manifest.json',
            'navigation-stages.jsonl','planning-processes.json','control-processes.json']})
    if (folder/'pause.json').exists():
        pause = json.loads((folder/'pause.json').read_bytes())
        a,b = pause['wall']
        result['pause'] = dict(wall_s=b-a, sdk_ms=pause['sdk_ms'], heartbeat={})
        for name, rows in health.items():
            samples = [r for r in rows if a<=r[0]/1e9<=b]
            if samples:
                result['pause']['heartbeat'][name] = dict(
                    snapshots=[samples[0][4],samples[-1][4]],
                    completed=[samples[0][3],samples[-1][3]])
    return result, [manifest['version'],manifest['control'],snapshot,run.events]


def stress(directory):
    info, topics, _ = inspect(directory/'observation.jsonl.gz')
    spans = defaultdict(list)
    for phase, duration in re.findall(r'P1_TIMER (\w+) \d+ (\d+)',
                                      (directory/'native-planning.log').read_text(errors='replace')):
        spans[phase].append(int(duration)/1e6)
    assert spans['pose_tf'] and spans['bridge']
    info['probe_ms'] = {k:vector(v) for k,v in spans.items()}
    rows = [json.loads(line) for line in (directory/'events.jsonl').read_bytes().splitlines()]
    steps = [r for r in rows if r[2]=='step']
    info.update(id=directory.name, events=[r for r in rows if r[2]!='step'],
                plan_status=Counter(r[-1] for r in steps), speed_max=max(r[3] for r in steps),
                tracker=Counter(r[6] or 'not_ready' for r in steps),
                applied=sum(r[4] for r in steps), steps=len(steps))
    injection=next((r for r in rows if r[2]=='injection'),None)
    if injection:
        t=injection[1]
        stop=next((r for r in steps if r[1]>=t and r[3]==0),None)
        command=[v for _,clock,v in topics['trajectory'] if clock and clock>=t+1000]
        info['response']=dict(stop_ms=stop[1] if stop else None,stop_x=stop[7] if stop else None,
            authorized_at_stop=stop[4] if stop else None, commands=Counter(v[1] for v in command),
            zero_length_histogram=Counter(v[2] for v in command if v[3]==0),
            failed_control_codes=Counter(v[5] for _,clock,v in topics['result']
                if clock and clock>=t+1000 and v[1]==1 and not v[7]))
    if directory.parent.name=='cancel':
        t = next(r[1] for r in rows if r[2]=='cancel')
        rest = [r for r in steps if r[1]>=t]
        info['cancel'] = dict(sdk_request_ms=t,
            no_authorization_ms=next((r[1] for r in rest if not r[4]),None),
            stop_ms=next((r[1] for r in rest if r[3]==0),None),
            inputs=[[w,clock,v] for w,clock,v in topics['input'] if v[-1]==2],
            trajectory=[[w,clock,v] for w,clock,v in topics['trajectory']
                        if clock is not None and clock>=t+1000][:8])
    return info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    args = parser.parse_args()
    data = {}
    groups = defaultdict(list)
    conditions = {}
    for d in sorted((args.root/'runs').iterdir()):
        record, inputs = drive(d)
        scene = record['scene']
        assert conditions.setdefault(scene,inputs)==inputs
        if record['ros']['health'] and 'pause' not in record:
            groups[scene].append(record)
        data[d.name] = record
    spreads = {}
    for name,items in groups.items():
        assert len(items)>=2
        def bounds(values):
            return [min(values),max(values)]
        valid_stops = [(r['stop']['x'],r['stop']['y']) for r in items if r['stop']['status']=='event']
        spreads[name] = dict(ids=[r['id'] for r in items],
            decel_ms=bounds([r['deceleration']['sim_ms'] for r in items if r['deceleration']['status']=='event']),
            decel_after_dispatch_ms=bounds([r['deceleration']['sim_ms']-r['task_start_ms']
                for r in items if r['deceleration']['status']=='event']),
            stop_distance_m=max((math.dist(a,b) for a,b in combinations(valid_stops,2)),default=None),
            duration_ms=bounds([r['task_duration_ms'] for r in items]))
    assert len(spreads)==2
    pressure = {p.parent.name:stress(p) for p in sorted((args.root/'timing').glob('*/*'))}
    assert set(pressure)=={'long','slow','replace','cancel','takeover','failure','overshoot','pause'}
    print(json.dumps(dict(conditions=conditions,spreads=spreads,runs=data,pressure=pressure),
                     indent=2,ensure_ascii=False))


if __name__=='__main__':
    main()
