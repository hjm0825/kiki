"""Q19–Q20 从 GP、LP 和 LD 原始消息逐点复算直道宽度。只读，不修改签发和判定。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from formal import BATCH, PLAN, approved, digest, require
from formal_archive import Catalog
from formal_review import readback
from formal_scene import eligible, hashes, layout
from formal_stop import matches as forbidden
from probes.isolated import ROOT
from release_store import digest_file


def check_limit(limit, lane, mode):
    require((limit.name, limit.lanewidth, limit.left_lanenum, limit.right_lanenum,
             limit.maxspeed, limit.obstype, limit.direct) == ('static', lane, 1, 0, 1.5, mode, 3),
            '静态直道汇总参数或避障模式')


def stations(points):
    xs = [p.x for p in points]
    require(len(xs) > 1 and all(math.isfinite(x) and 130 <= x <= 230 for x in xs)
            and all(a < b for a, b in zip(xs, xs[1:]))
            and all(abs(p.y - 330.) < 1e-8 for p in points), '直道中心线偏移或顺序')
    return xs


def curve_points(curve, lane, mode):
    """只接受逐点输入。空数组的历史回退可能把右侧 0 道解释为 1 道。"""
    require(curve.id == 'static', '路径路段')
    check_limit(curve.limit, lane, mode)
    xs = stations(curve.points)
    for key, expected in [('lanewidth', lane), ('llanenum', 1), ('rlanenum', 0)]:
        values = getattr(curve, key)
        require(len(values) == len(xs) and all(v == expected for v in values), '逐点数组 ' + key)
    return xs


def context_points(ctx, lane):
    require(ctx.map_element_valid and len(ctx.lane_boundaries) == len(ctx.road_boundaries) == 1,
            '缺有效车道或道路边界')
    line, road = ctx.lane_boundaries[0], ctx.road_boundaries[0]
    require(line.lane_id == road.road_id == 'static' and line.lane_width == lane
            and (road.road_width, road.left_boundary_offset, road.right_boundary_offset) == (lane, lane, 0),
            '道路边界汇总值')
    xs = stations(line.centerline.points)
    require(all(p.yaw == 0 for p in line.centerline.points), '静态直道路向')
    for field, offset in [(line.left_boundary, lane), (road.left_road_boundary, lane),
                          (line.right_boundary, 0), (road.right_road_boundary, 0)]:
        require(len(field.points) == len(xs) and all(
            p.x == x and abs(p.y - 330. - offset) < 1e-8 and p.yaw == 0
            for x, p in zip(xs, field.points)), '实际边界折线与逐点宽度不一致')
    return xs, (line.lane_change_left_allowed, line.lane_change_right_allowed)


def check_width(width, lane):
    require(width.road_width_valid and (width.left_available_width, width.right_available_width,
            width.matched_road_width, width.available_drivable_width, width.left_boundary_offset,
            width.right_boundary_offset) == (lane, 0, lane, lane, lane, 0), '宽度上下文不符')


def measure(run, row):
    from first_wire import GP, LP, WIDTH, RULE, LD
    from pilot_readback import decode
    cfg = readback(run)
    m = run.manifest
    lane = row['params']['lane_m']
    limits = layout(row)[3]
    mode = 0 if forbidden(row) else 1
    require(m['formal']['condition_sha256'] == digest(row)
            and tuple(m['formal']['lateral_m']) == limits
            and tuple(m['snapshot'][k] for k in ('bundle_id','map_sha256','xodr_sha256')) == hashes(row)
            and cfg['road']['width'] == lane and cfg['road']['obstype'] == mode, '实录与冻结条件')
    topics = {GP:'sta_nav_msgs/msg/RoutePath', LP:'ld_decider_msgs/msg/PlanningInput',
              WIDTH:'ld_local_decision_output_msgs/msg/RoadWidthContextMsg',
              RULE:'ld_local_decision_output_msgs/msg/MapElementContextMsg',
              LD:'ld_local_decision_output_msgs/msg/LocalDecisionFrameMsg'}
    counts, empty, points = Counter(), Counter(), Counter()
    first, last, flags, profiles = {}, {}, Counter(), {}
    wire = {'wire:' + k for k in topics}
    for i, frame in enumerate(run.frames(wire)):
        t = frame['sim_ms']
        require(t == i * 50, '录制帧序错误')
        for topic, expected in topics.items():
            for rec in frame.get('wire', {}).get(topic, []):
                require(rec['type'] == expected and rec['source'] == ('S.rx' if topic == LD else 'S.monitor')
                        and 0 <= rec['observed_sdk_ms'] <= t, '接收来源、类型或时刻')
                msg = decode(rec)
                ref = dict(ms=t, observed_ms=rec['observed_sdk_ms'], sequence=rec['sequence'])
                xs = None
                if topic == GP:
                    if not msg.curves:
                        empty[topic] += 1
                        continue
                    curve, = msg.curves
                    xs = curve_points(curve, lane, mode)
                elif topic == LP:
                    check_limit(msg.nav_limit, lane, mode)
                    if not msg.has_curve:
                        empty[topic] += 1
                        continue
                    xs = curve_points(msg.curve, lane, mode)
                else:
                    width = msg.road_width_context if topic == LD else msg
                    ctx = msg.map_element_context if topic == LD else msg
                    if ((topic in (LD, WIDTH) and not width.road_width_valid)
                            or (topic in (LD, RULE) and not ctx.map_element_valid)):
                        empty[topic] += 1
                        continue
                    if topic in (LD, WIDTH):
                        check_width(width, lane)
                    if topic in (LD, RULE):
                        xs, side = context_points(ctx, lane)
                        flags[(topic, *side)] += 1
                if xs:
                    points[topic] += len(xs)
                    signature = digest(xs)
                    item = profiles.setdefault(signature, dict(count=len(xs), x_m=[xs[0],xs[-1]], topics=Counter()))
                    item['topics'][topic] += 1
                counts[topic] += 1
                if topic not in first:
                    first[topic] = dict(ref, payload=digest(rec['cdr_zlib']))
                last[topic] = ref
    require(i+1 == m['frame_count'] and t == m['last_ms'], '末帧不符')
    complete = {GP, LP, LD, RULE}
    common = sorted(k for k, v in profiles.items() if set(v['topics']) == complete)
    return dict(slot=m['campaign']['slot'], token=run.run_id, kind=m['campaign']['kind'],
                condition=row['id'], mode=mode, first=first, last=last, messages=counts, points=points,
                empty_or_invalid=empty, missing=sorted(topics.keys() - counts.keys()),
                profiles=profiles, common_profiles=common, road_bounds_m=list(limits),
                internal_bounds_m=[0, lane], authorization='未通过',
                flags=[dict(topic=k, left=l, right=r, messages=n) for (k,l,r),n in sorted(flags.items())])


def check(closed, slots):
    require(closed.parent == ROOT/'runs' and (closed/'before.json').read_bytes()
            == (closed/'after.json').read_bytes(), '只读核对关闭副本')
    require(slots and len(set(slots)) == len(slots), '位置重复或为空')
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    catalog = Catalog(state, ROOT)
    rows, candidates, *_ = approved(state)
    frozen = {digest(r): r for r in rows if eligible(r, candidates)}
    entries = {e['slot']:(k,e) for k,e in catalog.entries.items()}
    results = []
    for slot in slots:
        require(slot in entries, '指定位置没有已封存实录')
        token, entry = entries[slot]
        row = frozen[entry['campaign']['cid']]
        result = measure(catalog.recorded_run(token), row)
        require(result['slot'] == slot and result['token'] == token, '录制编号或位置错配')
        results.append(dict(result, manifest=entry['manifest'], source=entry['origin']))
    require(digest_file(state/'batches.sqlite') == ledger, '核查时台账变化')
    return dict(source=closed.name, ledger=ledger, batch=BATCH, plan=PLAN, records=results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('closed', type=Path)
    parser.add_argument('slots', nargs='+', type=int)
    args = parser.parse_args()
    print(json.dumps(check(args.closed.resolve(strict=True), args.slots), ensure_ascii=False, allow_nan=False))
