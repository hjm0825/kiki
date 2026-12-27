"""Q28-R1 只读生成切段证明。一次迁移仅适用于一份已关闭的来源与两套指定环境。"""
import hashlib
import json
from pathlib import Path

from formal import BATCH,require,digest
from formal_archive import Catalog,ReadLedger
from formal_scene import BUNDLE
from probes.formal_migration_check import world
from release_store import digest_file


NAME='representative-migration.json'
# 关闭后逐份复算，锁定来源、旧绑定、执行文件和全部历史运行号。
HISTORICAL={'s-q11-v66j_8rv':'8ba9d50ab7def76a5e7aa623f08ce13fdbac18ba4645eda70a77b60ebfa31092',
            's-q11-ociw3bey':'7b8061f0a80ac969493c6fe19d876dff86725d575cddea6fc043d507b251ef1a',
            's-q11-i3yzrk6h':'b8b9bbeaaf1ac5ac786cee75f84053007ff1bb75fbc12ce52c5a3e0464116eba',
            's-q11-odu3az9p':'6f13fb5a7c67ca46a5ce0de55eeea138f361182e2989152ad7cc255f7e1580e2',
            's-q11-yo2qfkhd':'aeb2b4eaae4f92108da7c3c2aa45849918880b43b6f5f7d8c7eacaa20d078db0',
            's-q11-69bkz7f5':'6bc7862fec7cbb55ccd7ac268dce75be4ceef2270dcc903642b82ad5e28f5fb3',
            's-q11-_05zkq36':'bf25529461007674ec471ebf7209855cf78ff11df5c46fa7161f15ced846809c',
            's-q11-kkgwuo1_':'2c5b880d5f2324f1c8b929f9a7af98cbe83e9ce79a73ed2550e827305b06d474',
            's-q11-9ptpqmuf':'11ca2d79c2cc4d483c975dc4231265e162610187ace1080cc665626a298bc101',
            's-q11-kq7um376':'af16778d5d66406abadfc1d1cccd16c8fcde5b89aae7164d653c89d83d0ba0d9',
            's-q11-pqel1gul':'528b35dd520dda1cbcc4081eb9a5c0ca0399c3ef10dc56cad0863abad0b8cfcc',
            's-q11-wt5wkq4c':'7bd09faee8da5503bc33a1b4a54c5a17d00d234765964f3cf61d53ad304813b4',
            's-q11-x972ftk0':'31e86a0ca28f2721306ee93425f30fc179e0a1727ebaeb37cea2eecdfd17b4d0',
            's-q11-lx78f4s3':'354c2daa09edea6b293f85aaf36482e0c53d912b8bdc56b02d664f5a59e55999',
            's-q11-70ywb3rd':'0e7159afb9b50c873cb5e65dedca59699125301bc3a20d9fcfb60b744b895740',
            's-q11-lbh8_hsj':'7dc5b9b9ebc8538adbb76da24069907a9ab9b400858ae60ca3e7961dad2ce882',
            's-q11-ja4qo03i':'2690ef95b1bbda7d13b206f41420d21d96f822e826c61b690506a96d1c61e53e',
            's-q11-a_2ivsov':'9e4d54d334c569fe49d8f73aacc1cb3b8b7fd34b53a50ae4d800ee783dea5224',
            's-q11-uuxh597u':'b9445dfb36a1f66bf191447e8f08e046ba24c6d3e6a81e1b675ff34254bb399d',
            's-q11-q4tdl6zz':'7703b39208e985c6ec8360290b580b94dc412155fcdee2044f45b88930d8217c',
            's-q11-9hra2esd':'0fb7ea61017923bf6dfa8bf33a457a710d91c1ae4523cf87642e57e341a40e1f',
            's-q11-qiys2knz':'9951a2c096acab9b1eb556e00dbb5589866977017dd5ba3fbd458dd51eb0d127',
            's-q11-_0him4ke':'b4eece75e21c4e0a6100aa18f5b9c509657b1a566437e5f5fb80dafa2a59f2b1'}
PIN='0049df680872336a39a853ccd1151f130cb8be4b2bc8b5f9c36e873d4206b3ac'
PILOT={'pilot.py','pilot_business.py','pilot_events.py','pilot_yard.py','batch_runtime.py'}


def environments(root):
    standard,files=world(root)
    require(len(files)==47 and PILOT<=files.keys(),'执行环境文件重复或缺失')
    subset=[(k,v) for k,v in files.items() if k not in PILOT]
    small=hashlib.sha256(json.dumps(subset).encode()).hexdigest()
    return dict(standard=standard,other=small),files


