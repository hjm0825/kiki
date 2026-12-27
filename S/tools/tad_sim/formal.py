"""Q28 正式计划。先建全量台账，每段只调度另行重开核验的真实场景。"""
import gzip
from functools import lru_cache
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


@lru_cache(maxsize=2048)
def _code_digest(path,stamp):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def implementation(base=None):
    """同时覆盖实际场景、世界、接入和复核依赖。控制器及独立监测文件另由派车票据锁定。"""
    root=Path(__file__).resolve().parents[2] if base is None else base
    code=root/'tools/tad_sim'
    probes=code/'probes'
    paths={}
    for directory in (code,probes,root/'adapter',root/'maps'):
        for file in sorted(directory.glob('*.py')):
            if file.name.startswith('test_') or directory==probes and file.name.startswith('representative_'):
                continue
            require(file.is_file() and file.resolve(strict=True)==file,'未锁定的执行文件 '+str(file))
            st=file.stat()
            paths[file]=_code_digest(file,(st.st_dev,st.st_ino,st.st_size,st.st_ctime_ns,st.st_mtime_ns))
    require(code/'representative_evidence.py' in paths and probes/'formal_server.py' in paths
            and root/'adapter/tad_ros_runtime.py' in paths and root/'maps/pilot_yard.py' in paths,
            '执行文件集合不全')
    return digest({str(f.relative_to(root)):v for f,v in paths.items()})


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
    require(formal_scene.representative_eligible(row,candidates),'该条件没有已核对的执行场景')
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


# 位置 21 关闭后逐项复算。只接受已执行六个场景对应的新环境，见 log-migration.json。
_LOG_CHECKED={
    '080394b8189a783b02be11aae793dd85bbdd6b1973d1b064c7347424f514a972':
    'f71155fb42b59817fea1c3196f0ca56c2f1a40a48d94572b105e25cec7c98829',
    '2c8916bccecd5b537a33118bd4eef2bcb5f2e4cf3abba993a3a7050517fa2be9':
    '1b23c12fc0134ca0c78c2eb234edfe7b96ae3a7ced3a7bdd9102973b4d637425',
    '3937f3ed3890b6cf3ec3ae3cf89aadc93fd6cef70cda87d50fe18b371fa71a10':
    '32244649d43af6c7bcac01939d73267e73c4005a025ad3f3c31af0dbd1c9d10d',
    '457e82e7c4d00e4cdfb5dfb6a35d418f351f525a3d537449440659dae1da9465':
    '0546eb86d43a899c937bb7e36c43892f2643fc540bbe8853c5928733e3768f27',
    '6968c2d1da25437e94b79b2d59326c1e3f5934d60aa1270f423693a6a98f533f':
    '27dd77997d07744059448fe6c5b6e22b19a1d253714cc6bef7c04c4da64b374d',
    'd01d64e734501feef574b961003864322fc4dffcd31953039076e349266f9f54':
    '82b25076474c92b23bcec01c54efed5a3204c85945415b9d405a3e0c7db0a346',
}


def continued(prior,entry):
    target=dict(prior,implementation=implementation())
    if prior['checked']!=entry['checked']:
        if len(prior['checked'])!=1:
            return False
        for step in (_ASYNC_CHECKED,_EVENT_CHECKED,_LOG_CHECKED):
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
            from representative_transition import NAME,migrate
            if (state/NAME).exists():
                migrate(db,state,key,prior,entry)
                require(bound(db,*key)==entry,'切段后场景未完整登记')
                return
            allowed={
                'f7fd6a740dec6a76d8ec739dd3a9bf251ba2fd621d5dd3cb9f6f765b93d9a144',
                '2b8ef471792fb98ca4bf731a8fff57caf3458eb6e2c169a0d06545270ee157f5',
                'b3abf6fc9a959bdfd3e164fc09a81ff2f040070a82141aa878debe721b5361ec',
                '954d88474d69fed0220b4e9f2c0b622a33234fe6660c52b6f1825b93029ef3d0',
                '753fb9f386466c366fa2e18dcafaa6276926e5787eb2d153da54a3f10c620d6d',
                '7553f26c77e43b58b8f446508ad709c42dfc946b3f2f71cda5a87b74961fee7c',
                '56a4ecdbb464ef348b85275309180a6f089b4b7bc58bfde0b69a2a6d5e5d11bc',
                # 4046 断点两组，换挂载后只更新调度实现，原有 20 份清单逐一核对。
                '424b5341a91ac02fd293894e4cf3d7909aec0303ac99e2095b56c5ece0c83a94',
                'b625169210ae4a1907e2520b6193b918f009f235cde6a106cf7047295b2e2ac2',
                # 4045 诊断收尾。禁借组使用单独业务图，原两组的地图和 checked 不变。
                'fd52d3aff96265af03fefb20cbc478ff75cb80b34e3b10bb15c8c31c976efeb9',
                '62438a69fe37b0bcb7664d0c4033d5b944ee8c7b76084a77b886b606c9f10226',
                # 位置 10 独立核查续租时，三个已执行场景及所有旧档仍按原绑定核验。
                '12a8597657f8a63702ab913eea265e416e027f145eac88919f0a414430228a30',
                '120deeb0cd0bae29f0520972e63c6bc42cf4657c0b3696ebb900c3595ccf2c66',
                '4245900b6ec344f69d83df8ead260deaa2c5ec7a933cf3a4bfc7e021d9a1600b',
                # 4058 断点逐一核对 41 份实录。实况改为随帧发布，场景、环境、控制时限不变。
                '0b012cdf064ec61c165398d2fe2b0c38a9f5dec74b9f6014fd7acb5d8ea2faef',
                '2e8bdd2cee41b0be4188a1f4dd27893b206c3d8babd6d5824e1a6b52d458b939',
                '9a16f55ae3ed1b1fe5de98f35dd00d166fb98d062261f64637c3511891bcc679',
                # 规划日志读取改版前逐项核对的六份旧场景绑定。
                '2a25cdd3f535f071a59fa76d0f04d0d35814ab2f7eeba301b94d45c20c759b08',
                '6943e49d16f99e20da5c86ecd8ffd9f46ba79c289312ce0ae4beb8ef7e3bbecd',
                '8035004c915af88ef5e6878666ed8951d380c00aa07600ea26d922f69ed4918b',
                '978a66e7aa23887c20009039fa6f1f8cf2e216af9c47a2a2c7d0d4971db4c7f9',
                'aadb39197838ea38818e91123f138ccc8e878b1b2851be56d0078de0ccd1b6ad',
                'af9149a62e70935348fd5d6d0922c2573517e28d927cf7a8442f34e4b9391aee'}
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
    if row['category'] not in ('S01','S02'):
        from representative_stages import authorization
        authorization(state,row,active,entry)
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
