"""隔离预算链，不写采集库。"""
from collections import Counter
import json
from types import SimpleNamespace

import pytest

from formal import GIB, digest
from probes import representative_run as cli
import representative_budget as b
from representative import CHANGE, CHECKPOINT, SOURCE, read
from representative_guard import BUDGET


@pytest.mark.parametrize('seconds,used,free,peak,first,expected', [
    (0, 0, 80*GIB, GIB, True, None),
    (0, 0, 80*GIB-1, GIB, True, '首次'),
    (0, 0, 51*GIB, GIB, False, None),
    (0, 199*GIB, 100*GIB, GIB+1, False, '200 GiB'),
    (0, 199*GIB, 100*GIB, GIB, False, None),
    (0, 0, 51*GIB, GIB+1, False, '临时空间'),
    (0, 0, 51*GIB-1, GIB, False, '临时空间'),
    (BUDGET, 0, 300*GIB, GIB, False, '24 小时'),
])
def test_limits(seconds, used, free, peak, first, expected):
    reason = b.decision(seconds,used,free,peak,first=first)
    assert (expected in reason) if expected else reason is None


def test_unique_files_and_no_follow(tmp_path):
    a = tmp_path/'real'
    a.mkdir()
    f = a/'locked'
    f.write_bytes(b'x'*16384)
    linked = tmp_path/'new'
    linked.mkdir()
    (linked/'same').hardlink_to(f)
    (linked/'prior').symlink_to(a)
    seen = set()
    assert b.measure(f,seen) == f.stat().st_blocks*512
    assert b.measure(linked/'same',seen) == 0
    assert b.measure(linked/'prior',seen) == (linked/'prior').lstat().st_blocks*512
    assert f.read_bytes() == b'x'*16384 and f.stat().st_nlink==2


def test_ledger_rejects_missing_rollback_or_partial(tmp_path):
    path = tmp_path/'journal'
    assert b.history(path,False)==[]
    with pytest.raises(ValueError,match='缺少'):
        b.history(path,True)
    data = dict(point='副本前', completed=9, used_ns=28, allocated=dict.fromkeys(b.CLASSES,7), bytes=42)
    head = b.append(path,data,CHECKPOINT)
    second = b.append(path,dict(data,point='收尾',completed=10,used_ns=30),head)
    assert b.history(path,True)[-1]['hash']==second
    with pytest.raises(ValueError):
        b.append(path,data,head)
    original = path.read_bytes()
    for raw in (b'',original[:-1],original.splitlines(keepends=True)[-1],original.replace(b'"bytes":42',b'"bytes":41')):
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            b.history(path,True)


def test_forecast_diagnostic_retest_and_shortfall():
    pilot = read(CHANGE/'evidence/pilot/storage.json')['runs']
    recent = [350*b.MIB]*36
    selected = {n:g['condition']['category'] for g in read(CHANGE/'representative/selection.json')['groups']
                for n in g['slots']}
    def forecast(samples,used=0,todo=None,creating=False):
        return b.predict(pilot,recent,samples,selected,Counter(todo),dict(monitoring=0,copies=used),
                         800*b.MIB,creating)
    initial = forecast([],creating=True)
    assert initial['remaining']==311 and initial['copies']==3 and initial['peak_increment']>=GIB
    assert initial['added_runs']==dict(diagnostic=175,retest=78)
    assert 52*GIB < initial['original_bytes'] < 53*GIB
    samples = [dict(slot=n,kind='original',category=selected[n],size=350*b.MIB,source=450*b.MIB)
               for n in list(selected)[:8]]
    samples += [dict(slot=4108+i,kind=k,category='S01',size=500*b.MIB,source=620*b.MIB)
                for i,k in enumerate(('diagnostic','retest'))]
    actual = forecast(samples, 180*GIB, {'diagnostic':201})
    assert actual['remaining']==303 and actual['by_category']['S01']['archived']==10
    assert actual['added_runs']['diagnostic']==201 and actual['reference']['retest']==26
    assert actual['reference']['original']==108 and actual['copies']==2
    assert actual['warning'] and actual['shortfall']>0 and actual['temporary_peak']==620*b.MIB
    assert actual['peak_increment'] > (620*2+500)*b.MIB
    with pytest.raises(ValueError,match='参考样本'):
        b.predict(pilot[:-1],recent,[],selected,{},dict(monitoring=0),GIB,False)