def environment(values,bundle):
    return values['standard' if bundle==BUNDLE else 'other']


def check_record(item,manifest,condition,original,previous,new,*,interrupted=False):
    """先逐份验签历史原件，复算时只更换环境字段。"""
    if interrupted:
        from representative_interruption import SLOTS
        case=SLOTS[item['slot']]
        require(item==case.marker() and manifest['status']=='interrupted' and manifest['events_complete'] is False
                and manifest['frame_count']==case.FRAMES and manifest['last_ms']==case.LAST,'中断迁移范围异常')
    else:
        require(manifest['status']=='complete' and manifest['events_complete'],'迁移档案不完整')
    ref=manifest['campaign']
    snap=dict(manifest['snapshot'])
    snap['scene_digest']=snap.pop('native_scene_digest')
    binding=manifest['binding']
    require(ref['slot']==item['slot'] and manifest['run_id']==manifest['request_id']==item['token']
            and ref['batch']==BATCH and ref['kind']==item['kind'] and manifest['recording']=='locked'
            and manifest['mode']=='formal'
            and manifest['formal']['scene_binding']==digest(original)
            and ref['cid']==condition['frozen_cid']==original['frozen_cid']
            and snap['bundle_id']==condition['bundle']==original['bundle']
            and [digest([binding,snap])]==original['checked'],'切段前实录身份、归档或历史绑定')
    old=environment(previous,snap['bundle_id'])
    target=environment(new,snap['bundle_id'])
    require([digest([binding,dict(snap,environment_sha256=old)])]==condition['checked'] and
            dict(original,checked=condition['checked'],implementation=condition['implementation'])==condition,
            '旧环境复原后场地、脚本、参数或场景版本不合')
    return digest([binding,dict(snap,environment_sha256=target)])


def describe(source,checkpoint,root):
    """输入为关闭台账和本次运行源码。输出不包含本模块的摘要，避免自引用。"""
    from representative import check_source
    check_source(source,checkpoint)
    state=source/'S/runs/tad-sim'
    catalog=Catalog(state,source.parents[1])
    old,prior_files=environments(source/'S')
    new,next_files=environments(root)
    require(prior_files.keys()==next_files.keys(),'只允许已核实的同名环境文件更新')
    changed={n:[v,next_files[n]] for n,v in prior_files.items() if next_files[n]!=v}
    scenes={}
    records=[]
    with ReadLedger(state).transaction() as db:
        require(not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),'切段前未决尝试')
        for rec in db.execute('SELECT * FROM formal_scenes ORDER BY cid'):
            row=json.loads(rec['data'])
            cid=rec['cid']
            require(rec['batch']==BATCH and rec['seal']==digest(row)
                    and row['frozen_cid']==cid and row['implementation']==checkpoint['implementation']
                    and checkpoint['bindings'][cid]==dict(seal=rec['seal'],implementation=row['implementation']),
                    '原场景或关闭凭证有差异')
            scenes[cid]=dict(seal=rec['seal'],before=row['checked'],original=row,records={})
        history={r['token']:json.loads(r['data']) for r in db.execute('SELECT * FROM formal_prior_bindings')}
        interruptions=list(catalog.interruptions.values())
        require(checkpoint.get('interruptions',[])==interruptions and len(catalog.entries)==len(checkpoint['records'])
                and history.keys()<=catalog.entries.keys()|catalog.interruptions.keys()
                and set(scenes)==set(checkpoint['bindings']),'切段时存在孤立绑定或档案')
        for item in checkpoint['records']+interruptions:
            token=item['token']
            interrupted=token in catalog.interruptions
            if interrupted:
                from representative_interruption import STATE, TOKENS
                case=TOKENS[token]
                path=root/'runs'/case.SOURCE/STATE/'runs'/token
                manifest=case.raw(path,root)
                require(item==catalog.interruptions[token],'中断令牌或迁移来源变化')
            else:
                rec=catalog.entries[token]
                run=catalog.recorded_run(token)
                manifest=run.manifest
                require(rec['slot']==item['slot'] and rec['manifest']==item['manifest_sha256']
                        and rec['result']==item['result_digest'] and rec['archive']==item['archive_digest']
                        and rec['origin']==item['source'] and digest_file(run.path/'manifest.json')==rec['manifest'],
                        '切段凭证与原始运行、位置或归档错配')
            cid=manifest['campaign']['cid']
            target=scenes[cid]
            entry=target['original']
            original=history.get(token,entry)
            current=check_record(item,manifest,entry,original,old,new,interrupted=interrupted)
            require(target.setdefault('after',[current])==[current] and token not in target['records'],
                    '同组重算结果不同或重复录制')
            target['records'][token]=digest(original)
            records.append([item['slot'],token,item['manifest_sha256'],digest(original),current])
    for v in scenes.values():
        require(v.pop('original') and v['records'] and len(v['before'])==len(v['after'])==1,
                '未实跑场景不能迁移')
    return dict(version='Q28-R1',source=source.name,checkpoint=digest(checkpoint),
                previous=checkpoint['implementation'],old_environment=old,new_environment=new,
                changed=changed,scenes=scenes,count=len(records),records_sha256=digest(records),
                **(dict(interruptions=interruptions,complete=len(catalog.entries)) if interruptions else {}))


