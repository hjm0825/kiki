"""正式范围、全量计划与逐次准入反例。只在临时目录创建台账。"""
from copy import deepcopy
import json
from pathlib import Path
import pytest
import formal
import formal_scene as scene
import formal_gate
from module_binding import digest
from campaign import Ledger,preview
from batch_runtime import reference

ROOT=Path(__file__).resolve().parents[3]


def test_async_changes_only_the_reviewed_history():
    changes=json.loads((ROOT/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal/async-migration.json').read_bytes())
    assert len(changes['records'])==15 and changes['checked']==formal._ASYNC_CHECKED
    for key,value in changes['checked'].items():
        prior=dict(checked=[key],implementation='old',seed=55)
        entry=dict(prior,checked=[value],implementation=formal.implementation())
        assert formal.continued(prior,entry)
        for bad in (dict(entry,seed=56),dict(entry,checked=['unknown']),dict(entry,checked=[value,value])):
            assert not formal.continued(prior,bad)
        assert not formal.continued(entry,dict(prior,implementation=formal.implementation()))


def test_approved_scope(tmp_path):
    rows,candidates,config,rules=formal.stage_files(tmp_path,ROOT)
    assert len(candidates)==208 and len(rows)==1342
    assert {digest(r) for r in rows if r['category'] in ('S01','S02') and
            r['params']['borrow']=='左'}==candidates
    plan=preview(formal.options(),rows)
    assert formal.check_plan(tmp_path,plan)[2]==rules
    for i in (0,1,81,210,1341):
        old=plan['conditions'][i]
        plan['conditions'][i]=rows[2]
        with pytest.raises(ValueError):
            formal.check_plan(tmp_path,plan)
        plan['conditions'][i]=old
    file=tmp_path/'formal-evidence/scope-approval.json'
    obj=json.loads(file.read_bytes())
    obj['approved']=False
    file.write_text(json.dumps(obj))
    with pytest.raises(ValueError,match='批准'):
        formal.approved(tmp_path)
    file.unlink()
    with pytest.raises(ValueError,match='范围'):
        formal.approved(tmp_path)


@pytest.mark.parametrize('interruption',[None,'no_manifest','lost_tail'])
def test_attempt_binding_and_resume(tmp_path,monkeypatch,interruption):
    rows,candidates,config,rules=formal.stage_files(tmp_path,ROOT)
    ledger=Ledger(tmp_path)
    key=ledger.save(formal.options(),rows)
    batch=formal.BATCH
    with pytest.raises(ValueError):
        ledger.create(key,batch,'formal')
    monkeypatch.setattr(formal_gate,'review',lambda state:dict(rules,platform=formal.CHECKS,
        pilot=config['pilot'],plan_sha256=formal.PLAN,evidence='fixture'))
    monkeypatch.setattr(formal_gate,'check_stamp',lambda state,evidence:None)
    ledger.create(key,batch,'formal')
    assert ledger.progress(batch)['planned']==4026 and not ledger._next(batch)
    row=rows[0]
    world=scene.inputs(row)
    binding=dict(config['modules'],**config['defaults_environment'],ego='Ego_001',scene_id=41,
                 barriers=world['barriers'])
    snap=dict(config['simulation'],scene_id=41,scene_name=scene.name(row),bundle_id=scene.BUNDLE,
              map_sha256=scene.MAP,xodr_sha256=scene.XODR,step_ms=50,start_pose=[140.,330.,0.],
              goal_pose=[220.,330.,0.],start_speed=0,traffic_random_seed=55,scene_objects=[],
              traffic_events=[],waypoints=[],barriers=binding['barriers'])
    entry=dict(id=41,scene_id=41,name=scene.name(row),revision=2,defaults_revision=0,
               frozen_cid=digest(row),scope=formal.APPROVAL,bundle=scene.BUNDLE,seed=55,
               implementation=formal.implementation(),sensor_seed=1,checked=[digest([binding,snap])])
    for index in [1,2,71,81,82,211,601]:
        with pytest.raises(ValueError):
            formal.register(ledger,batch,rows[index],entry)
    formal.register(ledger,batch,row,entry)
    with pytest.raises(ValueError):
        formal.register(ledger,batch,row,dict(entry,checked=['other']))
    for params in [(31,50,1),(1,49,1)]:
        with pytest.raises(ValueError,match='空间预算'):
            ledger.dispatch(batch,'bad',None,limit=params[0],reserve=params[1]*formal.GIB,estimate=formal.GIB)
    monkeypatch.setattr('campaign.shutil.disk_usage',lambda path: type('Disk',(),dict(free=50*formal.GIB)))
    reply=ledger.dispatch(batch,'low',None,limit=1,reserve=50*formal.GIB,estimate=formal.GIB)
    assert '空间' in reply['warning'] and not reply['completed']
    job=ledger._next(batch)
    assert job['slot']==1 and job['formal_scene']==entry
    ref=dict(reference(job),scene_id=41,revision=2,defaults_revision=0)
    manifest=dict(mode='formal',step_ms=50,record=True,recording='locked',request_id=job['id'],
                  binding=binding,snapshot=snap,campaign=ref)
    assert formal.verify_run(tmp_path,manifest)[1]==row
    for changes in [dict(mode='pilot'),dict(pilot={}),dict(recording='off'),
                    dict(campaign=dict(ref,rep=2)),dict(snapshot=dict(snap,scene_id=42)),
                    dict(request_id='unlinked'),dict(binding=dict(binding,weather={}))]:
        with pytest.raises(ValueError):
            formal.verify_run(tmp_path,dict(manifest,**changes))
    resumed=ledger._next(batch,allow_new=False)
    assert resumed['id']==job['id'] and resumed['recover']
    if interruption:
        from batch_runtime import run_one
        from types import SimpleNamespace
        from history import RunArchive
        from test_history import frame
        token=job['id']
        root=tmp_path/'runs'
        if interruption=='no_manifest':
            (root/token).mkdir(parents=True)
        else:
            archive=RunArchive(root,dict(manifest,version={'id':'test'}),token)
            archive.append(frame(0))
            archive.writer.file.close()
            archive.db.close()
            archive.lock.close()
        service=SimpleNamespace(state=tmp_path,runs=root)
        reply=ledger.dispatch(batch,'held',lambda j:run_one(service,j),limit=3,
                              reserve=50*formal.GIB,estimate=formal.GIB)
        assert reply['completed']==1 and '暂停分派' in reply['warning']
        with ledger.transaction() as db:
            result=json.loads(db.execute('select result from slots where slot=1').fetchone()[0])
            assert result['platform']==result['algorithm']=='执行中断'
            assert result['run_id']==token and result['locked']==(interruption=='lost_tail')
            assert db.execute('select count(*) from attempts').fetchone()[0]==1
            if interruption=='lost_tail':
                assert result['frame_count']==1 and result['gaps']
        with pytest.raises(ValueError,match='复核'):
            ledger._next(batch)
        return
    ledger._commit(resumed,dict(platform='执行中断',algorithm='执行中断'),retry=True)
    retry=ledger._next(batch)
    assert retry['slot']==1 and retry['id']!=job['id']
    with pytest.raises(ValueError):
        formal.verify_run(tmp_path,manifest)
    for rep in (1,2,3):
        item=ledger._next(batch)
        assert item['rep']==rep
        ledger._commit(item,dict(platform='通过',algorithm='失败'))
    assert not ledger._next(batch) and ledger.progress(batch)['remaining']==4023


def test_halt_requires_same_condition_retest(tmp_path,monkeypatch):
    rows,_,config,rules=formal.stage_files(tmp_path,ROOT)
    ledger=Ledger(tmp_path)
    batch=formal.BATCH
    monkeypatch.setattr(formal_gate,'review',lambda state:dict(rules,platform=formal.CHECKS,
        pilot=config['pilot'],plan_sha256=formal.PLAN,evidence='fixture'))
    ledger.create(ledger.save(formal.options(),rows),batch,'formal')
    row=rows[0]
    entry=dict(id=41,scene_id=41,name=scene.name(row),revision=2,defaults_revision=0,
               frozen_cid=digest(row),scope=formal.APPROVAL,bundle=scene.BUNDLE,seed=55,
               implementation=formal.implementation(),sensor_seed=1,checked=['fixture'])
    formal.register(ledger,batch,row,entry)
    job=ledger._next(batch)
    ledger._commit(job,dict(platform='证据不足',algorithm='证据不足',halt='测试中断',run_id=job['id']))
    def go(runner):
        return ledger.dispatch(batch,'redo',runner,limit=1,reserve=50*formal.GIB,estimate=formal.GIB)
    with pytest.raises(ValueError,match='复核'):
        go(None)
    for token,reason in [(job['id'],''),('other','复核依据')]:
        with pytest.raises(ValueError):
            ledger.repair_formal(1,token,reason)
    retry=ledger.repair_formal(1,job['id'],'已修复模拟的缺帧问题')
    def run(j):
        assert j['slot']==retry and j['cid']==job['cid'] and j['kind']=='retest'
        return dict(run_id=j['id'],locked=True,platform='证据不足',algorithm='证据不足')
    assert go(run)['completed']==1
    with pytest.raises(ValueError,match='复核'):
        ledger.dispatch(batch,'next',None,limit=1,reserve=50*formal.GIB,estimate=formal.GIB)
    assert ledger.positions(batch)[0]['result']['halt']=='测试中断'


def test_restore_after_editor_scan(tmp_path):
    import sqlite3
    from types import SimpleNamespace
    from probes.formal_server import restore_scenes
    rows,*_=formal.stage_files(tmp_path,ROOT)
    old=tmp_path/'old'
    new=tmp_path/'desktop/userdata'
    table='sys/scenario/simu_scene.sqlite'
    data='data/scenario/scene'
    for folder in (new,old/'desktop/userdata'):
        (folder/table).parent.mkdir(parents=True)
        (folder/data).mkdir(parents=True)
        with sqlite3.connect(folder/table) as db:
            db.execute('CREATE TABLE scenes(id INTEGER PRIMARY KEY,name,map,path,info,label,sets,content,type,traffictype)')
            db.execute('CREATE TABLE scenesets(id INTEGER PRIMARY KEY,content)')
            db.execute("INSERT INTO scenesets VALUES(1,',1,')")
    name=scene.name(rows[0])
    road='site_'+scene.BUNDLE+'.xodr'
    with sqlite3.connect(old/'desktop/userdata'/table) as db:
        db.execute("INSERT INTO scenes(id,name,map,type) VALUES(43,?,?,'sim')",(name,road))
    origin=old/'desktop/userdata'/data
    (origin/(name+'.sim')).write_text('<simulation><traffic>s_test_traffic.xml</traffic></simulation>')
    (origin/'s_test_traffic.xml').write_text('<traffic/>')
    (tmp_path/'prior-archives.json').write_text(json.dumps([str(old)]))
    service=SimpleNamespace(state=tmp_path,scenes=SimpleNamespace(userdata=new))
    restore_scenes(service,rows)
    with sqlite3.connect(new/table) as db:
        assert db.execute('SELECT id,name,path FROM scenes').fetchone()==(43,name,str(new/data/(name+'.sim')))
    assert (new/data/'s_test_traffic.xml').read_text()=='<traffic/>'
    with pytest.raises(FileExistsError):
        restore_scenes(service,rows)


@pytest.mark.parametrize('mode',['formal','manual'])
def test_sdk_vehicle_check_after_identity(tmp_path,monkeypatch,mode):
    """执行真实 on_reset 到 T100 轮廓校验，避免局部身份变量覆盖车型函数。"""
    import importlib.util
    import sys
    from types import SimpleNamespace as NS
    from site_map import SiteMap
    from ego_geometry import expected
    import yaml
    for name,symbol in [('location','Location'),('traffic','Traffic'),('trajectory','Trajectory')]:
        monkeypatch.setitem(sys.modules,name+'_pb2',NS(**{symbol:object}))
    monkeypatch.setitem(sys.modules,'txsim_module',NS(SimModule=object,SimModuleService=object))
    spec=importlib.util.spec_from_file_location('q11_sdk_module',Path(__file__).with_name('module.py'))
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.VehicleCenters=lambda *args:None
    mod.Location=NS(FromString=lambda _:NS(position=NS(x=0,y=0),rpy=NS(z=0)))
    mod.grid_yaw=lambda *args:0
    ring=NS(xy=lambda *args:args,road_pose=lambda *args:args,bundle=NS(identity='test'),snapshot_fields={})
    monkeypatch.setattr(SiteMap,'load',lambda *args:ring)
    monkeypatch.setattr(formal,'verify_run',lambda *args:({'condition_id':'S01-unit'},{}))
    monkeypatch.setattr(scene,'geometry',lambda site,row:site)
    vehicle=expected(yaml.safe_load((ROOT/'S/vehicle/t100.yaml').read_text()))
    snap=dict(map_kind='business',bundle_id='test',scene_objects=[],ego_geometry=vehicle)
    path=tmp_path/'scene.sim'
    path.write_text('<simulation/>')
    manifest=dict(mode=mode,snapshot=snap)
    if mode=='formal':
        manifest['formal']=dict(condition_id='S01-unit')
    path.with_suffix('.t100.json').write_text(json.dumps(manifest))
    helper=NS(scenario_file_path=lambda:path,map_file_path=lambda:'road',ego_start_location=lambda:None,
              ego_destination=lambda:(1.,2.),vehicle_measurements=lambda:[])
    sdk=mod.T100Module(ROOT/'S',tmp_path)
    sdk.close=lambda:None
    class Checked(Exception):
        pass
    def validate(doc,target):
        assert target==vehicle
        raise Checked
    mod.validate_scene=validate
    with pytest.raises(Checked):
        sdk.on_reset(helper)
