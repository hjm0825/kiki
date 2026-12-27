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
    if active == BOOT:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='formal_mount'").fetchone():
            return False
        stored = db.execute('SELECT receipt FROM formal_mount WHERE batch=?', (BATCH,)).fetchone()
        if not stored or digest(json.loads(stored[0])) != MOUNT_PROOF:
            return False
    elif active!=NEW:
        return active==OLD and observed==OLD
    link=db.execute('SELECT review FROM formal_repairs WHERE original=4039 AND retry=4046').fetchone()
    if not link:
        return False
    proof=json.loads(link[0]).get('transition')
    if digest(proof) != PROOF:
        return False
    expected = OLD if token in proof['tokens'] else NEW if token == LAST else active
    return observed == expected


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


# 仅适用 4046 断点后核实的挂载变化。实时检查仍逐项使用实际 st_dev。
MOUNT_PROOF = '9392765c681fb6fde7dd52514d9c04ee0c6d92dd3ddcd3a0d9baade27b71d6ca'
BOOT = 'bb4087c77293bcc35628ec8de88e5e5294b30b4f0c371bc1626b5a5d81ac152e'
CHECKPOINT = 'dfbe71184cb8b7758aa95466bfcd4773dac6fab5b39a8b2aab175deca26bb078'
LINKS = '9f9ec1616aa09f33f8ce88a2d34d46ebdbcd9dd54d3765967241f38e8ec773b1'
LAST = 'e6579971f5e94458ac43cb6d3fd2124a'


def mount_receipt(repo):
    """按原监视格式复算前后两份指纹。普通文件和链接目标均不能变。"""
    import os
    from formal_gate import ARCHIVE, REVIEWS, RULES, PLAN, _inventory
    stats = _inventory(repo)
    prior, links = [], {}
    for item in stats:
        file = Path(item[0])
        if file.is_symlink():
            target = os.readlink(file)
            require(item[1] == 65 and file.suffix == '.INFO' and Path(target).name == target
                    and file.resolve(strict=True).parent == file.parent
                    and not (file.parent/target).is_symlink(), '日志链接设备或目标')
            links[str(file.relative_to(repo))] = target
            item = (item[0], 75, *item[2:])
        prior.append(item)
    prefix = [ARCHIVE, REVIEWS, RULES, PLAN, CHECKS]
    require(len(links) == 160 and digest(links) == LINKS and digest(prefix+[prior]) == NEW
            and digest(prefix+[stats]) == BOOT, '断点原件变化超出已核实的日志链接设备号')
    return dict(previous=NEW, current=BOOT, previous_device=75, current_device=65,
                entries=len(stats), links=len(links), targets=LINKS, checkpoint=CHECKPOINT)


def _checkpoint(db, source, repo):
    from release_store import digest_file
    doc = json.loads((repo/DOCS/'formal/checkpoint-4046.json').read_bytes())
    require(digest(doc) == CHECKPOINT and source == repo/'S/runs'/doc['source']/'S/runs/tad-sim',
            '断点目录或凭证')
    for key, expected in doc['sha256'].items():
        require(digest_file(source.parents[2]/key) == expected, '断点文件 '+key)
    roots = [source, *map(Path, json.loads((source/'prior-archives.json').read_bytes()))]
    records = {r['token']:r for r in doc['records']}
    attempts = db.execute("""SELECT a.id,a.slot,a.result,s.kind,coalesce(h.seal,f.seal) seal,
                  coalesce(h.data,f.data) entry FROM attempts a JOIN slots s ON s.slot=a.slot
                  JOIN formal_scenes f ON f.cid=s.cid AND f.batch=s.batch
                  LEFT JOIN formal_prior_bindings h ON h.token=a.id
                  WHERE a.result=s.result AND json_extract(a.result,'$.executed')=1""").fetchall()
    require(len(attempts) == len(records) == 20 and not db.execute(
            'SELECT 1 FROM attempts WHERE result IS NULL').fetchone(), '断点尝试不符')
    for row in attempts:
        token = row['id']
        paths = [s/'runs'/token/'manifest.json' for s in roots if (s/'runs'/token).is_dir()]
        require(len(paths) == 1, '断点清单缺失或重复')
        path = paths[0]
        m = json.loads(path.read_bytes())
        require(records.pop(token, None) == dict(token=token, slot=row['slot'], kind=row['kind'],
                manifest_sha256=digest_file(path), source=path.parents[5].name,
                result_digest=digest(json.loads(row['result']))) and m['request_id'] == token
                and m['formal']['scene_binding'] == row['seal'] == digest(json.loads(row['entry']))
                and admission_matches(db,token,NEW,m['formal']['admission']), '断点记录或场景绑定')
    require(not records, '断点覆盖')


def resume_monitor(ledger, proof):
    """原件重新准入后，仅在 4046 的新副本首次预检时迁移监视值。"""
    state = ledger.path.parent
    with ledger.transaction() as db:
        batch = db.execute('SELECT * FROM batches WHERE id=? AND stage="formal"', (BATCH,)).fetchone()
        if not batch or proof['evidence'] == json.loads(batch['rules'])['evidence']:
            return
        folder = state.parents[2]
        repo = _source(state)
        source = Path(json.loads((state/'prior-archives.json').read_bytes())[0])
        rules = json.loads(batch['rules'])
        require(folder.parent == repo/'S/runs' and folder != source.parents[2]
                and not (folder/'dispatch').exists() and not (folder/'after.json').exists()
                and (folder/'prepare').is_file() and proof['evidence'] == BOOT
                and proof['verified'] == 27 and proof['retests'] == 2 and proof['platform'] == CHECKS
                and digest(rules) == '0378e5a96c344cd18249f3ad7feea7fa582838ad8881292e6e7e3c689759b1d2',
                '断点监视迁移前提')
        _checkpoint(db,source,repo)
        receipt = mount_receipt(repo)
        require(digest(receipt)==MOUNT_PROOF,'挂载复核摘要')
        current = admit(state,ledger._read(db,batch['config']))
        require(current == dict(rules, evidence=BOOT), '仅允许监视值变化')
        from ego_config import encode
        db.execute('CREATE TABLE formal_mount(batch TEXT PRIMARY KEY, receipt TEXT NOT NULL)')
        db.execute('INSERT INTO formal_mount VALUES(?,?)', (BATCH,encode(receipt)))
        db.execute('UPDATE batches SET rules=? WHERE id=?', (encode(current), BATCH))
        return receipt
