"""第三段专项复核只读入口。新旧库位置、锁定运行、回放及关闭凭证必须指向同一份实录。"""
from contextlib import closing
import json
import sqlite3

from review_index import EVIDENCE,read,sha,digest,source_directory,unique,check,registries


def category_groups(category,firsts):
    """实录复核按已接入组取样，整组待接入仍须与原始位置逐条核对。"""
    _,selected,ready,_,waiting=registries()
    groups={g['first']:g for g in selected.values() if g['condition']['category']==category}
    blocked=[]
    for g in groups.values():
        slots=g['slots']
        check(len(slots)==3 and slots==list(range(g['first'],g['first']+3))
              and all(selected[n]==g for n in slots),'第三段选样组不完整')
        if g['first'] in firsts:
            check(all(n in ready and n not in waiting for n in slots),'实录组缺接入凭证')
        else:
            check(all(n in waiting and n not in ready and waiting[n]['cid']==g['cid']
                      and waiting[n]['checks'] for n in slots),'待接入组缺逐位置依据')
            blocked.extend(slots)
    check(tuple(k for k in groups if k not in blocked)==firsts,f'{category} 已接入组首变化')
    return groups.values(),blocked


def check_blocked(group,rows,records):
    check(rows==[(n,'original',None) for n in group['slots']]
          and all(n not in records for n in group['slots']),'待接入组被赋值或追加实录')


def inspect_category(source,category,firsts,review):
    from history import read_run
    root=source_directory(source)
    ck=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    key='S/runs/tad-sim/batches.sqlite'
    path=root/key
    check(ck['source']==source and ck['before_after_equal'] and not ck['pending_attempts']
          and not ck['services'] and sha(path.read_bytes())==ck['sha256'][key]
          and not any(path.with_name(path.name+s).exists() for s in ('-journal','-wal')),'关闭来源不符')
    groups,blocked=category_groups(category,firsts)
    records=unique(ck['records'],'slot')
    runs=[]
    pending=[]
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        for g in groups:
            cid=digest(g['condition'])
            rows=db.execute('SELECT slot,kind,result FROM slots WHERE cid=? ORDER BY slot',(cid,)).fetchall()
            check(g['cid']==cid and [n for n,k,r in rows if k=='original']==g['slots'],f'{category} 选样错位')
            if g['first'] in blocked:
                check_blocked(g,rows,records)
                check(not db.execute('SELECT 1 FROM attempts WHERE slot BETWEEN ? AND ? LIMIT 1',
                                     (g['slots'][0],g['slots'][-1])).fetchone(),'待接入组存在尝试')
                continue
            for n,kind,raw in rows:
                if not raw:
                    pending.append(n)
                    continue
                if n in (3943,3945,4276):
                    from representative_interruption import SLOTS,check_list
                    incident=SLOTS[n]
                    check(incident in check_list(ck,expected=True),'中断原件未登记')
                    incident.check_result(json.loads(raw))
                    check(cid==incident.CID and kind==incident.KIND and n not in records and category=='S09','中断记录重叠或条件错误')
                    incident.verified()
                    continue
                rec=records[n]
                v=json.loads(raw)
                token=rec['token']
                run=read_run(source_directory(rec['source'])/'S/runs/tad-sim/runs',token)
                m=run.manifest
                replay=read(root/f'verified/replay-{n}.json')
                check(v['executed'] and v['locked'] and v['audit']=='verified' and run.locked
                      and v['frame_count']==m['frame_count'] and rec['source']==replay['entry']['origin']
                      and rec['manifest_sha256']==replay['entry']['manifest'] and rec['archive_digest']==replay['entry']['archive']
                      and rec['result_digest']==replay['entry']['result'] and len(replay['samples'])==rec['samples']
                      and m['campaign']['versions']==dict(planning='P1.0.0',control='C1.0.0')
                      and m['step_ms']==50 and m['campaign']['slot']==n and run.status=='complete'
                      and m['campaign']['cid']==cid and kind==rec['kind']==m['campaign']['kind']
                      and v['run_id']==token==run.run_id==replay['token']
                      and digest(v)==rec['result_digest'] and digest(replay)==rec['replay']
                      and sha((run.path/'manifest.json').read_bytes())==rec['manifest_sha256'],
                      f'{category} 录制身份或回放不符')
                item=dict(first=g['first'],slot=n,kind=kind,token=token,source=rec['source'],
                          result=rec['result_digest'],platform=v['platform'],algorithm=v['algorithm'],
                          triggered=v.get('triggered'))
                if v['platform']=='通过':
                    check(not v.get('drift'),f'{n} 条件漂移')
                    if category in ('S08','S09'):
                        check(type(v['triggered']) is bool and v['triggered'] is v['review']['triggered'],
                              f'{n} 账面触发位与实录明细不符')
                    item.update(review(g['first'],run,v['review'],replay))
                runs.append(item)
    result=dict(source=source,ledger=ck['sha256'][key],pending=sorted(pending),runs=runs)
    if category=='S09' and ck.get('interruptions'):
        result['interruptions']=ck['interruptions']
    if blocked:
        result['waiting']=sorted(blocked)
    return result
