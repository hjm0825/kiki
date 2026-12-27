"""关闭后复核 Q28-R1 第三段时限迁移。只读两份关闭库和历史清单，不解包实录，不签发迁移。"""
import argparse
from collections import Counter
from contextlib import closing
import json
import re
import sqlite3

import audit_capture
import audit_native
import wait_retry_4255 as retry_wait
import wait_boundary_4252 as boundary
import wait_order_3801 as order_wait
import wait_retry_4265 as order_retry
import wait_retry_4259 as terminal_gap
from review_index import HERE, EVIDENCE, RUNS, check, digest, read, sha, source_directory, unique


CODE = 'tools/tad_sim/'
STATE = 'S/runs/tad-sim'
REQUIRED = {CODE + k for k in ('representative_guard.py', 'representative_budget.py',
            'representative_transition.py', 'probes/representative_run.py', 'probes/representative_server.py',
            'representative_wait_recovery.py', 'probes/representative_recover_wait.py',
            'probes/formal_audit.py', 'probes/formal_delivery.py')}
NEW = {CODE + 'probes/representative_wait_missing.py'}
DESKTOP = {CODE + k for k in ('probes/formal_replay.py', 'desktop/batches.js', 'desktop/verify.mjs')}
RETRY_NEW = {CODE + 'representative_capacity_recovery.py'}
RETRY_FILES = {'adapter/tad_ros_runtime.py'} | {CODE + k for k in (
    'representative_budget.py', 'representative_wait_recovery.py', 'representative_transition.py',
    'probes/formal_delivery.py', 'probes/representative_recover_wait.py',
    'probes/representative_wait_missing.py', 'probes/representative_run.py')}
UNREAD_FILES = {'adapter/tad_ros_runtime.py'} | {CODE + k for k in (
    'representative_business_findings.py',
    'representative_wait_recovery.py', 'representative_transition.py', 'probes/formal_delivery.py',
    'probes/representative_recover_wait.py', 'probes/representative_wait_missing.py')}


ORDER_FILES = {'adapter/tad_ros_runtime.py'} | {CODE + k for k in (
    'representative_budget.py', 'representative_wait_recovery.py', 'representative_transition.py',
    'probes/formal_delivery.py', 'probes/representative_recover_wait.py', 'probes/representative_wait_missing.py')}


VALIDATION_FILES = ORDER_FILES - {CODE + 'representative_budget.py'}
LISTENER_FILES = ORDER_FILES | {'adapter/recording.py', CODE+'representative_capacity_recovery.py',
                                CODE+'probes/representative_run.py'}


SHARED_SOURCE='s-q11-v66j_8rv'
SHARED_FILES={'adapter/tad_ros_runtime.py'} | {CODE+k for k in (
    'desktop/batches.js','desktop/verify.mjs','formal_incident.py','formal_reports.py','probes/formal_delivery.py',
    'probes/representative_run.py','probes/representative_verify.py','representative_budget.py',
    'representative_interruption.py','representative_lp_dual.py','representative_lp_identity.py',
    'representative_lp_receipt.py','representative_lp_restart.py','representative_transition.py')}
SHARED_RUNTIME=['dca31d2b02f3a09f5313feaffbf209c926438e250d4ba707b236a6650bf122a4',
                '1b3285ad54fafb7d594ea9155ccc7dc7848d794053b388bac1b474d5b875d8da']
IDENTITY_SOURCE='s-q11-ociw3bey'
IDENTITY_NEW={CODE+'representative_lp_identity.py'}
IDENTITY_FILES={CODE+k for k in (
    'desktop/verify.mjs','formal_archive.py','formal_incident.py','formal_reports.py',
    'probes/formal_delivery.py','probes/representative_run.py','probes/representative_verify.py',
    'probes/representative_writer.py','representative_budget.py','representative_coverage.py',
    'representative_interruption.py','representative_lp_dual.py','representative_lp_receipt.py',
    'representative_lp_restart.py','representative_motion_recovery.py','representative_transition.py')}
LP_SOURCE='s-q11-_0him4ke'
LP_NEW={CODE+k for k in ('representative_interruption.py','representative_lp_dual.py')}
LP_FILES={CODE+k for k in (
    'desktop/batches.js','desktop/verify.mjs','formal_archive.py','formal_incident.py','formal_reports.py','probes/formal_checkpoint.py',
    'probes/formal_delivery.py','probes/representative_run.py','probes/representative_verify.py',
    'probes/representative_writer.py','representative.py','representative_budget.py','representative_coverage.py',
    'representative_lp_receipt.py','representative_lp_restart.py','representative_motion_recovery.py',
    'representative_transition.py')}


