"""复算 4039 之后两项静态场景的环境变更，原有 19 份声明按历史版本核对。"""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from formal_migration_check import world
from formal import BATCH, digest, require
from formal_gate import DOCS
from release_store import digest_file


def compare(base,cur):
    state=base/'runs/tad-sim'
    parents=[state,*map(Path,json.loads((state/'prior-archives.json').read_bytes()))]
    first=json.loads((cur.parent/DOCS/'formal/async-migration.json').read_bytes())
    require(digest(first)=='e188119a3ec87495a067dd3638bc1af050403d374747df927bde3a5ecd8d31ff','上一轮迁移依据')
    history={x['token']:x for x in first['records']}
    a,old=world(base)
    b,new=world(cur)
    changed={k for k in new if new[k]!=old.get(k)}
    require(not set(old)-set(new) and changed=={'module.py','editable_world.py','formal_obstacles.py'}
            and a==first['environment'],'环境变更范围')
    changes={}
    records=[]
    with closing(sqlite3.connect((state/'batches.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        for cid,seal,data in db.execute('select cid,seal,data from formal_scenes where batch=? order by cid',(BATCH,)):
            c=json.loads(data)
            require(digest(c)==seal and c['frozen_cid']==cid,'原绑定')
            for tid,slot,bound,raw in db.execute("""select a.id,s.slot,coalesce(h.seal,?),coalesce(h.data,?)
                from attempts a join slots s on s.slot=a.slot left join formal_prior_bindings h on h.token=a.id
                where s.cid=? and s.batch=? and json_extract(a.result,'$.executed')=1 order by s.slot""",
                (seal,data,cid,BATCH)):
                path,=[t/'runs'/tid/'manifest.json' for t in parents if (t/'runs'/tid/'manifest.json').exists()]
                m=json.loads(path.read_bytes())
                require(m['run_id']==tid==m['request_id'] and m['campaign']['cid']==cid
                        and m['campaign']['slot']==slot and m['campaign']['batch']==BATCH,'运行身份')
                prev=json.loads(raw)
                require(m['formal']['scene_binding']==bound==digest(prev) and m['mode']=='formal'
                        and m['recording']=='locked','归档摘要')
                snap=dict(m['snapshot'])
                snap['scene_digest']=snap.pop('native_scene_digest')
                original=digest([m['binding'],snap])
                prev_env=first['previous_environment'] if tid in history else a
                require(prev_env==snap['environment_sha256'] and prev['checked']==[original],'历史环境')
                current=digest([m['binding'],dict(snap,environment_sha256=a)])
                require(c==dict(prev,checked=[current],implementation=c['implementation']),'场景配置')
                record=dict(token=tid,slot=slot,original_seal=bound,old_checked=original,
                            manifest_sha256=digest_file(path),source=path.parents[5].name)
                if tid in history:
                    require(record==history.pop(tid) and current==first['checked'][original],'上轮快照')
                updated=digest([m['binding'],dict(snap,environment_sha256=b)])
                require(updated==changes.setdefault(current,updated),'目标摘要')
                records.append(dict(record,previous_checked=current,previous_seal=seal))
    require(not history and len(records)==19 and len(changes)==2,'历史覆盖')
    return dict(source=base.parent.name,change='新增正式中途静态事件。历史两组未配置事件，逐档复算，原绑定不变。',
                previous_environment=a,environment=b,checked=changes,unchanged_files=len(new)-len(changed),
                files={k:[old.get(k),new[k]] for k in sorted(changed)},records=records)


if __name__=='__main__':
    print(json.dumps(compare(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()),ensure_ascii=False,indent=2))
