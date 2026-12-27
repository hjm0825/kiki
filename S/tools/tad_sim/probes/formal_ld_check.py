"""核对静障实录中 LD 接收的源样本。转发和 LD 订阅分属两条链路。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re

from first_trace import sensor
from formal import BATCH, PLAN, digest, require
from formal_archive import Catalog
from formal_gate import DOCS
from formal_gate import PILOT, _stamp
from formal_transition import BOOT
from history import read_run
from probes.isolated import ROOT
from recording_storage import logs, open_log
from release_store import digest_file


def snapshots(path):
    """输入日志有计数和序号，只有输出标记包含源戳和可识别的目标编号。"""
    entries = {}
    for file in logs(path, 'glog/local_decision_2*'):
        with open_log(path, file) as stream:
            for n, line in enumerate(stream, 1):
                if '[动态绕障] [输入快照]' not in line:
                    continue
                fields = dict(re.findall(r'(\w+)=([^\s]+)', line))
                seq = int(fields['seq'])
                require(seq not in entries, '重复的 LD 决策序号')
                entries[seq] = dict(file=str(file.relative_to(path)), line=n,
                                    received=int(fields['received_perception']),
                                    age_s=float(fields['age_perception']),
                                    count=int(fields['objects']),
                                    predictions=int(fields['prediction_points']))
    return entries


def reconcile(sample, labels, log, ids, frame_ms):
    """只将同时有输入日志、标签、同源感知的目标归入可定位记录。"""
    at, snap, recv = (sample[k] for k in ('sample_ms', 'snapshot_ms', 'received_ms'))
    require(all(math.isfinite(t) for t in (at, snap, recv))
            and 0 <= at <= recv <= snap <= frame_ms and at % 50 == 0, 'LD 输入时钟或顺序')
    require(len(set(ids)) == len(ids) == sample['objects'], 'LD 数量与实际感知不符')
    require(len(set(labels)) == len(labels) and set(labels) <= set(ids), 'LD 目标重复或错号')
    if log is None:
        return '缺输入日志'
    # 调试文字把秒数保留三位小数。不得跨仿真步取最近的记录。
    require(log['received'] == 1 and log['count'] == len(ids)
            and log['predictions'] == 101 * len(ids)
            and abs(1000 * log['age_s'] - (snap - recv)) <= .50001,
            'LD 日志与标记的接收时间、对象数或预测不符')
    if len(labels) != len(ids):
        return '目标标签不完整'
    return '已核对'


def inspect(run):
    from first_wire import VIS, OBJECTS, visual
    from pilot_readback import decode
    m = run.manifest
    require(run.locked and run.status == 'complete' and m['recording'] == 'locked'
            and m['mode'] in ('pilot', 'formal') and m['step_ms'] == 50, '仅核对锁定录制')
    loaded = json.loads((run.path / 'module-readback.json').read_bytes())
    params = loaded['parameters']
    topic = params['local_decision_node/dynamic_decision.topics.perception']
    require(loaded['token'] == run.run_id and not loaded['differences']
            and params['local_decision_node/dynamic_decision.enabled'] is True
            and topic == '/perception/prediction/objects', 'LD 订阅或参数不符')
    lines = snapshots(run.path)
    sources, objects, matches = {}, {}, {}
    counts = Counter()
    flags = Counter()
    for i, f in enumerate(run.frames({'observation', 'world', 'wire:'+VIS, 'wire:'+OBJECTS})):
        t, obs = f['sim_ms'], f['observation']
        require(t == i * 50 == obs['sample_ms'] == obs['delivered_ms'] == obs['capture']['ms']
                and f['world']['token'] == run.run_id, '缺帧、时序或运行号')
        ids = [str(k) for k in obs['capture']['ids']]
        sources[t] = ids
        for o in f['objects']:
            require(o['kind'] == 'static' and o['source'] == 'S' and o['speed'] == 0, '非静止障碍')
            objects.setdefault(str(o['id']), dict(visible_ms=None, forwarded=None, first_ld=None, ld_samples=0))
        for k in ids:
            if objects[k]['visible_ms'] is None:
                objects[k]['visible_ms'] = t
        for rec in f.get('wire', {}).get(OBJECTS, []):
            require(rec['source'] == 'S.monitor' and 0 <= rec['observed_sdk_ms'] <= t
                    and rec['type'] == 'ld_local_decision_output_msgs/msg/ObstacleInfoArrayMsg',
                    '转发消息来源或时刻')
            msg = decode(rec)
            at = round(msg.header.timestamp * 1000) - rec['clock_origin_ms']
            require(sources.get(at) == [o.obstacle_id for o in msg.obstacles], '转发源样本或编号错误')
            for o in msg.obstacles:
                item = objects[o.obstacle_id]
                if not item['forwarded']:
                    item['forwarded'] = dict(ms=t, source_ms=at, sequence=rec['sequence'])
                flags[o.is_static, o.is_dynamic, o.obstacle_velocity] += 1
        for rec in f.get('wire', {}).get(VIS, []):
            require(rec['source'] == 'S.monitor' and rec['type'] == 'visualization_msgs/msg/MarkerArray'
                    and 0 <= rec['observed_sdk_ms'] <= t, 'LD 标记来源或时刻')
            marks = [a for a in decode(rec).markers if a.action == 0]
            status = [a for a in marks if a.ns == 'dynamic_decision/status']
            if not status:
                counts['缺状态标记'] += 1
                continue
            mark, = status
            sample = visual(mark, rec['clock_origin_ms'])
            if not sample:
                counts['无源时刻'] += 1
                continue
            seq = sample['seq']
            require(seq not in matches, '重复标记序号')
            at = sample['sample_ms']
            labels = [a for a in marks if a.ns.startswith('dynamic_decision/target/')
                      and a.ns.endswith('/label') and a.text.startswith('ID=')]
            require(at in sources and all(a.header.stamp == mark.header.stamp for a in labels),
                    '缺少对应源帧或标签时刻不一致')
            label_ids = [a.text.split()[0][3:] for a in labels]
            log = lines.get(seq)
            status = reconcile(sample, label_ids, log, sources[at], t)
            counts[status] += 1
            matches[seq] = dict(sample, status=status, frame_ms=t, ids=label_ids,
                                marker=rec['sequence'], observed_ms=rec['observed_sdk_ms'],
                                payload=digest(rec['cdr_zlib']))
            if status != '已核对' or not label_ids:
                continue
            original = run.at(at, observed=True)
            require(original['status'] == 'ok' and not original['gaps'] and original['sample_ms'] == at
                    and list(map(str, sensor(original['frame'])[0])) == sources[at], 'LD 源感知原件不符')
            for label, key in zip(labels, label_ids):
                item = objects[key]
                item['ld_samples'] += 1
                if not item['first_ld'] or seq < item['first_ld']['seq']:
                    item['first_ld'] = dict(matches[seq], log=log, label=label.text, status_text=mark.text)
    require(len(sources) == m['frame_count'] and max(sources) == m['last_ms'], '实录末帧')
    first = {}
    for seq, record in sorted(lines.items()):
        if record['received']:
            first.setdefault(str(record['count']), dict(seq=seq, **record))
    return dict(token=run.run_id, manifest=digest_file(run.path/'manifest.json'), frames=len(sources),
                slot=m['campaign']['slot'], kind=m['campaign']['kind'], cid=m['campaign']['cid'],
                subscription=topic, forwarded_topic=OBJECTS, objects=objects, logs=len(lines),
                first_by_count=first, markers=counts, matched_digest=digest(matches),
                flags=[dict(static=k[0], dynamic=k[1], velocity=k[2], count=v) for k,v in sorted(flags.items())])


def check(closed, category):
    require(closed.parent == ROOT/'runs' and (closed/'before.json').read_bytes() ==
            (closed/'after.json').read_bytes(), '仅核对已关闭的隔离目录')
    repo = ROOT.parent
    require(_stamp(repo) == BOOT, '试跑资料变化')
    state = closed/'S/runs/tad-sim'
    catalog = Catalog(state, ROOT)
    ledger = digest_file(state/'batches.sqlite')
    summary = dict(source=closed.name, ledger=ledger, batch=BATCH, plan=PLAN,
                   note='仅报告留存且能匹配的 LD 输入快照。不能据此断言首次回调、决策采纳或停车因果。',
                   pilot=[], formal=[])
    if category == 'S02':
        prior = json.loads((repo/DOCS/'formal/multi-check-21.json').read_bytes())
        require(prior['plan'] == PLAN and prior['monitor'] == BOOT
                and [v['slot'] for v in prior['pilot']] == [4, 5, 6], '试跑依据')
        for old in prior['pilot']:
            run = read_run(repo/PILOT/'runs', old['token'])
            require(run.manifest['mode'] == 'pilot' and digest_file(run.path/'manifest.json') == old['manifest']
                    and run.manifest['pilot']['condition_sha256'] == old['cid'], '试跑来源')
            result = inspect(run)
            require(result['slot'] == old['slot'] and result['frames'] == old['trace']['frames']
                    and result['objects'].keys() == old['trace']['objects'].keys(), '试跑目标覆盖')
            for k, item in result['objects'].items():
                obj = old['trace']['objects'][k]
                require(item['visible_ms'] == (obj['visible'][0]['first_ms'] if obj['visible'] else None)
                        and item['forwarded'] == (dict(ms=v['ms'], source_ms=v['source_ms'],
                        sequence=v['proof']['sequence']) if (v:=obj['forwarded']) else None), '旧凭证与首次时刻不符')
            summary['pilot'].append(result)
    from formal import approved
    rows = {digest(r) for r in approved(state)[0] if r['category'] == category}
    for token, entry in catalog.entries.items():
        if entry['campaign']['cid'] in rows:
            result = inspect(catalog.recorded_run(token))
            require(result['manifest'] == entry['manifest'] and result['slot'] == entry['slot'], '正式实录身份')
            summary['formal'].append(result)
    require(_stamp(repo) == BOOT and digest_file(state/'batches.sqlite') == ledger, '历史资料或台账发生变化')
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('closed', type=Path)
    parser.add_argument('--category', choices=('S01','S02'), default='S02')
    args = parser.parse_args()
    print(json.dumps(check(args.closed.resolve(strict=True), args.category), ensure_ascii=False, allow_nan=False))
