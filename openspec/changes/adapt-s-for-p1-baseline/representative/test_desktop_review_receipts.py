"""隔离副本及逐条回执的离线回归。台账、部署文件、PNG 和进程均为测试替身。"""
import json
import shutil
import struct
from types import SimpleNamespace
from unittest.mock import Mock
import zlib

import pytest

import desktop_review as desktop
import review_index


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode())


def png(gray, filter_byte=0):
    """2 × 3 RGB。可构造各块 CRC 正确、像素过滤器非法的反例。"""
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    pixels = (bytes([filter_byte]) + bytes([gray] * 6)) * 3
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 3, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))


def store(view, proof, receipt, *images):
    proof['screenshots'] = {}
    for i, name in enumerate(images):
        data = png(i)
        write(view / desktop.TARGET / name, data)
        proof['screenshots'][name] = dict(width=2, height=3, sha256=desktop.sha(data))
    path = view / desktop.TARGET / receipt
    write(path, proof)
    return path


@pytest.fixture
def sample(tmp_path, monkeypatch):
    here = tmp_path / 'openspec/changes/test/representative'
    monkeypatch.setattr(review_index, 'HERE', here)
    monkeypatch.setattr(desktop, 'RUNS', tmp_path / 'S/runs')
    monkeypatch.setattr(desktop, 'EVIDENCE', here.parent / 'evidence/formal')
    run = Mock(side_effect=AssertionError('不得启动桌面'))
    monkeypatch.setattr(desktop, 'subprocess', SimpleNamespace(run=run))
    monkeypatch.setattr(desktop, 'NODE', tmp_path / 'unused-node')
    view = desktop.RUNS / 's-replay-00000002'
    ledger = b'in-memory test ledger'
    write(view / 'S/runs/tad-sim/batches.sqlite', ledger)
    v = dict(source='s-q11-00000001', batch='test', ledger=desktop.sha(ledger), signed_off=False,
             files={n + '.json': desktop.sha(n.encode()) for n in desktop.REPORTS})
    snap = desktop.EVIDENCE / 'snapshot-R1-test'
    write(snap / 'verification.json', v)
    binding = dict(snapshot=snap.name, files=v['files'], sha256=desktop.sha((snap / 'verification.json').read_bytes()))
    viewer = dict(folder=v['source'], ledger=v['ledger'], review=binding)
    write(view / 'viewer.json', viewer)
    token = 'a' * 32
    task = dict(action='formal-report', arg=token, slot=23, ms=250, category='S02')
    proof = dict(slot=23, batch=v['batch'], types=desktop.REPORTS, review=desktop.review_id(view), reused=True,
                 description='S02 · 位置 23 · 原始', run=token, ms=250, egoCount=1,
                 observed=dict(identity=token, layers=token, status='ok', readonly=True),
                 measured=dict(sample=250, error_m=.01, position=[.01, 0], expected=[0, 0]))
    report = store(view, proof, 'formal-report-aaaaaaaa-250-23.json', '正式报告-23.png', '正式回放-23.png')
    return SimpleNamespace(view=view, v=v, snap=snap, viewer=viewer, task=task, proof=proof, report=report, run=run)


@pytest.fixture
def deployed(sample, tmp_path):
    view = sample.view
    for file in (desktop.DRIVER, desktop.DRIVER.parents[1] / 'probes/formal_replay.py'):
        for root in (tmp_path, view):
            write(root / file, b'local fixture')
    for name in ('batches', 'native-replay', 'entry', 'layers', 'workspace'):
        file = desktop.DRIVER.with_name(name + '.js')
        source = b"const api='@@API@@'" if name == 'entry' else name.encode()
        for root in (tmp_path, view):
            write(root / file, source)
        write(view / desktop.RENDERER / ('t100-' + file.name),
              source.replace(b"'@@API@@'", b'"http://127.0.0.1:8786"'))
    return sample


def test_exact_snapshot_required_for_new_review(deployed):
    r = deployed
    assert desktop.folder(r.view.name, r.v, r.snap.name, require_review=True) == r.view
    alias = r.snap.with_name('snapshot-R1-same-bytes')
    shutil.copytree(r.snap, alias)
    with pytest.raises(ValueError, match='快照名'):
        desktop.folder(r.view.name, r.v, alias.name, require_review=True)
    write(r.view / 'viewer.json', dict(r.viewer, folder='s-q11-00000003'))
    with pytest.raises(ValueError, match='来源'):
        desktop.folder(r.view.name, r.v, r.snap.name, require_review=True)
    del r.viewer['review']
    write(r.view / 'viewer.json', r.viewer)
    assert desktop.folder(r.view.name, r.v) == r.view
    with pytest.raises(ValueError, match='绑定快照'):
        desktop.folder(r.view.name, r.v, r.snap.name, require_review=True)
    with pytest.raises(ValueError, match='绑定快照'):
        desktop.operate(r.view, [], r.v, 0)


