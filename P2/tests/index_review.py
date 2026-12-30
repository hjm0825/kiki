"""Export or verify the two local CSV indexes of a fully reviewed MVP batch.

This is an index, not an assessment. No S data is generated or changed. Re-run
the original frozen assessment and desktop verification before indexing.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
ROOT_RUNS = ROOT/'S/runs'
EVIDENCE = ROOT/'openspec/changes/implement-p2-mvp/evidence'
RUN_COLUMNS = ('场景 重复 项目 运行号 触发 功能 安全证据 终态 原因 录制帧 逐帧复核 施加核对 已确认停稳 '
               'Jerk峰值_m_s3 主指标超限 主指标缺证 服务分段超限 服务分段缺证 报告定位_ms 播放列表_ms '
               'SDK_SHA256 诊断_SHA256 模块时限核验 原生逐步字段 规划剩余_ns 控制剩余_ns 规划时限_SHA256 '
               '控制时限_SHA256 调度时限_SHA256').split()
PAIR_COLUMNS = ('场景 重复 P1位置 P1原始批次 P1运行号 P2运行号 状态 原因 观测口径 P1起点_ms P2起点_ms '
                '共同窗_ms 共同帧数 指标 单位 P1 P2 P2减P1 P1有效数 P2有效数 P1原始时刻_ms P2原始时刻_ms '
                '容差 判别 原门限 方向 P1窗内达标 P2窗内达标 事件摘要').split()
METRICS = dict(accel='纵向加速度峰值', clearance='最小净距', collision='碰撞上升沿',
               curvature_change='相邻曲率变化峰值', jerk='Jerk 峰值', lat_acc='横向加速度峰值',
               steer_jitter='相邻前轮转角变化峰值', visible_to_stopped_05='感知至低速确认历时')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive(batch, review):
    for k, word in ((batch,'mvp'), (review,'review')):
        require(re.fullmatch('p2-'+word+'-[a-z0-9_]+', k) and
                not (ROOT_RUNS/k).is_symlink(), '需要本机原始批次和回放目录名')
    state, checked = ROOT_RUNS/batch, ROOT_RUNS/review
    report = read(state/'assessment.json')
    proof = read(state/(review+'.json'))
    comparison = read(state/'comparison.json')
    freeze = read(state/'freeze.json')
    digest = hashlib.sha256(json.dumps(freeze, ensure_ascii=False, sort_keys=True,
                            allow_nan=False, separators=(',',':')).encode()).hexdigest()
    require(proof['freeze_digest'] == report['freeze_digest'] == digest and
            proof['report_sha256'] == sha(state/'assessment.json') and
            report['dispatch_sha256'] == sha(state/'dispatch.jsonl') and
            proof['proof'] == review and proof['proof_sha256'] == sha(checked/'playback.jsonl') and
            report['campaign'] == batch and report['official'] is True and
            report['comparison'] == comparison, '批次、冻结清单、报告或回执不匹配')
    for name, metadata in proof['extras'].items():
        require(name in ('decisions','braking','focus','metric-clicks'), '未知桌面回执')
        path = checked/(name+'.jsonl')
        require(metadata['sha256'] == sha(path) and
                metadata['count'] == len(path.read_bytes().splitlines()), '补充回执或计数不符')
    require(len(proof['verified']) == len(report['runs']) == proof['complete'] == proof['planned'] == 36
            and proof['clicks'] == 72, '仅为已完成全部双入口回看的批次建立索引')
    keys = {(r['case_id'], r['repeat']): r['run_id'] for r in report['runs']}
    require(set(keys) == {(f'M{i:02}',j) for i in range(1,13) for j in range(1,4)}
            and len(set(keys.values())) == 36, '运行或场景重复')
    return report, proof, keys


def runs(report, proof):
    yield RUN_COLUMNS
    records = {v['run_id']: v for v in proof['verified']}
    for r in report['runs']:
        token = r['run_id']
        v = records[token]
        a, m, o, s = r['audit'], r['metrics'], r['outcome'], r['safety']
        f, h = r['functional'], r['raw_sha256']
        deadline = r.get('deadline_evidence', {})
        remain = deadline.get('summary',{}).get('minimum_remaining',{})
        require(v['entries'] == ['report','playlist'] and
                all(v[k] == r[k] for k in ('case_id','repeat','at_ms')), '逐次定位错误')
        yield [r['case_id'], r['repeat'],r['label'],token,f['triggered'],f['verdict'],
               '违规' if s['observed'] else '已核实' if s['known'] else '缺证',
               o['status'],o['reason'],r['frames'],a['checked_frames'],a['applied_pairs'],
               o['measured_stop'],m['metrics']['jerk']['value'],
               *('|'.join(m[k]) for k in ('failed_metrics','missing_metrics',
                                           'failed_service_metrics','missing_service_metrics')),
               v['at_ms'],0,h['sdk.blocks'],h['diagnostics.blocks'],deadline.get('verified'),
               deadline.get('native_flags'),
               *(remain.get(k,{}).get('inner_ns') for k in ('planning','control')),
               *(h.get('sessions/'+k+'-deadlines.json') for k in ('planning','control','dispatch'))]


def pairs(comparison, keys):
    yield PAIR_COLUMNS
    seen = set()
    for pair in comparison['pairs']:
        source, target = pair['p1'], pair['p2']
        key = pair['case_id'], pair['repeat']
        require(key not in seen and target['run_id'] == keys[key], '配对重复或使用其他批次')
        seen.add(key)
        fields = [*key,source['slot'],source['source'],source['run_id'],target['run_id'],
                  pair['status'],pair['reason']]
        if pair['status'] != '同窗观测':
            require(not pair.get('metrics'), '不可比较位置不应发布差值')
            yield fields + [None]*(len(PAIR_COLUMNS)-len(fields))
            continue
        h = pair['window']
        for k, entry in pair['metrics'].items():
            a, b = entry['p1'], entry['p2']
            timed = k == 'visible_to_stopped_05'
            require(abs(entry['delta']-(b['value']-a['value'])) < 1e-12, '差值不符')
            yield fields + ['同一事件至连续低速确认' if timed else '共同窗原始帧',
                            h['p1_start_ms'],h['p2_start_ms'],None if timed else h['duration_ms'],
                            None if timed else h['samples'],METRICS[k],entry['unit'],a['value'],
                            b['value'],entry['delta'],a['samples'],b['samples'],a['ms'],b['ms'],
                            entry['tolerance'],entry['comparison'],entry['limit'],entry['direction'],
                            a['within_window_limit'],b['within_window_limit'],
                            (pair.get('event_evidence') or {}).get('events_sha256')]
    require(seen == {(k,i) for k in ('M04','M05') for i in (1,2,3)}, '需要完整的六个预选位置')


def encode(rows):
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n')
    columns = next(rows)
    writer.writerow(columns)
    for data in rows:
        require(len(data) == len(columns), '索引列数不符')
        writer.writerow(data)
    return out.getvalue().encode('utf-8')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('batch')
    p.add_argument('review')
    p.add_argument('edition', choices=('g2','g3'))
    p.add_argument('--check', action='store_true', help='只检查已有清单')
    args = p.parse_args()
    report, proof, keys = archive(args.batch, args.review)
    files = {EVIDENCE/('runs-'+args.edition+'.csv'):encode(runs(report,proof)),
             EVIDENCE/('pairs-'+args.edition+'.csv'):encode(pairs(report['comparison'],keys))}
    for path, content in files.items():
        if args.check or path.exists():
            require(not path.is_symlink() and path.read_bytes() == content, '索引字节不一致 '+str(path))
    for path, content in files.items():
        if not args.check and not path.exists():
            with path.open('xb') as f:
                f.write(content)
        print(path.name, len(content.splitlines())-1, sha(path))


if __name__ == '__main__':
    main()
