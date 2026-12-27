"""只对不可变的 652 关闭记录、选样和内存中的反例进行验证。"""
from copy import deepcopy
import json
from pathlib import Path

import pytest

import audit_native
import review_index as index


SOURCE='s-q11-odu3az9p'


def test_frozen_native_receipts():
    result=audit_native.inspect(SOURCE)
    assert (result['old'],result['reopened'],result['originals'],result['pending_integration'])==(47,35,105,72)
    assert not any(r['existing'] for r in result['records'])
    records=[{k:v for k,v in r.items() if k!='existing'} for r in result['records']]
    assert records==index.read(index.HERE/'segment-2-native.json')['records']


@pytest.mark.parametrize('fault',['stamp','date','extra','missing','seed','map','revision','order'])
def test_native_requires_all_reopens_and_unchanged_history(fault,monkeypatch):
    path=index.source_directory(SOURCE)/'progress.jsonl'
    rows=[json.loads(s) for s in path.read_bytes().splitlines()]
    active=next(v for v in rows if v['event']=='专项重开')
    if fault=='stamp':
        active['entry']['scope']='unapproved'
    elif fault=='date':
        active['ns']=0
    elif fault=='extra':
        rows.append(active)
    elif fault=='missing':
        rows.remove(active)
    elif fault=='seed':
        active['entry']['seed']=54
    elif fault=='map':
        active['entry']['bundle']='other'
    elif fault=='revision':
        next(v for v in rows if v['event']=='原场景重开')['entry']['revision']+=1
    else:
        next(v for v in rows if v['event']=='开始')['ns']=active['ns']
    original=Path.read_bytes
    monkeypatch.setattr(Path,'read_bytes',lambda p:(''.join(json.dumps(v)+'\n' for v in rows).encode()
                                               if p==path else original(p)))
    with pytest.raises(ValueError):
        audit_native.inspect(SOURCE)


def test_waiting_entries_still_need_real_proof():
    _,selected,_,_,waiting=index.registries()
    intake=index.unique(index.read(index.HERE/'intake.json')['records'],'first')
    assert len(waiting)==81 and len({j['first'] for j in waiting.values()})==27
    for change in [dict(rep=2),dict(bundle='x'),dict(first=2266),dict(params={}),dict(sensor_seed=55),
                   dict(initial_receipt='x'),dict(status='不支持'),dict(checks=[]),
                   dict(checks=[dict(waiting[2251]['checks'][0],reference='../../../../S/release.json')])]:
        item=deepcopy(waiting[2251])
        item.update(change)
        with pytest.raises(ValueError):
            index.verify_waiting({2251:item},selected,intake)


def test_waiting_anchors_follow_only_the_reviewed_runtime_revision():
    from waiting_audit import CURRENT, RUNTIME, verify_change
    previous=index.read(index.HERE/'waiting-audit.json')
    revised=index.read(CURRENT)
    verify_change(previous,revised)
    for key in ('status','condition','line','digest','text'):
        item=deepcopy(revised)
        source=item['source_checks'][RUNTIME]
        if key=='status':
            item['status']='不支持'
        elif key=='condition':
            item['records'][0]['checks']=[]
        elif key=='line':
            source['lines'][0]['line']-=1
        elif key=='digest':
            source['sha256']=previous['source_checks'][RUNTIME]['sha256']
        else:
            source['lines'][-1]['text']=''
        with pytest.raises(ValueError):
            verify_change(previous,item)
    with pytest.raises(ValueError):
        verify_change(revised,previous)