@pytest.mark.parametrize('name', ['batches', 'native-replay', 'entry', 'layers', 'workspace'])
def test_reject_changed_deployed_script(deployed, name):
    r = deployed
    write(r.view / desktop.RENDERER / f't100-{name}.js', b'changed')
    with pytest.raises(ValueError, match='实际部署'):
        desktop.folder(r.view.name, r.v, r.snap.name, require_review=True)


def test_gap_has_one_image_and_sample_has_both_views(sample):
    r = sample
    task = dict(r.task, action='formal-gap', arg='S02', slot=31, ms=0)
    gap = dict(batch=r.v['batch'], types=desktop.REPORTS, review=r.proof['review'], reused=True,
               slot=31, category='S02', description='S02 · 位置 31 · 不支持，未执行')
    store(r.view, gap, 'formal-gap-S02-0-31.json', '正式缺口-31.png')
    assert len(desktop.receipt(r.view, task, r.v)['files']) == 2
    task = dict(r.task, action='formal-sample')
    proof = dict(r.proof, section='S02')
    path = store(r.view, proof, 'formal-sample-aaaaaaaa-250-23.json',
                 '专项报告-S02-23-250.png', '专项回放-S02-23-250.png')
    assert len(desktop.receipt(r.view, task, r.v)['files']) == 3
    write(path, dict(proof, section='S01'))
    with pytest.raises(ValueError, match='专项'):
        desktop.receipt(r.view, task, r.v)


@pytest.mark.parametrize('fault', ['replace', 'truncated', 'crc', 'pixels', 'dimension', 'missing', 'symlink', 'hardlink'])
def test_reject_bad_png_before_skipping_completed_task(sample, tmp_path, fault):
    r = sample
    image = r.report.parent / '正式报告-23.png'
    meta = r.proof['screenshots'][image.name]
    if fault == 'replace':
        image.write_bytes(png(127))
    elif fault in ('symlink', 'hardlink'):
        other = image.rename(tmp_path / 'foreign.png')
        (image.symlink_to if fault == 'symlink' else image.hardlink_to)(other)
    elif fault == 'dimension':
        meta['width'] += 1
    elif fault == 'missing':
        del r.proof['screenshots'][image.name]
    else:
        damaged = bytearray(image.read_bytes())
        damaged[44] ^= 1
        raw = {'crc': bytes(damaged), 'truncated': png(0)[:-3], 'pixels': png(0, filter_byte=9)}[fault]
        image.write_bytes(raw)
        meta['sha256'] = desktop.sha(raw)
    write(r.report, r.proof)
    with pytest.raises(ValueError, match='截图|普通文件'):
        desktop.operate(r.view, [r.task], r.v, 0)
    r.run.assert_not_called()


@pytest.mark.parametrize('field,value', [('review', 'other'), ('description', '位置 230 · 原始'),
                                         ('run', 'b' * 32), ('ms', 251), ('egoCount', 2),
                                         ('identity', 'b' * 32), ('layers', 'b' * 32),
                                         ('status', 'missing'), ('readonly', False)])
def test_reject_mismatched_receipt(sample, field, value):
    r = sample
    target = r.proof['observed'] if field in r.proof['observed'] else r.proof
    target[field] = value
    write(r.report, r.proof)
    with pytest.raises(ValueError):
        desktop.receipt(r.view, r.task, r.v)


def test_only_complete_verified_receipt_may_skip_driver(sample):
    r = sample
    desktop.operate(r.view, [r.task], r.v, 0)
    r.run.assert_not_called()
    r.report.rename(r.report.with_suffix('.json.part'))
    r.run.side_effect = None
    r.run.return_value = SimpleNamespace(returncode=1, stdout='', stderr='offline-stop')
    with pytest.raises(RuntimeError, match='offline-stop'):
        desktop.operate(r.view, [r.task], r.v, 0)
    assert r.run.call_count == 1 and r.run.call_args.kwargs['cwd'] == r.view
    assert r.run.call_args.args[0][-1] == r.proof['review']
    write(r.view / 'after.json', {})
    with pytest.raises(ValueError, match='已经关闭'):
        desktop.operate(r.view, [r.task], r.v, 0)


