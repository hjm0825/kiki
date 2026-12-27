"""只读复核代表集准入。已在上次关闭前创建的补测必须连同原始异常、探测和安全凭证一起核对。"""
from collections import Counter
import gzip
import json
from pathlib import Path

from campaign import Ledger
import formal
from formal import APPROVAL, BATCH, digest, require
from formal_archive import Catalog, ReadLedger
import formal_gate
import formal_gaps
from formal_precheck import inspect, ledger_positions
import formal_scene
import formal_stop
from formal_transition import BOOT, MOUNT_PROOF, mount_receipt
from probes.formal_delivery import verify_probes, verify_retests
from probes.formal_migration_check import world
from probes.formal_progress import report
from representative import EVIDENCE, ROOT, check_source, read
from representative_guard import events
import representative_stages as stages
import representative_transition as transition
import representative_motion_recovery as motion


def repairs(db, priority, pending, unbound, directory, out=None):
    rows = ReadLedger._positions(db, BATCH)
    links = dict(db.execute('SELECT slot,original FROM retests'))
    for r in rows:
        if r['kind'] == 'retest':
            r['retest_of'] = links[r['slot']]
    reviewed = {r['original']:dict(retry=r['retry'], review=json.loads(r['review']))
                for r in db.execute('SELECT * FROM formal_repairs')}
    unresolved = verify_retests(rows, reviewed)['unresolved_stops']
    target = Ledger._repair_target(db, BATCH)
    if target is None:
        require(not unresolved and priority==(pending or unbound)[0], '未处理的停派或位置不符')
        return
    require(target==priority and target in pending and unresolved==[links[target]],
            '未决补测须唯一且优先')
    parent = links[target]
    from representative_interruption import SLOTS
    if parent in SLOTS:
        interrupted=SLOTS[parent]
        interrupted.stopped(db)
        job,=[r for r in rows if r['slot']==target]
        require(job['kind']=='retest' and job['rep']==interrupted.NUMBER and job['retest_of']==parent
                and target==interrupted.RETRY and reviewed[parent]['review']==interrupted.verified(check_fix=True)
                and reviewed[parent]['retry']==target,'待补测的中断原件或修复记录不符')
        return parent
    path=directory/f'position-{parent}.json'
    if out is not None and not path.exists():
        path=out/'verified'/path.name
    proof=read(path)
    safety = read(directory/f'safety-{parent}.json')
    receipt = reviewed[parent]
    require(parent>=104 and target>4107 and receipt['retry']==target and proof['slot']==parent
            and safety['token']==proof['original'] and safety['frames']==proof['frame_count']
            and safety['entry']['slot']==parent and safety['entry']['archive']==proof['archive_sha256']
            and safety['entry']['result']==proof['result_sha256']
            and not safety['unresolved'] and not safety['violations'], '待复测的安全凭证不符')
    verify_probes(receipt['review'], proof)
    return parent


def original_tables(prior, current, migration=None):
    for table, order in [('formal_prior_bindings','token'), ('formal_mount','batch'), ('attempts','id'),
                         ('batches','id'), ('configs','id'), ('conditions','cid'), ('slots','slot'),
                         ('retests','slot'), ('formal_repairs','retry')]:
        if table=='formal_prior_bindings' and migration is not None:
            transition.verify_history(prior,current,migration)
            continue
        sql = f'SELECT * FROM {table} ORDER BY {order}'
        require(current.execute(sql).fetchall()==prior.execute(sql).fetchall(), '交接台账变化 '+table)
    require(current.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            and not current.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(), '台账或未决尝试')


def scenes(prior, current, rows, candidates, log, migration=None, extra=()):
    needed = {r[0] for r in prior.execute("SELECT DISTINCT cid FROM slots WHERE json_extract(result,'$.executed')=1")}
    frozen = {r['cid']:json.loads(r['data']) for r in prior.execute('SELECT * FROM formal_scenes')}
    reopened = [e['entry'] for e in log if e['event']=='原场景重开']
    by_id = {digest(r):r for r in rows}
    require(len(reopened)==len(needed) and {k['frozen_cid'] for k in reopened}==needed
            and {r[0] for r in current.execute('SELECT cid FROM formal_scenes')}==needed, '重开范围')
    for entry in reopened:
        k = entry['frozen_cid']
        require(entry==formal.bound(current,BATCH,k), '重开记录与实际登记不一致')
        if migration is None:
            require(frozen[k]==entry, '历史场景变化')
        else:
            transition.expect(migration,k,frozen[k],entry)
    special = [e['entry'] for e in log if e['event']=='专项重开']
    require(sorted(e['frozen_cid'] for e in special)==sorted(extra) and not set(extra).intersection(needed)
            and len({e['scene_id'] for e in special+reopened})==len(special)+len(reopened),
            '专项场景重开缺失、多余或重复使用历史场景')
    require(all(e['entry'] in reopened for e in log if e['event']=='重开核验'), '额外重开场景')
    narrower = {digest(r) for r in rows if r['clause']=='Q19.4' and r['params']['road_m']!=6
                and formal_scene.eligible(r,candidates)}
    for name, expected in [('缩窄场地重开',narrower), ('禁借场地重开',{formal_stop.CID})]:
        actual = [e['entry']['frozen_cid'] for e in log if e['event']==name]
        require(set(actual)==expected-needed and len(actual)==len(set(actual)), name+'不符')
    for e in log:
        if 'entry' in e:
            formal.check_binding(by_id[e['entry']['frozen_cid']],e['entry'],candidates)
    return needed


