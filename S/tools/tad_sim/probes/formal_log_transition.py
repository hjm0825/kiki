"""核验正式日志读取改版前的历史场景。仅在已关闭的来源和候选代码的副本间复算。"""
from collections import Counter
import json
from pathlib import Path

from formal import BATCH,approved,digest,require
from formal_archive import Catalog,ReadLedger
from probes.formal_migration_check import world
from release_store import digest_file

OLD_IMPL='9de73bdd288a04eb6f20bca6edd08e3f84160da29f419befff1b0359e8fde96a'
OLD_WORLD='8d28010a4f1f31f332c717be6c6c3078d49201a21e40af809c28b6caae40ec89'


def compare(base,cur,root):
    """指定原采集、候选 S 和本工作区 S。候选仅替换日志读取，控制和观察规则保持不变。"""
    state=base/'runs/tad-sim'
    require((base.parent/'before.json').read_bytes()==(base.parent/'after.json').read_bytes()
                and (base.parent/'pause').is_file(),'未确认原库关闭')
    catalog=Catalog(state,root)
    old_env,old=world(base)
    new_env,new=world(cur)
    changed={k for k in new if old.get(k)!=new[k]}
    require(old_env==OLD_WORLD and len(old)==46 and not set(old)-set(new)
            and changed=={'module.py','tad_ros_runtime.py','log_tail.py'}
            and set(new)-set(old)=={'log_tail.py'},'运行环境变更范围')
    with ReadLedger(state).transaction() as db:
        require(not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),'未决尝试')
        current={}
        for cid,seal,raw in db.execute('SELECT cid,seal,data FROM formal_scenes WHERE batch=?',(BATCH,)):
            obj=json.loads(raw)
            require(digest(obj)==seal and obj['implementation']==OLD_IMPL and obj['frozen_cid']==cid,
                    '历史场景绑定')
            current[cid]=obj
        history={}
        for tid,seal,raw in db.execute('SELECT token,seal,data FROM formal_prior_bindings'):
            obj=json.loads(raw)
            require(digest(obj)==seal,'早期实录绑定')
            history[tid]=obj
    rows,candidates,*_=approved(state)
    groups={digest(r):r for r in rows}
    require(set(current)<=candidates and all(groups[k]['category']=='S01' and
            groups[k]['params']['road_m']==6 for k in current),'本次只迁移已执行的 6 m S01 条件')
    require(set(history)<=set(catalog.entries),'历史关系指向无实录项')
    used={}
    changes={}
    records={}
    envs=Counter()
    for tid,entry in catalog.entries.items():
        run=catalog.recorded_run(tid)
        m=run.manifest
        cid=entry['campaign']['cid']
        original=current[cid]
        used[cid]=digest(original)
        previous=history.get(tid,original)
        require(m['formal']['scene_binding']==digest(previous) and previous['frozen_cid']==cid
                and previous['name']==original['name'],'旧录制绑定有变化')
        snap=dict(m['snapshot'])
        snap['scene_digest']=snap.pop('native_scene_digest')
        envs[snap['environment_sha256']]+=1
        raw=digest([m['binding'],snap])
        old_checked=digest([m['binding'],dict(snap,environment_sha256=old_env)])
        # 除环境摘要外，只允许已核对的实施摘要变化。
        require([raw]==previous['checked'] and original['checked']==[old_checked] and
                dict(previous,checked=[old_checked],implementation=OLD_IMPL)==original,'旧档重算与历史登记不符')
        updated=digest([m['binding'],dict(snap,environment_sha256=new_env)])
        require(changes.setdefault(old_checked,updated)==updated,'同条件产生多种候选环境')
        records[tid]=dict(slot=entry['slot'],source=entry['origin'],cert=entry['manifest'],
                          seal=digest(previous),checked=raw,previous=old_checked,updated=updated)
    require(len(used)==len(changes)==len(set(changes.values())),'条件与环境变更非一一对应')
    return dict(source=base.parent.name,old=OLD_IMPL,old_seals=sorted(used.values()),checked=changes,
                previous_environment=old_env,environment=new_env,versions=envs,unchanged_files=len(new)-len(changed),
                previous_files={k:old.get(k) for k in sorted(changed)},files={k:new[k] for k in sorted(changed)},
                binding=records,unattempted=sorted(set(current)-set(used)))
