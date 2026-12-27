"""Q19.5 与 Q20.6 阻塞复核。等待分支调用、计数值和车身实际低速时长分别取证。"""
import argparse
from collections import Counter
import re
import json
import math
from pathlib import Path

import yaml

from adapter.adapter_core import Pose2D
from adapter.editable_world import ego_box, box, object_id
from first_trace import T100
from formal import BATCH, PLAN, approved, digest, require
from formal_archive import Catalog
from formal_gate import DOCS, PILOT, _stamp
from formal_scene import inputs
from formal_static_profile import ORIGIN, StopIntervals
from formal_transition import BOOT
from history import read_run
from pilot import inputs as pilot_inputs
from probes.formal_block_check import COUNT, counted
from recording_storage import logs, open_log
from probes.isolated import ROOT
from release_store import digest_file


def summarize(samples, stops, stamps, end):
    """同一低速区间保留多个停因。低速确认前后的计数按源时刻分列。"""
    require(samples and len(samples)*50 == end+50 and all(v['ms'] == i*50 for i,v in enumerate(samples)),
            '车身状态序列')
    require(all(0 <= t <= end and t % 50 == 0 for t in stamps)
            and all(a <= b for a,b in zip(stamps,stamps[1:])), '等待回执顺序')
    require(all(math.isfinite(s[k]) for s in samples for k in ('speed_mps','s_m','y_m','front_gap_m'))
            and all(type(s['target_present']) is bool for s in samples)
            and all(a['target_present'] or not b['target_present'] for a,b in zip(samples,samples[1:])),
            '车身状态或目标存续时序')
    report = []
    previous = -1
    for stop in stops:
        lo, confirm, hi = (stop[k] for k in ('first_ms','confirmed_ms','last_ms'))
        require(previous < lo and confirm == lo+1000 <= hi <= end and lo % 50 == hi % 50 == 0,
                '停车起止或确认时刻')
        section = samples[lo//50:hi//50+1]
        require(all(math.isfinite(s['speed_mps']) and abs(s['speed_mps']) <= .05 for s in section),
                '低速区间存在运动帧')
        resume = stop.get('motion_resumed_ms')
        require((hi == end and resume is None) or
                (hi < end and resume == hi+50 and abs(samples[resume//50]['speed_mps']) > .05),
                '重新运动时刻')
        previous = hi
        standstill = section[20:]
        first = standstill[0]
        def drift(s):
            return math.hypot(s['s_m']-first['s_m'], s['y_m']-first['y_m'])
        reports = [t for t in stamps if confirm <= t <= hi]
        blocked = [s for s in standstill if s['target_present']]
        present = dict(first_ms=confirm, last_ms=blocked[-1]['ms'],
                       duration_ms=blocked[-1]['ms']-confirm,
                       min_front_gap_m=min(s['front_gap_m'] for s in blocked),
                       max_rear_drift_m=max(map(drift,blocked)),
                       peak_abs_speed_mps=max(abs(s['speed_mps']) for s in blocked),
                       wait_messages=sum(t<=blocked[-1]['ms'] for t in reports)) if blocked else None
        report.append(dict(**stop, duration_after_confirm_ms=hi-confirm, start=section[0], while_present=present,
                           confirmed=first, last=section[-1], peak_speed=max(standstill,key=lambda a:abs(a['speed_mps'])),
                           rear_drift_m=max(map(drift,standstill)), min_front_gap_m=min(s['front_gap_m'] for s in standstill),
                           controls=Counter(s['reason'] for s in standstill), wait_messages=len(reports),
                           first_wait_ms=reports[0] if reports else None, last_wait_ms=reports[-1] if reports else None))
    return dict(stops=report, final_low_confirmed=bool(report and report[-1]['last_ms']==end),
                target_present_at_end=samples[-1]['target_present'],
                outside_confirmed_stop=len(stamps)-sum(item['wait_messages'] for item in report))


def wait_groups(path):
    """用 move_base 的成功分支确定计数重置，不能凭长时间间隔猜测重置。"""
    groups = []
    active = None
    reset = None
    pending = False
    for file in logs(path, 'glog/*/move_base/move_base_2*'):
        with open_log(path,file) as stream:
            for n, line in enumerate(stream,1):
                place = dict(file=str(file.relative_to(path)), line=n)
                require('obs wait over. start replan' not in line, '超时重规划需另核')
                if 'compute_velocity_command:1 setlimitok:1' in line:
                    require(not pending, '缺等待计数日志')
                    reset, active = place, None
                if 'error_obstacle_stop' in line:
                    require(not pending, '等待分支与计数日志不同步')
                    if active is None:
                        active = dict(first=place, reset=reset, calls=0, logged=0)
                        groups.append(active)
                    active['last'] = place
                    pending = active['calls'] % 10 == 0
                    active['calls'] += 1
                if 'and replan globalpath' in line and 'sleep ' in line:
                    m = re.search(r'sleep (\d+) of 5000 seconds, and replan globalpath',line)
                    require(pending and m and int(m[1]) == active['logged'], '等待分支或日志计数不符')
                    active['logged'] += 1
                    pending = False
    require(not pending, '末次等待计数行缺失')
    return groups


def verify_order(counter):
    for a,b in zip(counter,counter[1:]):
        require(a['sequence'] < b['sequence'] and a['monotonic_ns'] < b['monotonic_ns']
                and a['stamp_ms'] <= b['stamp_ms'], '同源时刻仍须按独立接收顺序逐条验证')
    return Counter(b['stamp_ms']-a['stamp_ms'] for a,b in zip(counter,counter[1:]))


def measure(run, row, marks=None):
    from pilot_readback import decode
    m = run.manifest
    require(m['mode'] in ('pilot','formal') and m['recording']=='locked' and run.locked
            and run.status=='complete' and m[m['mode']]['condition_sha256']==digest(row)
            and m['step_ms']==50 and tuple(m[m['mode']]['origin_m'])==ORIGIN, '静态等待实录身份')
    bars = m['snapshot']['barriers']
    builder = pilot_inputs if m['mode']=='pilot' else inputs
    require(bars == m['binding']['barriers'] == builder(row)['barriers'], '静态障碍初始布置')
    obstacle = bars[-1]['command']
    target = object_id(obstacle)
    wall = min(x for x,y in box(obstacle))
    ox,oy = ORIGIN
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    wait = m['binding']['planning']['values']['move_base/obs_time']
    groups = wait_groups(run.path)
    indices = [(g,i) for g in groups for i in range(g['calls'])]
    tracker = StopIntervals()
    samples, counter = [], []
    first_seen = removed = None
    for i, f in enumerate(run.frames({'motion','control','decision','world','observation','wire:'+COUNT})):
        t = f['sim_ms']
        require(t == i*50 == f['sdk_ms'] == f['world']['ms'] == f['observation']['sample_ms']
                and f['world']['token']==run.run_id, '时刻或运行号')
        seen = f['observation']['capture']['ids']
        obstacles = {o['id']:o for o in f['objects']}
        if target in obstacles:
            o = obstacles[target]
            require(removed is None and o['kind']=='static' and o['source']=='S' and o['created_ms']==0
                    and o['speed']==0 and box(o)==box(obstacle), '等待期间障碍发生变化')
        else:
            require(row['cases'][0]=='S01-05' and target not in seen and i>0, '未规定的清障')
            if removed is None:
                removed = t
        if target in seen and first_seen is None:
            first_seen = t
        tracker.observe(f)
        ctrl = f['control']
        received = f['outputs'].get('tracker') or {}
        cause = ('拒控' if not ctrl['accepted'] else received.get('reason') or '缺原因'
                 if received.get('sequence') == ctrl['sequence'] else '序号不匹配')
        poly = ego_box(Pose2D(f['x'],f['y'],f['yaw']),shape)
        samples.append(dict(ms=t, speed_mps=f['speed'], s_m=f['x']-ox, y_m=f['y']-oy, yaw_rad=f['yaw'],
                            front_gap_m=wall-max(x for x,y in poly), target_present=target in obstacles,
                            reason=cause))
        for rec in f.get('wire',{}).get(COUNT,[]):
            require(len(counter) < len(indices), '等待消息多于执行分支')
            group, index = indices[len(counter)]
            message = counted(rec,t,decode(rec),index,wait)
            group.setdefault('first_ms', message['stamp_ms'])
            group['last_ms'] = message['stamp_ms']
            counter.append(message)
    require(len(counter) == len(indices), '等待分支与消息数不一致')
    require(len(samples)==m['frame_count'] and samples[-1]['ms']==m['last_ms'], '末帧')
    if marks is not None:
        stops = tracker.result(marks)
    else:
        stops = tracker.stops
    stamp = [r['stamp_ms'] for r in counter]
    result = summarize(samples, stops, stamp, m['last_ms'])
    result.update(first_seen_ms=first_seen, removed_ms=removed, target=target, target_near_s_m=wall-ox,
                  token=run.run_id, manifest=digest_file(run.path/'manifest.json'), slot=m['campaign']['slot'],
                  kind=m['campaign']['kind'], frames=len(samples), first_planner_stop_ms=tracker.planner,
                  count=len(counter), counter_digest=digest(counter), first=counter[:1], last=counter[-1:],
                  groups=groups, intervals_ms=verify_order(counter))
    return result


def check(closed, slots, pilot):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅核实已结束的采集')
    repo = ROOT.parent
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    catalog = Catalog(state,ROOT)
    rows = {digest(r):r for r in approved(state)[0]}
    require(_stamp(repo)==BOOT and len(set(slots))==len(slots) and (slots or pilot), '来源监视值或位置重复')
    records, trials = [], []
    if pilot:
        doc = json.loads((repo/DOCS/'formal/multi-check-21.json').read_bytes())
        ref, = [r for r in doc['pilot'] if r['slot']==6]
        run = read_run(repo/PILOT/'runs',ref['token'])
        require(run.manifest['mode']=='pilot' and run.manifest['campaign']['slot']==6
                and digest_file(run.path/'manifest.json')==ref['manifest'], '试跑原件')
        trials.append(measure(run,rows[ref['cid']]))
    by_slot = {v['slot']:k for k,v in catalog.entries.items()}
    for slot in slots:
        token = by_slot[slot]
        entry = catalog.entries[token]
        row = rows[entry['campaign']['cid']]
        result = catalog.results[token]
        require(result['platform']=='通过' and not result.get('halt') and
                (row['cases'][0] in ('S01-05','S01-06','S01-08') or row['clause']=='Q20.6'
                 or row['clause'] in ('Q19.1','Q19.2','Q19.3','Q19.4') and row['category']=='S01'),
                '非本项有效的静障条件')
        record = measure(catalog.recorded_run(token),row,result['review'])
        require(record['slot']==slot and record['manifest']==entry['manifest'], '来源与实录位置')
        records.append(record)
    require(digest_file(state/'batches.sqlite')==ledger and _stamp(repo)==BOOT, '历史台账或原件变化')
    return dict(source=closed.name, ledger=ledger, batch=BATCH, plan=PLAN, pilot=trials, formal=records,
                note='车头间距是到目标近端所在横断面的纵向投影，清障后仅作位置参考。等待计数不代替实测时长。')


if __name__=='__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('closed',type=Path)
    cli.add_argument('slots',type=int,nargs='*')
    cli.add_argument('--pilot',action='store_true')
    args = cli.parse_args()
    print(json.dumps(check(args.closed.resolve(strict=True),args.slots,args.pilot),ensure_ascii=False,allow_nan=False))
