"""复算旧版 15 次正式录制的场景摘要迁移。只读，不启动仿真。"""
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

from module_binding import digest
from release_store import digest_file


def world(root):
    t=root/'tools/tad_sim'
    files=[t/n for n in ('module.py','native_scene.py','ego_geometry.py','control_module.py','worker.py',
                        'module_binding.py','module_parameters.py','ego_config.py','world_actions.py',
                        'rerun.py','first_cases.py','pilot.py','pilot_business.py','pilot_events.py','batch_runtime.py')]
    files.append(root/'maps/pilot_yard.py')
    files.extend(sorted((root/'adapter').glob('*.py')))
    files.extend(root/'maps'/name for name in ('start_area.py','business_elements.py'))
    stamps=[(i.name,digest_file(i)) for i in files]
    return hashlib.sha256(json.dumps(stamps).encode()).hexdigest(),dict(stamps)


def compare(base,cur):
    state=base/'runs/tad-sim'
    parents=[state,*map(Path,json.loads((state/'prior-archives.json').read_bytes()))]
    a,old=world(base)
    b,new=world(cur)
    assert old.keys()==new.keys() and {k for k in new if new[k]!=old[k]}=={'batch_runtime.py'}
    db=sqlite3.connect(f'file:{state}/batches.sqlite?mode=ro&immutable=1',uri=True)
    changes={}
    records=[]
    for cid,seal,data in db.execute('select cid,seal,data from formal_scenes order by cid'):
        c=json.loads(data)
        assert digest(c)==seal and c['frozen_cid']==cid
        for tid,slot,bound in db.execute("""select a.id,s.slot,coalesce(h.seal,?) from attempts a
            join slots s on s.slot=a.slot left join formal_prior_bindings h on h.token=a.id
            where s.cid=? and json_extract(a.result,'$.executed')=1 order by s.slot""",(seal,cid)):
            path=next(t/'runs'/tid/'manifest.json' for t in parents if (t/'runs'/tid/'manifest.json').exists())
            m=json.loads(path.read_bytes())
            assert m['run_id']==tid==m['request_id'] and m['campaign']['cid']==cid and m['campaign']['slot']==slot
            assert m['formal']['scene_binding']==bound and m['mode']=='formal' and m['recording']=='locked'
            snap=dict(m['snapshot'])
            snap['scene_digest']=snap.pop('native_scene_digest')
            assert a==snap['environment_sha256'] and [digest([m['binding'],snap])]==c['checked']
            updated=digest([m['binding'],dict(snap,environment_sha256=b)])
            assert updated==changes.setdefault(c['checked'][0],updated)
            records.append(dict(token=tid,slot=slot,original_seal=bound,old_checked=c['checked'][0],
                                manifest_sha256=digest_file(path),source=path.parents[5].name))
    db.close()
    assert len(records)==15 and len(changes)==2
    return dict(source=base.parent.name,change='仅调整正式批次执行收尾和恢复检查。其他环境文件、场景及配置逐项保持原值。',
                previous_environment=a,environment=b,checked=changes,previous_batch_runtime=old['batch_runtime.py'],
                batch_runtime=new['batch_runtime.py'],unchanged_files=len(new)-1,records=records)


if __name__=='__main__':
    print(json.dumps(compare(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()),ensure_ascii=False,indent=2))