def changes(before, after, *, source=audit_capture.missing.SOURCE):
    """每次迁移分别核对，不能拼接或互换允许的文件。"""
    scopes = {SHARED_SOURCE:(set(),SHARED_FILES),IDENTITY_SOURCE:(IDENTITY_NEW,IDENTITY_FILES),LP_SOURCE:(LP_NEW,LP_FILES),audit_capture.missing.SOURCE:(NEW, REQUIRED | DESKTOP), retry_wait.SOURCE:(RETRY_NEW, RETRY_FILES),
              boundary.SOURCE:(set(), UNREAD_FILES), order_wait.SOURCE:(set(), ORDER_FILES),
              order_retry.SOURCE:(set(), VALIDATION_FILES), terminal_gap.SOURCE:(set(), LISTENER_FILES)}
    check(source in scopes, '未核实的迁移来源')
    new, modified = scopes[source]
    check(after.keys() - before.keys() == new and before.keys() <= after.keys(), '执行文件增删与清单不同')
    delta = {k:[before.get(k), after[k]] for k in sorted(after) if before.get(k) != after[k]}
    expected = modified | new
    check(delta.keys() == expected,
          f'迁移文件缺失或出现其他执行变更 {sorted(expected - delta.keys())} {sorted(delta.keys() - expected)}')
    return delta


def files(root, ticket):
    from representative_guard import SCRIPTS
    from release_store import digest_file

    code = root/CODE
    probes = code/'probes'
    keys = {}
    implementation = {}
    for parent in (code, probes, root/'adapter', root/'maps', code/'desktop'):
        for p in sorted(parent.iterdir()):
            if p.name.startswith('test_') or not p.is_file():
                continue
            if parent != code/'desktop' and p.suffix != '.py' and p.name != 'frozen_modules.json':
                continue
            check(p.resolve(strict=True) == p, f'部署文件不是本副本原件 {p}')
            name = str(p.relative_to(root))
            keys[name] = digest_file(p)
            if (parent != code/'desktop' and p.suffix == '.py'
                    and not (parent == probes and p.name.startswith('representative_'))):
                implementation[name] = keys[name]
    revision = {k:keys[CODE + k] for k in SCRIPTS}
    check(digest(implementation) == ticket['implementation'] and digest(revision) == ticket['revision'],
          f'{root.parent.name} 执行版本或调度器摘要不符')
    for kind, expected in ticket['support'].items():
        check(keys[CODE + f'probes/representative_{kind}.py'] == expected, '旁路监测程序不符')
    check(keys[CODE + 'probes/representative_writer.py'] == ticket['writer_review'], '写盘复核程序不符')
    return keys


def modules(folder):
    from release_store import identity, verify

    result = {}
    for name, version in (('P1_Planning','P1.0.0'), ('C1_Control','C1.0.0')):
        info = identity(verify(folder/STATE/'modules', name))
        check(info['frozen'] and info['version'] == version, f'{folder.name} 冻结模块身份不符')
        result[info['role']] = info
    check(set(result) == {'planning', 'control'}, '实装模块角色缺失')
    return result


