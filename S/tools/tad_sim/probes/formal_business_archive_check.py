"""直道前车、双入口许可在临时编辑器保存后按实际冻结接口核对。"""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from business_elements import InvalidDraft
from formal import PLAN,approved,digest,require
import formal_follow as follow
import formal_follow_scene
import formal_permit_scene as permit
from formal_follow_freeze import candidate
from formal_native_inputs import frozen_car
from formal_permits import disposition
from formal_scene import BUNDLE
from probes.formal_s03_archive_check import workspace,setup_modules,prepare,transfer
from probes.isolated import ROOT


def select(row):
    if row['category']=='S04' and follow.matches(row):
        return formal_follow_scene.positions(row),follow.inputs(row)['draft']
    if row['category']=='S05' and disposition(row)=='单次访问':
        return permit.positions(row),permit.draft(row)


def exercise(api,site,row,config,points,draft,shape):
    native,binding = prepare(api,row,config,points,[])
    i = native.scene_id
    saved = api.scene_config(dict(action='save_elements',scene_id=i,draft=draft,revision=0,bundle=BUNDLE))
    require(saved['revision']==1 and digest(saved['draft'])==digest(draft),'业务草稿保存')
    try:
        snap = api._scene_snapshot(native,binding,None)
    except InvalidDraft as e:
        require(row['category']=='S04' and len(e.info['issues'])==1 and
                saved['issues']==e.info['issues'],'非预期错误')
        alt = candidate(api.map_store,i,site,row,shape)
        return dict(stage='冻结拒绝',issues=e.info['issues'],candidate_digest=alt['business_sha256'])
    require(not saved['issues'] and all(snap.get(k)==v for k,v in config['simulation'].items()
                                       if k!='environment_sha256'),'保存或模拟配置漂移')

    def validate(actual,binding,condition,*,site,scene):
        if condition['category']=='S04':
            return formal_follow_scene.validate(api.map_store,site,scene,condition,shape,actual,binding)
        return permit.validate(api.map_store,site,scene,condition,actual,binding)

    info = validate(snap,binding,row,site=site,scene=native)
    require(info['condition_sha256']==digest(row) and info['independent_authorization']=='不适用','业务条件身份')
    sealed = api.scenes.seal(native,snap,binding)
    pair = dict(scene_digest=sealed.digest,native_scene_digest=native.digest)
    return dict(stage='加载文件核对',business=snap['business_sha256'],**pair,
                **transfer(api,row,pair,snap,binding,validate))


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    source = closed/'S/runs/tad-sim'
    rows,_,config,_ = approved(source)
    shape = frozen_car()['envelope_m']
    records = []
    with TemporaryDirectory() as folder:
        api,site = workspace(Path(folder),source,config)
        setup_modules(api,source)
        for i,row in enumerate(rows):
            args = select(row)
            if args:
                record = exercise(api,site,row,config,*args,shape)
                records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],
                                    category=row['category'],**record))
    counts = Counter(r['category']+r['stage'] for r in records)
    require(counts=={'S04冻结拒绝':87,'S04加载文件核对':25,'S05加载文件核对':20},'业务冻结范围变化')
    return dict(plan=PLAN,source=closed.name,records=records,counts=counts,formal_executed=0,
                scope='隔离的文件副本，业务草稿仍与原临时工作区比对。没有启动引擎或改写引用规则。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