def test_open_seal_restart_and_count_across_stages(tmp_path, monkeypatch):
    root = tmp_path/'S'
    (root/'runs').mkdir(parents=True)
    source = root/'runs'/SOURCE.name
    source.mkdir()
    (source/'after.json').write_text('{}')
    state = source/b.STATE
    state.mkdir(parents=True)
    folder = tmp_path/'openspec/changes/adapt-s-for-p1-baseline'
    for p in ('representative/selection.json','evidence/pilot/storage.json','evidence/formal/checkpoint-103.json'):
        target = folder/p
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes((CHANGE/p).read_bytes())
    real_measure = b.measure
    def measure(p,seen,**kw):
        if not p.exists() and not kw.get('volatile'):
            return 25*b.MIB
        return real_measure(p,seen,**kw)
    monkeypatch.setattr(b,'measure',measure)
    monkeypatch.setattr(b.shutil,'disk_usage',lambda p:SimpleNamespace(free=200*GIB))
    samples = []
    monkeypatch.setattr(b,'count_records',lambda *args:([],Counter()))
    fake = dict.fromkeys(b.CLASSES,0)
    monkeypatch.setattr(b,'inventory',lambda *_:(fake.copy(), samples))
    t = dict(source=SOURCE.name, used_ns=0, selection=cli.SELECTION)
    first = b.Capacity(root,t)
    assert first.check('预览',0,104,save=False)['completed']==0 and not first.path.exists()
    first.check('副本前',0,104)
    out = root/'runs/s-q11-12345678'
    out.mkdir()
    t.update(budget=first.last,out=out.name)
    cli.write(out/'before.json',{})
    cli.write(out/'prepare',t)
    (source/'after.json').touch()
    assert b.new_copies(root)==[out]
    current = b.Capacity(root,t,out)
    current.check('派发前',0,104)
    fake['copies'] = 600*b.MIB
    samples.extend(dict(slot=n,kind='original',category=current.selected[n],size=1536,source=2000)
                   for n in list(current.selected)[:9])
    summary = current.check('收尾',3000,259)
    assert summary['completed']==9 and summary['forecast']['remaining']==302
    assert summary['forecast']['copies']==3
    assert summary['forecast']['admission_temporary_bytes']==125*b.MIB
    more = dict(source=out.name,used_ns=3000,selection=cli.SELECTION)
    second = b.Capacity(root,more)
    fake['copies']=0
    resumed = second.check('副本前',3000,259)
    assert resumed['bytes']==summary['bytes'] and resumed['completed']==9
    samples.append(dict(slot=4108,kind='diagnostic',category='S01',size=2200,source=2700))
    assert second.check('每十次',4000,4108)['completed']==10
    second.path.rename(tmp_path/'elsewhere')
    with pytest.raises(ValueError,match='缺少'):
        b.Capacity(root,more)
    with pytest.raises(ValueError,match='缺少'):
        second.verify()


def test_real_source_preview_is_read_only(monkeypatch):
    monkeypatch.setattr(cli,'latest',lambda:(SOURCE,'103',0))
    ticket=cli.prepare()
    if b.new_copies(cli.ROOT):
        monkeypatch.setattr(b,'new_copies',lambda root:[])
        monkeypatch.setattr(b,'history',lambda path,required:[])
    start=(SOURCE/'after.json').read_bytes()
    cap=b.Capacity(cli.ROOT,ticket)
    preview=cap.check('预览',0,104,save=False)
    assert not preview['stop'] and preview['completed']==0 and preview['forecast']['remaining']==311
    assert preview['required_bytes']>GIB and preview['forecast']['by_category']['S04']['remaining']==123
    assert (SOURCE/'after.json').read_bytes()==start and digest(read(CHANGE/'representative/selection.json'))==cli.SELECTION