def read_ledger(folder, ck):
    """只读已退出并经摘要核实的库。单独重建位置、尝试、运行号、历史绑定四者的对应。"""
    from representative import check_source
    check_source(folder, ck)
    path = folder/STATE/'batches.sqlite'
    check(path.resolve(strict=True) == path and path.stat().st_nlink == 1
          and not any(path.with_name(path.name + s).exists() for s in ('-wal','-journal')),
          '关闭库有别名或未提交事务')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        scenes, history, actual = {}, {}, {}
        for batch, cid, raw, seal in db.execute('SELECT batch,cid,data,seal FROM formal_scenes'):
            scene = json.loads(raw)
            check(batch == ck['batch'] and scene['frozen_cid'] == cid and cid not in scenes and
                  seal == digest(scene) and scene['implementation'] == ck['implementation']
                  and ck['bindings'][cid] == dict(seal=seal, implementation=ck['implementation']),
                  '实际场景封印或版本与关闭点不符')
            scenes[cid] = scene
        check(scenes.keys() == ck['bindings'].keys(), '场景绑定遗漏')
        for token, raw, seal in db.execute('SELECT token,data,seal FROM formal_prior_bindings'):
            item = json.loads(raw)
            check(digest(item) == seal and token not in history, '历史绑定摘要不符')
            history[token] = item
        rows = db.execute("""SELECT s.slot,s.kind,s.cid,a.id,s.result
                FROM slots s JOIN attempts a ON s.slot=a.slot AND s.result=a.result
                WHERE s.batch=? AND json_extract(s.result,'$.executed')=1""", (ck['batch'],))
        by_token = unique(ck['records']+ck.get('interruptions',[]), 'token')
        for n, kind, cid, token, raw in rows:
            r = by_token[token]
            result = json.loads(raw)
            from representative_interruption import SLOTS
            if n in SLOTS:
                inc=SLOTS[n]
                inc.check_result(result)
                check(r==inc.marker() and kind==inc.KIND and cid==inc.CID and token not in actual and cid in scenes,'中断迁移原件不符')
                actual[token]=cid
                continue
            check(token not in actual and r['slot'] == n and r['kind'] == kind and cid in scenes
                  and result['run_id'] == token and result['condition'] == cid and result['locked'] is True
                  and result['audit'] == 'verified' and digest(result) == r['result_digest'],
                  f'{n} 已执行尝试与关闭清单不符')
            actual[token] = cid
    check(actual.keys() == by_token.keys() and history.keys() <= actual.keys(), '历史运行号缺失或游离绑定')
    return scenes, history, actual


def bindings(prior, current, proof, old, new, reopened):
    """正常新增车次和首车前停派共用此核对。以前迁移过的场景保留当次原始封印。"""
    scenes, saved, registered = old
    targets, carried, now = new
    moves = proof['scenes']
    ordered=prior['records']+prior.get('interruptions',[])
    from representative_interruption import THIRD
    appended=[]
    if current.get('source')==THIRD.SOURCE:
        check(prior['source']==THIRD.PREVIOUS and current['records']==prior['records']
              and set(now)-set(registered)=={THIRD.TOKEN} and now[THIRD.TOKEN]==THIRD.CID,
              '补测中断错误地纳入前序迁移或原账变化')
        appended=[THIRD.marker()]
    check(prior.get('interruptions',[])==proof.get('interruptions',[]) and
          prior.get('interruptions',[])+appended==current.get('interruptions',[]),
          '迁移未完整保留中断清单')
    ids = unique(ordered, 'token')
    check(moves.keys() == scenes.keys() == reopened.keys() == set(registered.values())
          and ids.keys() == registered.keys() == carried.keys()
          and len(ids) == proof['count'] and saved.keys() <= ids.keys(), '迁移场景、历史运行号或绑定数量不符')
    group_tokens = {}
    for token, cid in registered.items():
        check(now.get(token) == cid, '历史运行号对应的冻结条件改变')
        original = saved.get(token, scenes[cid])
        check(original == carried[token] and original['frozen_cid'] == cid
              and dict(original, implementation=scenes[cid]['implementation'],
                       checked=scenes[cid]['checked']) == scenes[cid], f'{token} 历史参数或场景漂移')
        group_tokens.setdefault(cid, {})[token] = digest(original)
    summary = {}
    runtime_change = prior.get('source') in (retry_wait.SOURCE, boundary.SOURCE, order_wait.SOURCE,
                                              order_retry.SOURCE, terminal_gap.SOURCE, SHARED_SOURCE)
    for cid, scene in scenes.items():
        move = moves[cid]
        check(scene['implementation'] == prior['implementation'] and move['seal'] == digest(scene)
              and move['before'] == scene['checked'] and len(move['before']) == len(move['after']) == 1
              and (move['before'] != move['after']) == runtime_change
              and move['records'] == group_tokens[cid] and targets[cid] == reopened[cid]
              and targets[cid] == dict(scene, implementation=current['implementation'], checked=move['after']),
              f'{cid} 重开、旧参数、环境或历史运行号错配')
        summary[cid] = dict(scene=scene['scene_id'], before=move['seal'], after=digest(targets[cid]),
                            checked=move['after'][0], runs=len(group_tokens[cid]))
    rows = [[r['slot'], r['token'], r['manifest_sha256'], digest(carried[r['token']]),
             targets[registered[r['token']]]['checked'][0]] for r in ordered]
    check(digest(rows) == proof['records_sha256'], '逐份历史运行号、位置、原件或封印摘要不符')
    return summary


