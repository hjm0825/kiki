"""Q20.1、.2、.6、.7 逐车回读部分回归，区分车尾越过 A 与整车回归本车道。"""
import argparse
import json
import math
from pathlib import Path

import yaml

from adapter.editable_world import box
from first_trace import T100
from formal import BATCH, PLAN, approved, digest, require
from formal_archive import Catalog
from formal_gate import DOCS, PILOT, _stamp
from formal_return import measure, positions
from formal_static_profile import ORIGIN
from formal_transition import BOOT
from history import read_run
from probes.formal_ld_check import inspect
from probes.formal_multi_check import measure as multi, match_earliest
from probes.isolated import ROOT
from release_store import digest_file


def timing(obj, report):
    def at(key):
        return obj[key][0]['first_ms'] if obj[key] else None
    stamp = obj['forwarded']
    ld = report['first_ld']
    require(report['visible_ms']==at('visible') and
            report['forwarded']==(dict(ms=stamp['ms'],source_ms=stamp['source_ms'],
                                       sequence=stamp['proof']['sequence']) if stamp else None),
            '多障碍复算与输入复算的首次目标时间不符')
    return dict(created_ms=obj['created_ms'], view_ms=at('in_view'), visible_ms=at('visible'),
                forwarded_ms=stamp['ms'] if stamp else None,
                ld_source_ms=ld['sample_ms'] if ld else None,
                ld_received_ms=ld['received_ms'] if ld else None,
                ld_snapshot_ms=ld['snapshot_ms'] if ld else None)


