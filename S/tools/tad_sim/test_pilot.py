from copy import deepcopy
from pathlib import Path
import shutil

import pytest

from batch_runtime import override, reference
from campaign import Ledger
from ego_config import INITIAL
from module_binding import digest
import pilot
from probes.pilot_server import install
from site_map import SiteMap
from test_first_cases import presets

SOURCE=Path(__file__).resolve().parents[3]/'openspec/changes/adapt-s-for-p1-baseline/evidence/conditions/plan.json.gz'


def test_frozen_selection_and_geometry(tmp_path):
    rows=pilot.selected(SOURCE)
    assert len(rows)==len(pilot.REASONS)==27
    assert [i for i,row in enumerate(rows) if pilot.layout(row)[1]==('static',)]==list(range(6))
    import pilot_yard, yard
    with pytest.raises(ValueError,match='版本'):
        pilot.geometry(SiteMap.publish(tmp_path,yard.generate()),rows[0])
    site=SiteMap.publish(tmp_path,pilot_yard.generate())
    for row in rows:
        pilot.geometry(site,row)
    assert 'static' in site.audit['issues']
    for key,value in [('direction',103),('markings',['solid']),('obstype',0)]:
        wrong=deepcopy(site)
        wrong.source.references['static'][key]=value
        with pytest.raises(ValueError):
            pilot.geometry(wrong,rows[0])
    site.source.references['static']['permissions']['forward']['borrow_left']=False
    with pytest.raises(ValueError):
        pilot.geometry(site,rows[0])


def test_binding(presets,monkeypatch):
    service,_=presets
    shutil.copyfile(SOURCE,service.state/'pilot-source.gz')
    rows=pilot.selected(SOURCE)
    catalog=install(service,rows)
    ledger=Ledger(service.state)
    opts=dict(name='测试',by='id',selected=[r['id'] for r in catalog],repeats=1,versions=[INITIAL])
    key=ledger.save(opts,catalog)
    plan=ledger.read(key)
    pilot.check_plan(plan)
    for change in [dict(condition=rows[1]),dict(frozen_cid=digest(rows[1])),dict(bundle='wrong')]:
        with pytest.raises(ValueError):
            pilot.check_plan(dict(plan,conditions=[dict(catalog[0],**change),*catalog[1:]]))
    # 仅在 pytest 临时目录构造已准入账本，验实际尝试和原生配置关联。
    monkeypatch.setattr('campaign.admission',lambda *a:dict(evidence=pilot.CHECKS,plan=key))
    ledger.create(key,'test','pilot')
    from batch_api import request
    for action in ('start','resume'):
        with pytest.raises(ValueError,match='专项'):
            request(service,dict(action=action,config=key,batch='test'))
    job=ledger._next('test')
    row=job['data']
    ref=dict(reference(job),scene_id=row['id'],revision=row['revision'],defaults_revision=row['defaults_revision'])
    binding=override(service,ref)
    scene=service.scenes.capture(row['id'])
    with pytest.raises(ValueError):
        service._scene_snapshot(scene,binding,None)
    with pytest.raises(ValueError):
        service._scene_snapshot(scene,binding,None,pilot_row=rows[1])
    snap=service._scene_snapshot(scene,binding,None,pilot_row=rows[0])
    manifest=dict(campaign=ref,binding=binding,snapshot=snap,step_ms=50,mode='pilot',
                  request_id=job['id'],record=True,recording='locked')
    def verify(**edits):
        return pilot.verify_run(service.state,dict(manifest,**edits))[0]
    assert verify()['independent_authorization']=='未通过'
    for patch in [dict(mode='formal'),dict(mode='batch'),dict(recording='off'),dict(q18={}),
                  dict(campaign=dict(ref,slot=2)),dict(request_id='other'),
                  dict(snapshot=dict(snap,barriers=pilot.inputs(rows[1])['barriers'])),
                  dict(binding=dict(binding,planning=dict(binding['planning'],overrides={'x':1}))),
                  dict(snapshot=dict(snap,first_case='B'))]:
        with pytest.raises(ValueError):
            verify(**patch)
    ledger._commit(job,dict(platform='执行中断',algorithm='执行中断'))
    with pytest.raises(ValueError,match='活动尝试'):
        verify()
