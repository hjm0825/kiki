"""Q28 正式计划。先建全量台账，每段只调度另行重开核验的真实场景。"""
import gzip
import hashlib
import json
from pathlib import Path
import shutil

from ego_config import INITIAL
from module_binding import digest
from campaign_gate import COUNTS, rule_issues
from pilot import PLAN, CHECKS

APPROVAL='6da29a8093aa3406260c9e2fe7746c64db66e97e6f6c9589ce3ffd40b91ce356'
GIB=2**30
BATCH='Q28-formal-'+APPROVAL[:16]


def require(ok, reason):
    if not ok:
        raise ValueError('正式采集核验失败 · '+reason)


def stage_files(state, repo):
    src=repo/'openspec/changes/adapt-s-for-p1-baseline/evidence'
    folder=state/'formal-evidence'
    folder.mkdir()
    shutil.copyfile(src/'conditions/plan.json.gz',state/'formal-source.gz')
    for key in ('scope-approval.json','scope-draft.json','preflight.json','README.md',
                'thresholds-approval.json','rules.json'):
        shutil.copyfile(src/'formal'/key,folder/key)
    return approved(state)


def implementation():
    root=Path(__file__).parent
    sources=['formal','formal_gate','formal_scene','formal_review','campaign','campaign_gate',
             'batch_runtime','campaign_metrics','campaign_results','control','module','map_scenes',
             'recording_storage','probes/formal_server','formal_incident','formal_precheck','probes/formal_stage',
             'formal_writer','formal_obstacle_review','formal_transition','formal_sweep','history','evidence_blocks','live_session','runtime_diagnostics']
    return digest({key:hashlib.sha256((root/(key+'.py')).read_bytes()).hexdigest() for key in sources})


def approved(state):
    folder=state/'formal-evidence'
    require((folder/'scope-approval.json').is_file(),'未提供正式范围审定')
    record=json.loads((folder/'scope-approval.json').read_bytes())
    require(digest(record)==APPROVAL and record.get('approved') is True,'范围批准版本')
    for key,expected in record['files'].items():
        require(hashlib.sha256((folder/key).read_bytes()).hexdigest()==expected,'审定材料变化 '+key)
    scope=json.loads((folder/'scope-draft.json').read_bytes())
    config=json.loads((folder/'preflight.json').read_bytes())
    rules=json.loads((folder/'rules.json').read_bytes())
    require(config['rules_digest']==digest(rules) and not rule_issues(rules['metrics']),'六维门限')
    raw=gzip.decompress((state/'formal-source.gz').read_bytes())
    require(scope['plan_sha256']==config['plan_sha256']==hashlib.sha256(raw).hexdigest()==PLAN,'冻结清单')
    plan=json.loads(raw)
    rows=plan['conditions']
    positions=plan['slots']
    require(len(rows)==sum(COUNTS.values()) and len(positions)==3*len(rows),'计划分母')
    candidates=set()
    covered=[]
    for group in scope['groups']:
        indexes=[i-1 for lo,hi in group['condition_ordinals'] for i in range(lo,hi+1)]
        cids=[positions[3*i]['cid'] for i in indexes]
        require(digest(cids)==group['cid_list_sha256'],'审定分组与计划不符')
        covered.extend(indexes)
        if '候选' in group['group']:
            candidates.update(cids)
    require(sorted(covered)==list(range(len(rows))) and len(candidates)==208,'范围重叠或缺项')
    return rows,candidates,config,rules


def options():
    return dict(name='Q28正式采集',by='category',selected=list(COUNTS),repeats=3,versions=[INITIAL])


def check_plan(state, plan):
    rows,candidates,cfg,rules=approved(state)
    require(digest(plan)==digest(dict(options=options(),conditions=rows,planned=4026,pairs=0,
                                      recording='locked')),'正式全量计划、条目或版本')
    return candidates,cfg,rules


def admit(state, plan):
    from formal_gate import review
    _,cfg,rules=check_plan(state,plan)
    proof=review(state)
    require(proof['platform']==CHECKS and proof['pilot']==cfg['pilot'] and proof['plan_sha256']==PLAN
            and proof['version']==rules['version'] and digest(proof['metrics'])==digest(rules['metrics']),
            '平台、27 组有效试跑或门限')
    return dict(rules,scope=APPROVAL,plan=digest(plan),evidence=proof['evidence'])