@pytest.fixture
def shortage(sample, monkeypatch):
    r = sample
    token = r.task['arg']
    condition = dict(category='S08', cases=['synthetic'])
    result = dict(algorithm='证据不足', platform='证据不足', executed=True, audit='verified',
                  locked=True, run_id=token, ms=None, last_ms=182300, triggered=None,
                  reason='复核中断\nValueError: 两份原始控制、错误与等待日志不符')
    gap = dict(slot=4249, data=condition, kind='diagnostic', rep=2, result=result,
               verification=dict(target='证据复查', requirement='核对锁定时刻及实收回调。'))
    rows = [dict(gap)]
    for n in (1, 2):
        rows.append(dict(slot=n, data=condition, kind='original', rep=n,
                         result=dict(algorithm='不支持', executed=False, basis='x')))
    reports = {'失败用例': [], '能力缺口': [gap, *rows[1:]],
               '九类专项': {'S08': dict(groups=[dict(condition=condition, slots=rows)])}}
    monkeypatch.setattr(desktop, 'load_reports', lambda path: (r.v, {}, reports, {}))
    monkeypatch.setattr(desktop, 'source_directory', lambda source: desktop.RUNS / source)
    def replay(**extra):
        data = dict(algorithm='证据不足', token=token, mapping=dict(start=0, last=182300, **extra),
                    samples={'0': {}, '150': {}, '182300': {}})
        write(desktop.RUNS / r.v['source'] / 'verified/replay-4249.json', data)
        r.v['records'] = {token: dict(position=4249, replay=desktop.digest(data),
                                       source='local-fixture', recording='sample')}
    replay()
    return SimpleNamespace(r=r, gap=gap, rows=rows, reports=reports, replay=replay)


@pytest.mark.parametrize('ms', [None, 0, 150])
def test_missing_evidence_keeps_original_decision_and_clicks_entry(shortage, ms):
    x, r = shortage, shortage.r
    x.gap['result']['ms'] = ms
    if ms is not None:
        x.replay(result=ms)
    _, (task, other) = desktop.tasks(r.snap, None)
    assert other['action'] == 'formal-gap' and task['action'] == 'formal-evidence'
    assert task['ms'] == (ms or 0) and task['slot'] == 4249 and task['arg'] == r.task['arg']
    assert x.gap['result']['ms'] is ms and x.gap['result']['triggered'] is None
    title = 'S08 · 位置 4249 · 诊断 #2 · 证据不足' + ('' if ms is None else f' · {ms} ms')
    detail = dict(report='能力缺口', heading=title, reason='两份原始控制、错误与等待日志不符',
                  follow='证据复查 · 核对锁定时刻及实收回调。', entry='查看原始录制' if ms is None else '回放判定帧')
    assert detail == task['evidence'] and task['label'] == detail['entry']
    proof = dict(r.proof, slot=4249, ms=task['ms'], evidence=detail,
                 description='\n'.join(list(detail.values())[1:]), measured=dict(r.proof['measured'], sample=task['ms']))
    path = store(r.view, proof, f"formal-evidence-aaaaaaaa-{task['ms']}-4249.json",
                 '缺证报告-4249.png', '缺证回放-4249.png')
    desktop.operate(r.view, [task], r.v, 0)
    r.run.assert_not_called()
    for key in detail:
        write(path, dict(proof, evidence=dict(detail, **{key: '已替换'})))
        with pytest.raises(ValueError, match='缺证'):
            desktop.receipt(r.view, task, r.v)
    write(path, dict(proof, description=title))
    with pytest.raises(ValueError, match='缺证'):
        desktop.receipt(r.view, task, r.v)


@pytest.mark.parametrize('fault', ['omitted', 'duplicate', 'forged_frame', 'mistyped', 'wrong_report', 'gap_as_recording'])
def test_missing_evidence_cannot_be_skipped_or_relabelled(shortage, fault):
    x = shortage
    if fault == 'omitted':
        del x.reports['能力缺口'][0]
    if fault == 'duplicate':
        x.reports['能力缺口'].append(x.gap)
    if fault == 'forged_frame':
        x.replay(result=0)
    if fault == 'mistyped':
        x.gap['kind'] = 'original'
    if fault == 'wrong_report':
        x.gap['verification']['target'] = 'P2 对照'
    if fault == 'gap_as_recording':
        x.rows[-1]['result']['run_id'] = 'f' * 32
    with pytest.raises(ValueError):
        desktop.tasks(x.r.snap, None)