def verify(out, source, checkpoint, priority):
    require(__debug__ and Path.cwd()==ROOT.parent, '须从工程根目录以完整检查模式复核')
    check_source(source,checkpoint)
    state, last = [folder/'S/runs/tad-sim' for folder in (out,source)]
    ledger = ReadLedger(state)
    require(out!=source and not any((out/k).exists() for k in ('pause','dispatch','after.json'))
            and read(out/'before.json')==read(source/'after.json')
            and read(state/'prior-archives.json')==[str(last),*read(last/'prior-archives.json')]
            and ledger.path.stat().st_nlink==1 and ledger.path.resolve()==ledger.path, '台账恢复或工作状态')
    log = events(out)
    counts = Counter(e['event'] for e in log)
    require(all(counts[k]==1 for k in ('预检通过','复核准入','逐项预检','准入来源已核对'))
            and not any(counts[k] for k in ('停派','开始','异常','暂停','拒控留档','断点监视复核'))
            and next(e for e in log if e['event']=='准入来源已核对')['evidence']==BOOT, '预检事件')
    ready, = [e for e in log if e['event']=='预检通过']
    ticket = read(out/'prepare')
    version = formal.implementation()
    require(ready['batch']==BATCH and ready['scope']==APPROVAL and ready['plan']==checkpoint['plan']
            and read(state/'precheck.json')==read(last/'precheck.json')==inspect(state)
            and ticket['preview_only'] is False and ticket['implementation']==version==formal.implementation(out/'S'),
            '正式条件或执行版本')
    files = world(out/'S')
    require(files==world(ROOT) and len(files[1])==47 and
            ticket['environments']==transition.environments(out/'S')[0], '环境变化')
    migration = None
    if checkpoint['implementation'] != version:
        migration = transition.read_proof(state)
        require(ticket['transition']==digest(migration) and
                migration==transition.describe(source, checkpoint, ROOT), '未逐份复核切段迁移')
    else:
        require(ticket['transition'] is None and not (state/transition.NAME).exists()
                and files==world(source/'S') and formal.implementation(source/'S')==version,
                '非切段的历史来源或环境变化')
    proof = mount_receipt(ROOT.parent)
    require(digest(proof)==MOUNT_PROOF, '挂载变化')
    formal_gate.check_stamp(state,BOOT)
    plan = json.loads(gzip.decompress((state/'formal-source.gz').read_bytes()))
    rows, candidates, _, rules = formal.approved(state)
    require(ready['version']==rules['version'] and ready['first']==rows[0]['id'], '准入版本')
    catalog = Catalog(state,ROOT)
    require(list(catalog.interruptions.values())==checkpoint.get('interruptions',[])
            and len(catalog.entries)==len(checkpoint['records'])==len(list((out/'verified').glob('replay-*.json'))),
            '回放数量')
    for r in checkpoint['records']:
        v = catalog.entries[r['token']]
        require(v['manifest']==r['manifest_sha256'] and v['origin']==r['source'] and v['slot']==r['slot']
                and v['result']==r['result_digest'] and v['archive']==r['archive_digest'], '历史锁定原件')
    with ReadLedger(last).transaction() as prior, ledger.transaction() as current:
        with motion.expected(prior,source) as expected:
            original_tables(expected,current,migration)
        meta, = current.execute('SELECT * FROM batches')
        require(meta['id']==BATCH and meta['config']==checkpoint['plan'] and
                json.loads(meta['rules'])==dict(rules,scope=APPROVAL,plan=meta['config'],evidence=BOOT)
                and json.loads(current.execute('SELECT receipt FROM formal_mount').fetchone()[0])==proof,
                '批次或挂载凭证')
        ledger_positions(current,plan['slots'],BATCH)
        formal.check_plan(state,Ledger._read(current,meta['config']))
        gaps = formal_gaps.reconcile(current,read(EVIDENCE/'confirmed-gaps.json'))
        gaps.update(formal_gaps.reconcile(current,read(EVIDENCE/'direction-gaps.json')))
        require(len(gaps)==252 and gaps=={n:json.loads(r) for n,r in current.execute(
            "SELECT slot,result FROM slots WHERE json_extract(result,'$.executed')=0")}, '能力缺口')
        checked = stages.schedule(current,rows,candidates)
        stages.compare(checked,ticket)
        extra = checked['reopen'] if checked['stage_index'] else []
        needed = scenes(prior,current,rows,candidates,log,migration,extra)
        pending, unbound = [], []
        for n, cid in current.execute('SELECT slot,cid FROM slots WHERE result IS NULL ORDER BY slot'):
            (pending if cid in needed else unbound).append(n)
        parent = repairs(current, priority, pending, unbound, EVIDENCE, out)
    status = report(out)
    require(not status['active'] and status['free_GiB']>=51 and
            status['original']==dict(checkpoint['original'],bound=len(needed)*3), '原始数量或占用')
    return dict(repair_from=parent, priority=priority, old=len(catalog.entries), reopened=len(needed),
                environment=files[0], files=len(files[1]), pending=pending, unbound=unbound[:1],
                transition=ticket['transition'], detached=len(extra), stage_index=ticket['stage_index'],
                waiting_for_integration=checked['waiting_for_integration'])