def manifests(prior, old, installed, environment, target_environment, reopened):
    from formal_scene import VALUES
    from representative_transition import check_record

    scenes, saved, registered = old
    result = []
    for r in prior['records']+prior.get('interruptions',[]):
        token = r['token']
        check(re.fullmatch('[a-f0-9]{32}', token), '无效历史运行号')
        cid = registered[token]
        entry = scenes[cid]
        origin = saved.get(token, entry)
        path = source_directory(r['source'])/STATE/'runs'/token/'manifest.json'
        check(path.resolve(strict=True) == path, '历史录制清单路径错配')
        raw = path.read_bytes()
        check(sha(raw) == r['manifest_sha256'], f'{token} 历史录制清单变化')
        manifest = json.loads(raw)
        checked = check_record(r, manifest, entry, origin, environment, target_environment,
                               interrupted=r in prior.get('interruptions',[]))
        check([checked] == reopened[cid]['checked'], f'{token} 以迁移环境复算的场景封印不同')
        for role, module in installed.items():
            bound = manifest['binding'][role]
            check(bound['identity'] == module and bound['overrides'] == {} and
                  digest(bound['values']) == VALUES[role], f'{token} 实载模块或参数变化')
        result.append(dict(slot=r['slot'], token=token, kind=r['kind'], source=r['source'], cid=cid,
                           original_seal=digest(origin), manifest_sha256=r['manifest_sha256']))
    return result


def time_receipt(ticket, prior, current, capture, summary, chain):
    from stage_review import check_time

    a, b = prior['representative'], current['representative']
    start, = [i for i, item in enumerate(chain) if item['hash'] == ticket['budget']]
    end, = [i for i, item in enumerate(chain) if item['hash'] == b['budget']]
    closures = {(r['data']['source'], r['hash'], r['data']['used_ns'])
                for r in chain[:start] if r['data']['point'] == '收尾'}
    check(start < end and (prior['source'], a['budget'], a['used_ns']) in closures
          and chain[start]['data']['point'] == '副本前' and chain[start]['data']['source'] == prior['source']
          and chain[end]['data']['point'] == '收尾' and chain[end]['data']['source'] == current['source']
          and a['used_ns'] == ticket['used_ns'] == chain[start]['data']['used_ns']
          and b['used_ns'] == summary['used_ns'] == chain[end]['data']['used_ns'] == capture['used_ns'],
          '副本前或收尾预算与两份关闭点不符')
    cars = capture['cars']+capture.get('interruptions',[])
    check(check_time(ticket, cars, summary, closures) == 28, '新票据未使用限定追加授权')
    receipts = [i['data'] for i in chain[start:end+1]]
    check(all(entry['time_approval'] == digest(ticket['time_extension']) and
              entry['time_limit_ns'] == 28*3_600_000_000_000 and entry['limit'] == 200*2**30
              for entry in receipts), '预算行未沿用时限或空间上限')
    before = [row for row in receipts if row['point'] == '派发前']
    check(len(before) - len(cars) in (0,1), '派发前预算次数不符')
    used = a['used_ns']
    for row, car in zip(before, cars):
        check(row['slot'] == car['slot'] and row['used_ns'] == used, '派发预算未沿用此前所有车次实耗')
        used += car['elapsed_ns']
    if len(before) > len(cars):
        check(before[-1]['used_ns'] == used, '末次未发车预算未沿用实耗')
    report = dict(limit_h=28, before_ns=a['used_ns'], after_ns=used, ticket_head=ticket['budget'],
                  previous_head=a['budget'], closed_head=b['budget'], approval=summary['time_approval'])
    if current['source'] == retry_wait.SOURCE:
        report['forecast_340'] = retry_wait.check_budget(ticket, current, capture, summary, chain[start:end+1])
    if current['source'] == boundary.SOURCE:
        boundary.check_budget(ticket, current, capture, summary, chain[start:end+1])
    if current['source'] == order_wait.SOURCE:
        order_wait.check_budget(ticket, current, capture, summary, chain[start:end+1])
    if current['source'] == order_retry.SOURCE:
        order_retry.check_budget(ticket, current, capture, summary, chain[start:end+1])
    if prior['source'] == order_retry.SOURCE:
        order_retry.validation_budget(ticket, current, capture, summary, chain[start:end+1])
        report['validation'] = capture['validation']
    if prior['source'] == terminal_gap.SOURCE:
        terminal_gap.validation_budget(ticket, current, capture, summary, chain[start:end+1])
        report['validation'] = capture['validation']
    check(used==b['used_ns'],'未按迁移后全部真实发车计量')
    return report


