"""从冻结计划逐项复核一个专项的原始位置。只读取关闭点，无需等待其他专项生成整批报告。"""
import argparse
from collections import Counter
from contextlib import closing
import gzip
import json
import sqlite3

from history import read_run
from review_index import (CATEGORIES, EVIDENCE, HERE, check, digest, read,
                          registries, sha, source_directory, unique)


def dispositions(slot, condition, result, selected, delayed, waiting, proofs, historical):
    n,cid=slot['slot'],slot['cid']
    check(cid==digest(condition) and condition['id']==slot['id'] and
          condition['seed']==slot['seed']==55 and condition['sensor_seed']==1, f'{n} 条件或种子不符')
    check(sum(n in s for s in (delayed,selected,proofs,historical))==1, f'{n} 分区冲突')
    if n in delayed:
        item=delayed[n]
        check(result is None and all(item[k]==slot[k] for k in ('cid','rep','slot','id')) and
              all(item[k]==condition[k] for k in ('params','seed','sensor_seed','cases','clause','trigger'))
              and item['version']=='Q28-R1' and item['priority'] in ('P0','P1','P2')
              and item['reason'] and item['retest_trigger'] and item['related_group_starts'],
              f'{n} 延期明细或未执行依据不符')
        return 'deferred'
    if n in proofs:
        check(result and not result['executed'] and result['unsupported'] and not result.get('run_id')
              and result['algorithm']=='不支持' and result['condition']==cid and result['reason']
              and proofs[n]==(cid,result['basis'],result['proof']), f'{n} 不支持依据不符')
        return 'unsupported'
    if n in selected:
        check(selected[n]['cid']==cid and selected[n]['condition']==condition, f'{n} 选样变化')
        if n in waiting:
            check(result is None and waiting[n]['cid']==cid and waiting[n]['checks'], f'{n} 待接入位置有实录')
            return 'waiting'
        if result is None:
            return 'pending'
        if n in (3943,3945):
            from representative_interruption import SLOTS
            inc=SLOTS[n]
            inc.check_result(result)
            check(cid==inc.CID and slot['rep']==n-3942,'中断原始位置或重复号变化')
            return 'interrupted'
    check(result and result['executed'] and result['condition']==cid and result['locked']
          and result['audit']=='verified', f'{n} 原始结果不符')
    return 'recorded'


def recording(root, slot, result, item, lease):
    n,token=slot['slot'],result['run_id']
    path=source_directory(item['source'])/'S/runs/tad-sim/runs'
    record=read_run(path,token)
    m=record.manifest
    rep=read(root/f'verified/replay-{n}.json')
    check(token==record.run_id==item['token']==lease['token']==rep['token'] and record.locked and
          item['kind']==lease['kind']=='original' and item['source']==lease['source']==rep['entry']['origin']
          and sha((path/token/'manifest.json').read_bytes())==item['manifest_sha256']==rep['entry']['manifest']
          and digest(result)==item['result_digest']==lease['result']==rep['entry']['result']
          and lease['archive']==item['archive_digest']==rep['entry']['archive']
          and digest(rep)==item['replay'] and len(rep['samples'])==item['samples']
          and rep['algorithm']==result['algorithm'] and rep['platform']==result['platform']
          and all(m['campaign'][k]==slot[k] for k in ('cid','rep','slot')) and m['campaign']['kind']=='original'
          and m['campaign']['versions']=={'planning':'P1.0.0','control':'C1.0.0'}
          and result['frame_count']==lease['frames']==m['frame_count'] and m['step_ms']==50
          and rep['mapping']['last']==result['last_ms']==50*(lease['frames']-1)
          and set(map(str,rep['mapping'].values()))==rep['samples'].keys(), f'{n} 锁定档案、回放或录制身份不符')
    if result['algorithm']=='失败':
        # 早期结果的毫秒值可能是 182300.0，回放键是原生整数步。严禁截断或取近邻。
        at=rep['mapping'].get('result')
        check(type(at) is int and at==result['ms'] and 0<=at<=result['last_ms'] and at%50==0
              and str(at) in rep['samples'], f'{n} 失败帧缺失')
    return dict(slot=n,token=token,origin=item['source'],frames=lease['frames'],samples=item['samples'],
                result=item['result_digest'],replay=item['replay'],platform=result['platform'],
                algorithm=result['algorithm'],valid=result['platform']=='通过' and not result.get('drift'),
                triggered=result.get('triggered') is True)