def test_no_repeat_credit_for_one_receipt(sample):
    r = sample
    # 两份原生报告可分别点开同一帧，须为两次点击、两套文件。
    desktop.distinct_actions([r.task, dict(r.task, action='formal-sample')])
    for action in (desktop.operate, desktop.finalize):
        with pytest.raises(ValueError, match='重复点验'):
            action(r.view, [r.task, dict(r.task)], r.v, *([0] if action is desktop.operate else []))
    r.run.assert_not_called()


@pytest.mark.parametrize('change', [
    dict(position=[], expected=[], error_m=0), dict(position=[0], expected=[0], error_m=0),
    dict(position=[0, 0], expected=[0, 0], error_m=.01), dict(error_m=0), dict(position=[.01, False])])
def test_geometric_receipt_needs_two_consistent_measured_coordinates(sample, change):
    r = sample
    write(r.report, dict(r.proof, measured=dict(r.proof['measured'], **change)))
    with pytest.raises(ValueError, match='定位|偏差'):
        desktop.operate(r.view, [r.task], r.v, 0)
    r.run.assert_not_called()


def test_incident_diagnostic_retry_and_sample_keep_their_own_entries(sample, monkeypatch):
    """合成不同后继判定，不能据此推定未采诊断或补测的结果。"""
    r = sample
    rows = []
    cond = dict(category='S08', cases=['synthetic'])
    reports = {'失败用例': [], '能力缺口': [],
               '九类专项': {'S08': dict(groups=[dict(condition=cond, slots=rows)])}}
    monkeypatch.setattr(desktop, 'load_reports', lambda path: (r.v, {}, reports, {}))
    monkeypatch.setattr(desktop, 'source_directory', lambda source: desktop.RUNS / source)
    r.v['records'] = {}
    for slot, kind, state, ms in [(3799, 'original', '失败', 150), (3801, 'original', '证据不足', None),
                                  (4258, 'diagnostic', '失败', 150), (4259, 'diagnostic', '未触发', None),
                                  (4265, 'retest', '证据不足', 0)]:
        token = f'{slot:032x}'
        mapping = dict(start=0, last=300)
        if ms is not None:
            mapping['result'] = ms
        obj = dict(token=token, mapping=mapping, samples={'0': {}, '150': {}, '300': {}}, algorithm=state)
        write(desktop.RUNS / r.v['source'] / f'verified/replay-{slot}.json', obj)
        r.v['records'][token] = dict(position=slot, replay=desktop.digest(obj),
                                     source='synthetic', recording='recording')
        result = dict(run_id=token, algorithm=state, triggered=state=='失败', review=dict(frames=dict(stopped=150)),
                      ms=ms, last_ms=300, reason='合成', locked=True, executed=True, audit='verified',
                      platform='证据不足' if state=='证据不足' else '通过')
        row = dict(slot=slot, data=cond, kind=kind, rep=3 if slot==3801 else 1, result=result)
        rows.append(row)
        if state=='失败':
            reports['失败用例'].append(row)
        if state=='证据不足':
            row['verification'] = dict(target='证据复查', requirement='回读')
            if kind=='retest':
                row['retest_of'] = 3801
            reports['能力缺口'].append(row)
    point = dict(slot=3799, ms=150, category='S08', event='stopped', label='确认停稳')
    demo = dict(source=r.v['source'], snapshot=r.snap.name, points=[point])
    _, work = desktop.tasks(r.snap, demo)
    assert [(t['action'], t['slot'], t['ms']) for t in work] == [
        ('formal-sample', 3799, 150), ('formal-evidence', 3801, 0), ('formal-evidence', 4265, 0),
        ('formal-report', 3799, 150), ('formal-report', 4258, 150)]
    assert work[1]['label']=='查看原始录制' and work[2]['label']=='回放判定帧'
    assert '来源位置 3801' in work[2]['evidence']['heading']
    for update in (dict(event='unexpected'), dict(ms=False), dict(slot=4258)):
        with pytest.raises(ValueError):
            desktop.tasks(r.snap, dict(demo, points=[dict(point, **update)]))
    with pytest.raises(ValueError, match='重复点验'):
        desktop.tasks(r.snap, dict(demo, points=[point, point]))
    reports['失败用例'].pop()
    with pytest.raises(ValueError, match='遗漏'):
        desktop.tasks(r.snap, demo)