def inspect(target):
    from representative_transition import environments, require_pinned
    from representative_budget import history
    from stage_review import keep_records

    out = source_directory(target)
    current = read(EVIDENCE/f'checkpoint-R1-{target}.json')
    prior = read(EVIDENCE/f"checkpoint-R1-{current['previous']}.json")
    source = source_directory(prior['source'])
    a, b = [read(path/'prepare') for path in (source, out)]
    deployment = read(out/'deployment.json')
    check(source.name == current['previous'] == b['source'] and out.name == current['source'] == b['out']
          and b == read(out/'dispatch') == deployment['ticket'] and deployment['verified'] == len(prior['records'])
          and a['stage_index'] == b['stage_index'] == 2 and b.get('time_extension')
          and all(a[k] == b[k] for k in ('selection','scope','blocked','approval'))
          and ((b['support']==dict(a['support'],verify='029fed7487e9c985a763ebb203c5f66178efbd5840f8ba05152f36519ade0e69')
                and b['writer_review']==a['writer_review']=='a023f1fa6a5d2b6d51252a06bd705ddcb26ee5cd528fc244dc10c75b0bfacd00')
               if source.name==SHARED_SOURCE else
               (b['support']==dict(a['support'],verify='eba0f8017d2edc7ddc49c82a6a554494987c1d31f873920b6f5d385f206576bb')
                and b['writer_review']=='a023f1fa6a5d2b6d51252a06bd705ddcb26ee5cd528fc244dc10c75b0bfacd00')
               if source.name==IDENTITY_SOURCE else
               (b['support']==dict(a['support'],verify='43660e5c2a73001c864dfd10d18e1edc7df3508841192134104d2515b3b96bc0')
                and b['writer_review']=='022cbdda401c30be4caaf30d52604aa0e5768ab887f1d223e3e6970f19f666ea')
               if source.name==LP_SOURCE else (a['writer_review'],a['support'])==(b['writer_review'],b['support']))
          and all(prior[k] == current[k] for k in ('plan','batch','approval','admission'))
          and prior['implementation'] == a['implementation'] != b['implementation'] == current['implementation']
          and prior['representative']['ticket'] == digest(a) and current['representative']['ticket'] == digest(b),
          '旧来源、新部署、派车凭证或限定范围错配')
    proof = require_pinned(read(out/STATE/'representative-migration.json'))
    check(proof == read(EVIDENCE/f'migration-R1-{source.name}.json') and digest(proof) == b['transition']
          and proof['checkpoint'] == digest(prior) and proof['source'] == source.name
          and proof['previous'] == a['implementation'], '迁移底稿或原关闭点不符')
    old_env, env_files = environments(source/'S')
    new_env, target_files = environments(out/'S')
    check(old_env == a['environments'] == proof['old_environment'] and
          new_env == proof['new_environment'] == b['environments'] and env_files.keys() == target_files.keys()
          and proof['changed'] == {k:[v, target_files[k]] for k,v in env_files.items() if target_files[k] != v},
          '场景环境或模块文件漂移')
    delta = changes(files(source/'S', a), files(out/'S', b), source=source.name)
    if source.name == retry_wait.SOURCE:
        retry_wait.check_environment(out, b, prior, proof)
    elif source.name == boundary.SOURCE:
        boundary.check_environment(out, b, prior, proof)
    elif source.name == order_wait.SOURCE:
        order_wait.check_environment(out, b, prior, proof)
    elif source.name == order_retry.SOURCE:
        order_retry.check_environment(out, b, prior, proof)
    elif source.name == terminal_gap.SOURCE:
        terminal_gap.check_environment(out, b, prior, proof)
        check(delta['adapter/tad_ros_runtime.py']==terminal_gap.RUNTIME
              and delta['adapter/recording.py']==terminal_gap.RECORDING,
              '两路末帧监听文件与已确认版本错配')
    elif source.name==SHARED_SOURCE:
        check(delta['adapter/tad_ros_runtime.py']==SHARED_RUNTIME
              and proof['changed']=={'tad_ros_runtime.py':SHARED_RUNTIME} and old_env!=new_env,
              '同帧输出防护迁移环境与确认版本不符')
    else:
        check(not proof['changed'] and old_env == new_env, '4249 迁移不允许环境变化')
    installed = modules(source)
    check(installed == modules(out), '新旧副本实装模块不同')
    native = audit_native.inspect(target)
    check(native['old'] == len(prior['bindings']) >= 99 and native['selected'] == 28,
          '旧场景重开不全或第三段授权条件数有误')
    capture = audit_capture.capture(out, current, len(prior['records']), read(EVIDENCE/'checkpoint-103.json')['source'])
    keep_records(prior, current, capture['cars'])
    if source.name == retry_wait.SOURCE:
        retry_wait.check_successor(prior, current, b, capture['cars'])
    elif source.name == boundary.SOURCE:
        boundary.check_successor(prior, current, b, capture['cars'])
    elif source.name == order_wait.SOURCE:
        order_wait.check_successor(prior, current, b, capture['cars'])
    elif source.name == order_retry.SOURCE:
        order_retry.check_successor(prior, current, b, capture['cars'])
    elif source.name == terminal_gap.SOURCE:
        terminal_gap.check_successor(prior, current, b, capture['cars'])
    elif source.name in (LP_SOURCE,IDENTITY_SOURCE,SHARED_SOURCE):
        from representative_interruption import FIRST,SECOND,THIRD,CASES,check_list
        from release_store import digest_file
        inc=CASES[source.name]
        review=inc.verified()
        cases=check_list(prior,expected=True)
        if inc is SECOND:
            car,=capture['interruptions']
            check(out.name==THIRD.SOURCE and car['token']==THIRD.TOKEN and car['proof']==THIRD.PROOF
                  and car['elapsed_ns']==THIRD.ACTIVE_NS and not capture['cars'] and not capture['empty_window']
                  and (car['slot'],car['kind'],car['platform'],car['algorithm'])==(4276,'retest','执行中断','执行中断'),
                  '中断补测与前序迁移的实发身份错配')
        else:
            check(not capture.get('interruptions') and
                  [(c['slot'],c['kind'],c['platform']) for c in capture['cars']]==[(inc.RETRY,'retest','通过')],
                  '单车验证未完成')
        check(all(digest_file(out/f'S/tools/tad_sim/{k}.py')==v for k,v in review['fix'].items())
              and cases[-1]==inc and check_list(current,expected=True)==cases+([THIRD] if inc is SECOND else [])
              and (inc is FIRST or b['lp_release']==FIRST.require_vehicle_release(prior))
              and b['lp_retry']==b['next']==inc.RETRY and b['pause_after']==1
              and b['queue']==[inc.RETRY,*inc.REMAIN,*inc.DIAGNOSTICS]
              and current['repair_links']==prior['repair_links']+[dict(original=inc.SLOT,retry=inc.RETRY)]
              and bool(proof['changed'])==(inc is THIRD) and proof['complete']==inc.RECORDS and proof['count']==inc.RECORDS+inc.NUMBER,
              '中断后单车补测、关联、原部署或旧档变化')
    else:
        audit_capture.missing.check_successor(prior, current, b, capture['cars'])
    timing = time_receipt(b, prior, current, capture, read(out/'summary.json')['budget'],
                          history(RUNS/'Q28-R1-budget.jsonl', True))
    old = read_ledger(source, prior)
    new = read_ledger(out, current)
    events = [json.loads(line) for line in (out/'progress.jsonl').read_bytes().splitlines()]
    reopened = unique([e['entry'] for e in events if e['event'] == '原场景重开'], 'frozen_cid')
    scenes = bindings(prior, current, proof, old, new, reopened)
    records = manifests(prior, old, installed, old_env, new_env, reopened)
    return dict(source=target, previous=source.name, proof=digest(proof), ledger=current['sha256'][STATE+'/batches.sqlite'],
                previous_version=a['implementation'], version=b['implementation'], changes=delta,
                environment=new_env, environment_files=len(env_files), modules=installed, timing=timing,
                **({'previous_environment':old_env} if old_env != new_env else {}),
                scenes=scenes, records=[r for r in records if r['slot'] not in (3943,3945,4276)],
                **(dict(interruptions=prior['interruptions']) if prior.get('interruptions') else {}),
                added=dict(Counter(x['kind'] for x in capture['cars'])),
                **(dict(added_interruptions=capture['interruptions']) if capture.get('interruptions') else {}),
                signed_off=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', help='完成本次迁移且已关闭的新副本名')
    parser.add_argument('--save', action='store_true', help='首次写入独立复核报告，已有报告逐项比对')
    args = parser.parse_args()
    report = inspect(args.target)
    dest = HERE / ('migration-review-' + args.target + '.json')
    if dest.exists():
        check(read(dest) == report, '迁移复核与已有报告不一致')
    elif args.save:
        with dest.open('x', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write('\n')
    print(report['previous'], report['source'], len(report['scenes']), len(report['records']),
          report['added'], report['timing'], sorted(report['changes']))