def check_binding(row,entry,candidates):
    import formal_scene
    require(digest(row) in candidates and formal_scene.implemented(row),'该条件没有已核对的执行场景')
    require(entry.get('implementation')==implementation(),'正式采集实现版本')
    require(entry['frozen_cid']==digest(row) and entry['id']==entry['scene_id']
            and entry['name']==formal_scene.name(row) and entry['bundle']==formal_scene.hashes(row)[0]
            and entry['seed']==row['seed'] and entry['sensor_seed']==row['sensor_seed']
            and len(entry['checked'])==1 and entry['scope']==APPROVAL,'场景与冻结条件错配')


# 仅这两个历史 checked 由 15 份原始快照复算。见 formal/async-migration.json。
# 这张单向表不允许重新计算任意场景的 checked 来绕过场地、版本或参数变化。
_ASYNC_CHECKED={
    '0bedb9ff52d91937b7fa120f8d162ba7040120c3d83a19677efbd70f5cbaffc2':
    '66a0fab188e847abd9170c03edf4eac56b93f91021c749c42c0b060df9cf8193',
    'f6e6d63ab7965e2dcb356d3e7cc754c0b7d1f11be654577641f9ea38352245de':
    'e090c5955506cf7dd1cfacf6f0510f9155a7e4cc3b003b7162f31839feada8e9',
}


# 两个后续变更只来自 event-migration.json 已复核的 19 次绑定。
_EVENT_CHECKED={
    '66a0fab188e847abd9170c03edf4eac56b93f91021c749c42c0b060df9cf8193':
    '6968c2d1da25437e94b79b2d59326c1e3f5934d60aa1270f423693a6a98f533f',
    'e090c5955506cf7dd1cfacf6f0510f9155a7e4cc3b003b7162f31839feada8e9':
    'd01d64e734501feef574b961003864322fc4dffcd31953039076e349266f9f54',
}


def continued(prior,entry):
    target=dict(prior,implementation=implementation())
    if prior['checked']!=entry['checked']:
        if len(prior['checked'])!=1:
            return False
        for step in (_ASYNC_CHECKED,_EVENT_CHECKED):
            key=target['checked'][0]
            if key in step:
                target['checked']=[step[key]]
            if target['checked']==entry['checked']:
                break
    return target==entry


def register(ledger,batch,row,entry):
    """实录保留当次绑定，严格限制已复算的场景迁移。"""
    state=ledger.path.parent
    _,candidates,_,_=approved(state)
    check_binding(row,entry,candidates)
    from ego_config import encode
    with ledger.transaction() as db:
        match=db.execute("""SELECT b.config FROM batches b JOIN conditions c ON b.config=c.config
            WHERE b.id=? AND b.stage='formal' AND c.cid=? AND c.data=?""",
            (batch,digest(row),encode(row))).fetchone()
        require(match and batch==BATCH,'正式批次与条件')
        key=(batch,digest(row))
        old=db.execute('SELECT data,seal FROM formal_scenes WHERE batch=? AND cid=?',key).fetchone()
        if old and old['data']!=encode(entry):
            # 历史绑定须已在部署凭证中核验，每个旧档继续检查当时的完整 seal。
            prior=bound(db,*key)
            allowed={
                'f7fd6a740dec6a76d8ec739dd3a9bf251ba2fd621d5dd3cb9f6f765b93d9a144',
                '2b8ef471792fb98ca4bf731a8fff57caf3458eb6e2c169a0d06545270ee157f5',
                'b3abf6fc9a959bdfd3e164fc09a81ff2f040070a82141aa878debe721b5361ec',
                '954d88474d69fed0220b4e9f2c0b622a33234fe6660c52b6f1825b93029ef3d0',
                '753fb9f386466c366fa2e18dcafaa6276926e5787eb2d153da54a3f10c620d6d',
                '7553f26c77e43b58b8f446508ad709c42dfc946b3f2f71cda5a87b74961fee7c',
                '56a4ecdbb464ef348b85275309180a6f089b4b7bc58bfde0b69a2a6d5e5d11bc'}
            require(old['seal'] in allowed and continued(prior,entry),
                    '已绑定的场景发生变化')
            past=db.execute('''SELECT a.id,a.result FROM attempts a JOIN slots s ON s.slot=a.slot
                WHERE s.batch=? AND s.cid=?''',key).fetchall()
            require(past and all(r['result'] for r in past),'未决运行不得迁移')
            seen=set()
            for previous in db.execute('SELECT token,data,seal FROM formal_prior_bindings'):
                saved=json.loads(previous['data'])
                require(digest(saved)==previous['seal'] and previous['seal'] in allowed,'迁移前的历史场景不符')
                if saved['frozen_cid']==key[1]:
                    require(continued(saved,entry),'往期实录场景有变化')
                    seen.add(previous['token'])
            db.executemany('INSERT INTO formal_prior_bindings VALUES(?,?,?)',
                           [(r['id'],old['data'],old['seal']) for r in past
                            if r['id'] not in seen and json.loads(r['result']).get('executed')])
            db.execute('UPDATE formal_scenes SET data=?,seal=? WHERE batch=? AND cid=?',
                       (encode(entry),digest(entry),*key))
        db.execute('INSERT OR IGNORE INTO formal_scenes VALUES(?,?,?,?)',
                   (*key,encode(entry),digest(entry)))
        require(db.execute('SELECT data FROM formal_scenes WHERE batch=? AND cid=?',key).fetchone()[0]
                ==encode(entry),'已绑定的场景发生变化')