def test_desktop_page_recomputes_representative_choices(tmp_path, monkeypatch):
    import desktop_index as index
    snap = tmp_path / 'snapshot-R1-test'
    monkeypatch.setattr(index, 'HERE', tmp_path)
    (tmp_path / 'review.html').write_text('offline')
    monkeypatch.setattr(index, 'build', lambda path: dict(source='closed', snapshot=snap.name, rows=[]))
    monkeypatch.setattr(index, 'main_page', lambda data:'offline')
    monkeypatch.setattr(index, 'tasks', lambda path,demo: ({'ledger':'ledger'}, []))
    monkeypatch.setattr(index, 'folder', lambda *a,**k: tmp_path)
    monkeypatch.setattr(index, 'finalize', Mock(side_effect=AssertionError('不应继续接受错误清单')))
    write(tmp_path / 'demo-closed.json', dict(source='closed',snapshot=snap.name,missing=[],
                                            actions='digest',ledger='ledger',points=[dict(slot=3801)]))
    write(tmp_path / 'lease-closed.json', dict(source='closed',runs=[]))
    write(tmp_path / 'desktop-review.json', dict(viewer='viewer'))
    with pytest.raises(ValueError, match='原始样本'):
        index.validated(snap)


@pytest.mark.parametrize('slot', [3943, 3945, 4276])
def test_interruption_cli_preserves_exact_plan_and_uses_the_real_receipt_name(sample, slot):
    from representative_interruption import SLOTS
    r, inc = sample, SLOTS[slot]
    task = dict(action='formal-interruption', category='S09', kind=inc.KIND, slot=slot,
                arg=inc.TOKEN, ms=float(inc.LAST))
    pin = desktop.digest([task])
    assert str(task['ms']).endswith('.0')
    r.run.side_effect = None
    r.run.return_value = SimpleNamespace(returncode=1, stdout='', stderr='offline-stop')
    with pytest.raises(RuntimeError, match='offline-stop'):
        desktop.operate(r.view, [task], r.v, 0)
    args = r.run.call_args.args[0]
    assert args[2:6] == [task['action'], inc.TOKEN, str(inc.LAST), str(slot)]
    assert args[4].isascii() and args[4].isdecimal()
    receipt = '-'.join((args[2], args[3][:8], args[4], args[5])) + '.json'
    assert desktop.names(task) == [receipt, f'正式中断-{slot}.png']
    assert desktop.names(dict(task, ms=inc.LAST)) == desktop.names(task)
    assert desktop.digest([task]) == pin
    label = f'{desktop.KINDS[inc.KIND]} #{inc.repetition}'
    if inc.PARENT:
        label += f' · 来源位置 {inc.PARENT}'
    v = dict(r.v, interruptions=[inc.marker()])
    proof = dict(slot=slot, batch=v['batch'], types=desktop.REPORTS, review=desktop.review_id(r.view),
                 reused=True, interruption=inc.TOKEN, lastMs=inc.LAST,
                 description=f'S09 · 位置 {slot} · {label} · 执行中断\n'
                             f'锁定中断前缀 · {inc.FRAMES} 帧 · 0–{inc.LAST} ms · 缺失 {inc.LAST+50} ms 末帧 · 无完整回放')
    path = store(r.view, proof, receipt, f'正式中断-{slot}.png')
    desktop.operate(r.view, [task], v, 0)
    assert r.run.call_count == 1
    write(path, dict(proof, measured={}))
    with pytest.raises(ValueError):
        desktop.operate(r.view, [task], v, 0)
    assert r.run.call_count == 1 and desktop.digest([task]) == pin


@pytest.mark.parametrize('bad', [
    dict(ms=51550.1), dict(ms=51600), dict(ms=51500), dict(ms='51550'), dict(ms=True),
    dict(ms=float('nan')), dict(ms=float('inf')), dict(ms=-1), dict(slot=3943.0),
    dict(slot=3945), dict(kind='retest'), dict(category='S08'), dict(arg='0'*32)])
def test_invalid_interruption_never_reaches_driver(sample, bad):
    from representative_interruption import SLOTS
    task = dict(action='formal-interruption', category='S09', kind='original', slot=3943,
                arg=SLOTS[3943].TOKEN, ms=51550.0)
    task.update(bad)
    with pytest.raises(ValueError, match='中断身份'):
        desktop.operate(sample.view, [task], sample.v, 0)
    sample.run.assert_not_called()