def inspect(source,category):
    root=source_directory(source)
    checkpoint=EVIDENCE/f'checkpoint-R1-{source}.json'
    ck=read(checkpoint)
    key='S/runs/tad-sim/batches.sqlite'
    dbfile=root/key
    check(ck['source']==source and ck['before_after_equal'] and not ck['pending_attempts'] and not ck['services']
          and read(root/'before.json')==read(root/'after.json') and sha(dbfile.read_bytes())==ck['sha256'][key]
          and not any(dbfile.with_name(dbfile.name+suffix).exists() for suffix in ('-wal','-journal')),
          '关闭凭证或台账变化')
    roster,chosen,_,delayed,waiting=registries()
    fixed=read(HERE/'selection.json')
    check(ck['batch']==fixed['batch'] and digest(fixed)==read(root/'prepare')['selection'],'选样或批次变化')
    plan=json.loads(gzip.decompress((EVIDENCE.parent/'conditions/plan.json.gz').read_bytes()))
    conditions={digest(c):c for c in plan['conditions'] if c['category']==category}
    expected={s['slot']:s for s in plan['slots'] if s['cid'] in conditions}
    check(len(plan['slots'])==4026 and len(expected)==3*len(conditions)>0 and
          Counter(x['cid'] for x in expected.values())==dict.fromkeys(conditions,3),'原始分母或专项三次计划不符')
    gaps={}
    for name in ('confirmed-gaps','direction-gaps'):
        doc=read(EVIDENCE/(name+'.json'))
        code=digest(doc)
        for g in doc['groups']:
            for n in g['slots']:
                check(n not in gaps,'缺口重复')
                gaps[n]=(g['cid'],g['basis'],code)
    check(set(gaps)==set(roster['缺口']),'缺口分区不符')
    recs=unique(ck['records'],'slot')
    lease=read(HERE/f'lease-{source}.json')
    check(lease['source']==source and lease['records']==digest(ck['records']),'控制复核版本不符')
    controls=unique(lease['runs'],'slot')
    parts={k:[] for k in ('recorded','deferred','unsupported','waiting','pending')}
    rows=[]
    with closing(sqlite3.connect(dbfile.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        check(dict(db.execute('SELECT slot,cid FROM slots WHERE kind="original" ORDER BY slot'))==
              {s['slot']:s['cid'] for s in plan['slots']},'全量计划位置错配')
        for n,x in expected.items():
            row=db.execute("""SELECT s.rep,s.result,c.data FROM slots s JOIN conditions c USING(cid)
                WHERE s.slot=? AND s.batch=? AND s.side=0 AND s.kind='original'""",(n,ck['batch'])).fetchall()
            check(len(row)==1 and row[0][0]==x['rep']==1+(n-1)%3 and
                  json.loads(row[0][2])==conditions[x['cid']],f'{n} 重复号或条件错配')
            raw=row[0][1]
            result=json.loads(raw) if raw else None
            state=dispositions(x,conditions[x['cid']],result,chosen,delayed,waiting,gaps,roster['实跑'])
            parts.setdefault(state,[]).append(n)
            if state=='interrupted':
                from representative_interruption import SLOTS,check_list
                inc=SLOTS[n]
                check(inc in check_list(ck,expected=True),'中断位置遗漏')
                inc.verified()
                check(db.execute('SELECT id FROM attempts WHERE slot=? AND result=?',(n,raw)).fetchall()==
                      [(inc.TOKEN,)] and category=='S09','中断原始尝试或专项位置错误')
            check((state=='recorded')==(n in recs)==(n in controls), f'{n} 未运行位置出现签发记录或实录缺失')
            if state=='recorded':
                check(db.execute('SELECT id FROM attempts WHERE slot=? AND result=?',(n,raw)).fetchall()==
                      [(result['run_id'],)],f'{n} 尝试身份不符')
                rows.append(recording(root,x,result,recs[n],controls[n]))
    stops=[r for r in ck.get('interruptions',[]) if r['slot'] in expected]
    check(parts.get('interrupted',[])==[r['slot'] for r in stops],'原始中断与清单不符')
    check(len(rows)==len(unique(rows,'token')) and len(rows)==len(parts['recorded']),'原始运行重复')
    return dict(source=source,checkpoint=sha(checkpoint.read_bytes()),category=category,groups=len(conditions),
                planned=len(expected),selected=len(set(expected)&chosen.keys()),
                newly_run=len(set(parts['recorded']+parts.get('interrupted',[]))&chosen.keys()),
                **(dict(interruptions=stops) if stops else {}),counts={k:len(v) for k,v in parts.items()},
                valid=sum(r['valid'] for r in rows),triggered=sum(r['triggered'] for r in rows),
                passed=sum(r['algorithm']=='通过' for r in rows),positions=parts,records=rows)


def require_closed_selection(data):
    check(not data['positions']['pending'],'已接入但尚未采集 '+str(data['positions']['pending']))
    check(data['newly_run']+len(data['positions']['waiting'])==data['selected'],'选样实跑与待接入数量不符')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('category',choices=sorted(CATEGORIES))
    parser.add_argument('--save',action='store_true',help='只在本类已接入原始位置全齐时保存，待接入始终单列')
    args=parser.parse_args()
    data=inspect(args.source,args.category)
    print({k:v for k,v in data.items() if k not in ('positions','records','checkpoint')})
    path=HERE/f'originals-{args.category}-{args.source}.json'
    if args.save:
        require_closed_selection(data)
        if not path.exists():
            with path.open('x') as out:
                json.dump(data,out,ensure_ascii=False,allow_nan=False,indent=2)
                out.write('\n')
    if path.exists():
        check(read(path)==data,'已保存的原始对账发生变化')