def bound(db,batch,cid):
    item=db.execute('SELECT data,seal FROM formal_scenes WHERE batch=? AND cid=?',(batch,cid)).fetchone()
    require(item and digest(json.loads(item[0]))==item[1],'没有完整的正式场景绑定')
    return json.loads(item[0])


def verify_run(state,manifest):
    """准备和 SDK 重置分别反查未提交尝试。原始大档案在调度端检查。"""
    from campaign import Ledger
    from batch_runtime import reference
    import formal_scene
    require(manifest.get('mode')=='formal' and manifest.get('record') is True
            and manifest.get('recording')=='locked' and not manifest.get('baseline_id')
            and manifest['step_ms']==50 and not {'pilot','q18'} & manifest.keys(),'阶段与锁定')
    ledger=Ledger(state)
    with ledger.transaction() as db:
        active=db.execute("""SELECT s.*,b.config,b.rules,c.data FROM attempts a JOIN slots s ON s.slot=a.slot
            JOIN batches b ON b.id=s.batch JOIN conditions c ON b.config=c.config AND c.cid=s.cid
            WHERE a.id=? AND a.result IS NULL AND s.result IS NULL AND b.stage='formal' AND b.id=?""",
            (manifest['request_id'],BATCH)).fetchone()
        require(active is not None,'缺少正式活动尝试')
        plan=ledger._read(db,active['config'])
        entry=bound(db,BATCH,active['cid'])
    candidates,cfg,rules=check_plan(state,plan)
    stored=json.loads(active['rules'])
    require(stored.get('evidence') and stored==dict(rules,plan=active['config'],scope=APPROVAL,
            evidence=stored['evidence']),'准入依据已变化')
    from formal_gate import check_stamp
    check_stamp(state,stored['evidence'])
    row=json.loads(active['data'])
    require(digest(row)==active['cid'] and active['side']==0 and active['rep']>=1 and
            (active['kind']=='retest' or active['kind']=='diagnostic' and active['rep']<=7 or
             active['kind']=='original' and active['rep']<=3),'重复号与条件')
    check_binding(row,entry,candidates)
    ref=dict(reference(dict(active,versions=INITIAL)),scene_id=entry['id'],revision=entry['revision'],
             defaults_revision=entry['defaults_revision'])
    require(manifest.get('campaign')==ref,'执行身份与计划不符')
    raw=dict(manifest['snapshot'])
    if 'native_scene_digest' in raw:
        raw['scene_digest']=raw.pop('native_scene_digest')
    binding=manifest['binding']
    require(raw['scene_id']==entry['id'] and [digest([binding,raw])]==entry['checked'],'场景重开摘要')
    for role,values in cfg['modules'].items():
        require(all(digest(binding[role][k])==digest(v) for k,v in values.items()),'版本或原始参数')
    # 模拟环境代码已由试跑升级。每个正式场景另锁当前环境摘要。
    require(all(raw.get(k)==v for k,v in cfg['simulation'].items() if k!='environment_sha256'),
            '原生引擎、车型或资源')
    info=formal_scene.validate(raw,binding,row)
    return dict(info,scope=APPROVAL,plan=active['config'],admission=stored['evidence'],
                rules=stored['version'],scene_binding=digest(entry)),row