def require_pinned(proof):
    require(HISTORICAL.get(proof.get('source'),PIN)==digest(proof) and proof['version']=='Q28-R1',
            '非逐份核实的切段凭证')
    return proof


def read_proof(state):
    path=state/NAME
    require(path.resolve(strict=True)==path,'迁移凭证路径或来源不符')
    return require_pinned(json.loads(path.read_bytes()))


def expect(proof,cid,prior,current):
    from formal import implementation
    data=proof['scenes'][cid]
    require(prior['implementation']==proof['previous'] and digest(prior)==data['seal']
            and prior['frozen_cid']==cid and prior['checked']==data['before']
            and current==dict(prior,checked=data['after'],implementation=implementation()),
            '历史场景不能跨条件、跨部署或超出本次已核验的环境更新')
    return data


def migrate(db,state,key,prior,current):
    """只在新副本事务中保存旧绑定，不覆盖已有历史或原件。"""
    from ego_config import encode
    batch,cid=key
    proof=read_proof(state)
    info=expect(proof,cid,prior,current)
    require(batch==BATCH and (state/'prior-archives.json').is_file()
            and Path(json.loads((state/'prior-archives.json').read_bytes())[0]).parents[2].name==proof['source'],
            '切段来源')
    rows=db.execute('''SELECT a.id,a.result,h.data,h.seal FROM attempts a
             JOIN slots s ON a.slot=s.slot LEFT JOIN formal_prior_bindings h ON h.token=a.id
             WHERE s.batch=? AND s.cid=?''',key).fetchall()
    require(rows and all(v['result'] for v in rows),'存在未决运行')
    held={}
    for r in rows:
        if not json.loads(r['result']).get('executed'):
            require(not r['data'] and not r['seal'],'未执行位置不应有实录凭据')
            continue
        token=r['id']
        if r['data'] is not None:
            held[token]=digest(json.loads(r['data']))
            require(held[token]==r['seal'],'更早的绑定已改变')
        else:
            held[token]=digest(prior)
            db.execute('INSERT INTO formal_prior_bindings VALUES(?,?,?)',(token,encode(prior),held[token]))
    require(held==info['records'],'迁移集合不是关闭时核对的全体录制')
    result=db.execute('UPDATE formal_scenes SET data=?,seal=? WHERE batch=? AND cid=? AND seal=?',
                      (encode(current),digest(current),*key,info['seal']))
    require(result.rowcount==1,'待更新场景签名不唯一')


def verify_history(prior,current,proof):
    """独立复核迁移只为尚未保留的档案增加旧绑定。"""
    expected={r['token']:(r['data'],r['seal']) for r in prior.execute('SELECT * FROM formal_prior_bindings')}
    old={r['cid']:r for r in prior.execute('SELECT * FROM formal_scenes')}
    all_tokens={}
    for cid,item in proof['scenes'].items():
        record=old[cid]
        require(record['seal']==item['seal']==digest(json.loads(record['data'])),'旧场景摘要有变化')
        for tok,seal in item['records'].items():
            data,bound=expected.setdefault(tok,(record['data'],record['seal']))
            require(digest(json.loads(data))==seal==bound and tok not in all_tokens,'旧凭证重复或签名不符')
            all_tokens[tok]=cid
    stored={r['token']:(r['data'],r['seal']) for r in current.execute('SELECT * FROM formal_prior_bindings')}
    actual=dict(current.execute("""SELECT a.id,s.cid FROM attempts a JOIN slots s ON a.slot=s.slot
                        WHERE json_extract(a.result,'$.executed')=1"""))
    require(stored==expected and stored.keys()==all_tokens.keys() and actual==all_tokens
            and len(actual)==proof['count'],'旧凭证被删除、替换或多出未经核验的条目')