def inspect_return(run, row, reference, original=None):
    m = run.manifest
    mode, campaign_cid = m['mode'], m['campaign']['cid']
    manifest = digest_file(run.path/'manifest.json')
    require(manifest==reference and row['clause'] in ('Q20.1','Q20.2','Q20.6','Q20.7') and
            row['category']=='S02' and mode in ('pilot','formal') and
            m[mode]['condition_sha256']==digest(row) and (mode=='pilot' or campaign_cid==digest(row)),'非适用的多障碍条件或来源')
    detail = multi(run,row)
    if original is not None:
        match_earliest(detail, original['frames'],'forwarded')
    evidence = inspect(run)
    trace, layout = detail['trace'],detail['layout']
    records = trace['objects']
    a = str(layout['initial'][0]['id'])
    require(records.keys()==evidence['objects'].keys() and a in records and
            layout['initial'][0]['s']==[39.,41.] and layout['initial'][0]['y']==[-1.,1.] and
            evidence['manifest']==manifest and evidence['token']==run.run_id and
            evidence['cid']==campaign_cid,'AB 实体或输入快照身份')
    others = [k for k in records if k!=a]
    added = row['clause']=='Q20.7'
    if others:
        b, = others
        target = records[b]
        times = timing(target,evidence['objects'][b])
        near = min(x for x,y in box(target['geometry']))-ORIGIN[0]
        require((added and times['created_ms']>0) or (not added and times['created_ms']==0
                and near==layout['initial'][1]['s'][0]),'静态或新增 B 实际布置')
    else:
        require(added, '缺少静态 B')
        b, near, times = None,None,dict(created_ms=None)
    body = yaml.safe_load(T100.read_bytes())['envelope_m']
    samples = list(positions(run.frames({'motion'}),body))
    result = measure(samples,41.,near,times)
    def ms(v):
        return v['ms'] if v else None
    visits = trace['left_lane_visits']
    require(ms(result['first_left'])==(visits[0]['first_ms'] if visits else None)
            and ms(result['entire_past_a'])==records[a]['passed_ms']
            and ms(trace['first_full_return'])==(result['full_returns'][0]['start']['ms']
                                                if result['full_returns'] else None)
            and result['frames']==trace['frames']==evidence['frames'] and
            math.isclose(result['distance_m'],trace['final']['distance_m'],abs_tol=1.e-9),
            '整车通过 A、越线、回归、弧长或末帧与独立测量不符')
    crucial = {samples[-1]['ms']}
    for key in ('first_left','tail_past_a','entire_past_a','first_reach_b','first_full_before_b'):
        if result[key]:
            crucial.add(ms(result[key]))
    for leg in result['steps']+result['in_gap']+result['full_returns']+[result['max_centering_before_b']]:
        if leg:
            crucial.update(leg[k]['ms'] for k in ('start','first_sample','end') if k in leg)
    for t in sorted(crucial):
        point = run.at(t,observed=True)
        require(point['status']=='ok' and point['sample_ms']==t and not point['gaps'], '回归关键帧不可回读')
        f = point['frame']
        expected = samples[t//50]
        require(f['x']-ORIGIN[0]==expected['s_m'] and f['y']-ORIGIN[1]==expected['y_m']
                and f['speed']==expected['speed_mps'] and f['yaw']==expected['yaw_rad'], '回归关键帧位姿差异')
    return dict(token=run.run_id, slot=evidence['slot'], kind=evidence['kind'], manifest=manifest,
                campaign_cid=campaign_cid, cid=digest(row), clause=row['clause'], a=a, b=b, near_b_m=near,
                b_input=evidence['objects'].get(b), events=detail['sweep']['events'],
                review_digest=digest(detail),ld_digest=digest(evidence),replayed_ms=sorted(crucial),result=result)


def check(closed, slots, pilot):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes()
            and (slots or pilot) and len(slots)==len(set(slots)), '仅核验已关闭目录及指定的不重复位置')
    repo = ROOT.parent
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    catalog = Catalog(state,ROOT)
    rows = {digest(r):r for r in approved(state)[0] if r['category']=='S02'}
    require(_stamp(repo)==BOOT and len(rows)==121,'试跑来源或计划变化')
    trials, real = [], []
    if pilot:
        old = json.loads((repo/DOCS/'formal/multi-check-21.json').read_bytes())
        require(old['plan']==PLAN and old['monitor']==BOOT and old['vehicle']==digest_file(T100)
                and [p['slot'] for p in old['pilot']]==[4,5,6], '试跑源凭证变化')
        for record in old['pilot']:
            run = read_run(repo/PILOT/'runs',record['token'])
            require(run.manifest['mode']=='pilot' and run.manifest['campaign']['slot']==record['slot'],
                    '试跑身份变化')
            value = inspect_return(run,rows[record['cid']],record['manifest'])
            require(value['review_digest']==digest({k:record[k] for k in ('layout','trace','sweep','keyframes')}),
                    '与原多障碍凭证复算不一致')
            trials.append(value)
    by_slot = {e['slot']:k for k,e in catalog.entries.items()}
    for n in slots:
        token = by_slot[n]
        item = catalog.entries[token]
        result = catalog.results[token]
        require(result['platform']=='通过' and not result.get('halt') and result['run_id']==token
                and item['campaign']['batch']==BATCH and item['result']==digest(result), '仅复核有效正式实录')
        value = inspect_return(catalog.recorded_run(token),rows[item['campaign']['cid']],item['manifest'],result['review'])
        require(value['slot']==n,'实录位置变化')
        real.append(value)
    require(digest_file(state/'batches.sqlite')==ledger and _stamp(repo)==BOOT,'原台账或资料变化')
    return dict(source=closed.name, batch=BATCH, plan=PLAN, ledger=ledger, pilot=trials, formal=real,
                note='横移前后相邻两帧限定动作时段。LD 只记录可定位的输入快照。时序不证明因果，安全判定另按连续扫掠。')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    parser.add_argument('slots',type=int,nargs='*')
    parser.add_argument('--pilot',action='store_true')
    a = parser.parse_args()
    print(json.dumps(check(a.closed.resolve(strict=True),a.slots,a.pilot),ensure_ascii=False,allow_nan=False))
