"""4039 的一次性、可重验续采依据。旧档仍只接受实际发车时的准入值。"""
import json
from pathlib import Path

from formal import BATCH, admit, digest, require
from formal_gate import CHECKS, DOCS, FIRST, _source, _stamp, _Q18_CACHE, _checked_cache

OLD='dc5982ae3b1f8478c9d68a7abd8d653b944295f5218dac901e517465f8d3b86b'
NEW='04853c7163c1dd7448e57e991f5af89b15e9938eed2786942dd9a52648fc54e2'
INCIDENT='132b81d7d643851fcff4d9f47cd5f9b69b4efd1f3081d2dfa8c1b29052f4de2e'
PROOF='3075f93a28d5f82b25d597223135ee23ca577328faf5fc003278c758490fbc57'


def collect(repo):
    from probes.isolated import fingerprint
    folder=repo/DOCS/'formal'
    q18=json.loads((repo/DOCS/'first/s-q18-tohmrtp7/archive.json').read_bytes())
    incident=json.loads((folder/'position-4039.json').read_bytes())
    require(digest(incident)==INCIDENT and incident['admission']==OLD,'原异常凭证')
    migration=json.loads((folder/'event-migration.json').read_bytes())
    require(digest(migration)=='f2581eaa0106311fd30aa348b4c758136574bcf44be9c5780a7a353a8a53afab',
            '旧档、环境和场景迁移清单')
    root=repo/FIRST
    require(root==Path(q18['root']) and _stamp(repo)==NEW,'首测来源')
    keys={'maps','sites','scene-snapshots','desktop-verification',*('runs/'+k for k in _Q18_CACHE)}
    require(q18['fingerprints'].keys()==keys,'首测归档清单')
    actual={k:fingerprint(root/k) for k in sorted(keys)}
    require(actual==q18['fingerprints'],'首测原件与初始归档不符')
    caches={k:_checked_cache(root/'runs'/k/'history.db-shm') for k in sorted(_Q18_CACHE)}
    require(_stamp(repo)==NEW,'复核期间发生变化')
    return dict(previous=OLD,observed_before_fix='57f872c1ddee621a85bc52a452404173012aaa354573cc9a9e17583e9055b26f',
                new=NEW,source=incident['source'],incident=INCIDENT,platform=CHECKS,
                verified=27,retests=2,fingerprints=actual,shared_index=caches,wal_bytes=0,
                scene_migration=digest(migration),tokens=sorted(r['token'] for r in migration['records']))


def admission_matches(db,token,active,observed):
    if active!=NEW:
        return active==OLD and observed==OLD
    link=db.execute('SELECT review FROM formal_repairs WHERE original=4039 AND retry=4046').fetchone()
    if not link:
        return False
    proof=json.loads(link[0]).get('transition')
    return digest(proof)==PROOF and observed==(OLD if token in proof['tokens'] else NEW)


def migrate(ledger,source,data):
    """仅在全新、尚未启动的副本中换监视摘要，不动旧库、旧结果、门限或计划。"""
    state=ledger.path.parent
    repo=_source(state)
    require(source.resolve()==repo/'S/runs/s-q11-0nc8fa5t' and state.parents[2]!=source.resolve()
            and not (state.parents[2]/'desktop.log').exists() and digest(data)==INCIDENT,'原始事故来源')
    proof=collect(repo)
    require(digest(proof)==PROOF and json.loads((repo/DOCS/'formal/admission-4039.json').read_bytes())==proof,
            '跨版依据不符')
    from probes.formal_scene_transition import compare
    require(digest(compare(source.resolve()/'S',repo/'S'))==proof['scene_migration'],'旧档原件或部署环境变化')
    from ego_config import encode
    with ledger.transaction() as db:
        row=db.execute("SELECT * FROM batches WHERE id=? AND stage='formal'",(BATCH,)).fetchone()
        prior=json.loads(row['rules'])
        require(digest(prior)=='860598ed4384be4069d407a33369da8dc260c2e2ee3955c0b730032f2697a253'
                and prior['evidence']==OLD,'原审批条目')
        tokens=db.execute("""SELECT a.id FROM attempts a JOIN slots s ON a.slot=s.slot
            WHERE s.batch=? AND json_extract(a.result,'$.executed')=1 ORDER BY a.id""",(BATCH,)).fetchall()
        require([r[0] for r in tokens]==proof['tokens'] and not db.execute(
                'SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),'旧档编号或未决任务')
        current=admit(state,ledger._read(db,row['config']))
        from formal_gate import review
        checked=review(state)
        require(current==dict(prior,evidence=NEW) and
                all(checked[k]==proof[k] for k in ('verified','retests','platform')),'准入结论或门限变化')
        db.execute("UPDATE batches SET rules=? WHERE id=?",(encode(current),BATCH))
    return proof
