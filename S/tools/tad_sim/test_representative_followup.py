"""兼容旧断点，补测登记、未触发与逐目标报文分别查验。"""
from copy import deepcopy
import json
import os

import pytest

import formal
from formal import digest
import formal_scene
from probes.formal_representative_check import verify_followup
import representative_coverage as coverage
import representative_guard
import representative_stages as stages
from representative import CHANGE,read


def first(n):
    return next(g for g in read(CHANGE/'representative/selection.json')['groups'] if g['first']==n)


def test_recheck_missing_and_objects():
    g=first(256)
    data=g['condition']
    fixed=dict(groups=[g],positions={'首段待准入':[256,257,258]})
    def row(n):
        return dict(slot=n,cid=g['cid'],kind='original',data=data,result=dict(executed=True,run_id=str(n),
            algorithm='未触发',platform='通过',triggered=False,
            review=dict(frames=dict(stopped=15700),final_low_since=169850,
                        objects={'7':dict(visible=0,forwarded=50),'8':dict(collision=False)})))
    rows=[row(n) for n in g['slots']]
    def make():
        v=coverage.investigate(rows,[g])
        summary=dict(investigations=v,static_receipts=coverage.static_receipts(rows[:3]))
        return {'基线总览':{'representative':dict(investigations=deepcopy(v))},
                '九类专项':{'S01':{'representative':summary}}}
    reports=make()
    result=verify_followup(fixed,rows,reports)
    assert result['awaiting_recheck']==[256] and result['static']==dict(targets=6,without_forwarding=3)
    changed=deepcopy(reports)
    receipt=changed['九类专项']['S01']['representative']['static_receipts'][0]
    assert receipt['first_stop_ms']==15700 and receipt['final_low_since_ms']==169850
    receipt['final_low_since_ms']=14700
    with pytest.raises(ValueError):
        verify_followup(fixed,rows,changed)
    reports['九类专项']['S01']['representative']['static_receipts'][1]['forwarded_ms']=0
    with pytest.raises(ValueError):
        verify_followup(fixed,rows,reports)
    reports=make()
    reports['基线总览']['representative']['investigations'].clear()
    with pytest.raises(ValueError):
        verify_followup(fixed,rows,reports)
    retry=dict(row(4108),kind='retest',result=None)
    rows.append(retry)
    assert not verify_followup(fixed,rows,make())['awaiting_recheck']
    retry['result']=row(4108)['result']
    assert make()['基线总览']['representative']['investigations'][0]['state']=='追加后仍未核清'
    retry['result'].update(triggered=True,algorithm='失败')
    assert make()['基线总览']['representative']['investigations'][0]['state']=='追加实录已有触发，保留原判'


def test_selection_and_legacy_without_file_times(tmp_path):
    root=tmp_path/'S/runs'
    source=root/'s-q11-dwv8dk5j'
    source.mkdir(parents=True)
    out=root/'s-q11-12345678'
    state=out/'S/runs/tad-sim'
    state.mkdir(parents=True)
    (out/'before.json').write_text('{}')
    (source/'after.json').write_text('{}')
    os.utime(out/'before.json',(1,1))
    assert coverage.source(state) is None
    (state/'prior-archives.json').write_text(json.dumps([str(source/'S/runs/tad-sim')]))
    with pytest.raises(ValueError):
        coverage.source(state)
    (out/'prepare').write_text(json.dumps(dict(out=out.name,selection=coverage.SELECTION)))
    assert coverage.source(state)==tmp_path/'openspec/changes/adapt-s-for-p1-baseline/representative'
    (out/'prepare').write_text(json.dumps(dict(out=out.name,selection='wrong')))
    with pytest.raises(ValueError):
        coverage.source(state)


def test_prepared_stage_is_required_for_sdk_recheck(tmp_path,monkeypatch):
    g=first(1837)
    row=g['condition']
    assert not formal_scene.eligible(row,()) and formal_scene.representative_eligible(row,())
    out=tmp_path/'s-q11-12345678'
    state=out/'S/runs/tad-sim'
    state.mkdir(parents=True)
    active=dict(kind='original',cid=digest(row),slot=1837)
    entry=dict(implementation='frozen',frozen_cid=active['cid'])
    check=lambda:stages.authorization(state,row,active,entry)
    with pytest.raises(ValueError):
        check()
    monkeypatch.setattr(formal,'implementation',lambda:'frozen')
    monkeypatch.setattr(representative_guard,'revision',lambda root:'a')
    ticket=dict(selection=coverage.SELECTION,stage_index=1,scope=[active['cid']],reopen=[active['cid']],
                pending_originals=g['slots'],implementation='frozen',revision='a',out=out.name,preview_only=False)
    def write(t):
        (out/'prepare').write_text(json.dumps(t))
        (out/'dispatch').write_text(json.dumps(t))
        (out/'deployment.json').write_text(json.dumps(dict(ticket=t)))
    write(ticket)
    with pytest.raises(ValueError):
        check()
    (out/'progress.jsonl').write_text(json.dumps(dict(event='专项重开',entry=entry))+'\n')
    check()
    for k,v in [('stage_index',True),('stage_index',2),('preview_only',True),('out','bad'),('revision','old'),
                ('scope',[]),('reopen',[]),('pending_originals',[1838])]:
        write(dict(ticket,**{k:v}))
        with pytest.raises(ValueError):
            check()
