"""独立核对本轮原生重开与签发前的准入。仅使用预检日志中的完整行。"""
import argparse
from collections import Counter
from contextlib import closing
import json
import sqlite3

from review_index import HERE,EVIDENCE,check,sha,read,digest,unique,source_directory


THIRD_SOURCE='s-q11-wt5wkq4c'
THIRD_PROOF='7bd09faee8da5503bc33a1b4a54c5a17d00d234765964f3cf61d53ad304813b4'


def third_environment(d,ticket,prior,proof):
    """只认第二段实际关闭后逐份复核过的这一次模块切换。"""
    check(ticket['stage_index']==2 and ticket['source']==prior['source']==proof['source']==THIRD_SOURCE
          and ticket['transition']==digest(proof)==THIRD_PROOF
          and proof['checkpoint']==digest(prior) and proof['previous']==prior['implementation']
          and proof['old_environment']==read(source_directory(THIRD_SOURCE)/'prepare')['environments']
          and proof['new_environment']==ticket['environments']
          and ticket['implementation']=='5bee21aff1da94b657c840c2b2d86df77ee87b704d1127b783834530177b3e1b'
          and set(proof['changed'])=={'module.py'},'第三段切换来源、环境或凭证不符')
    modules=[root/'S/tools/tad_sim/module.py' for root in (source_directory(THIRD_SOURCE),d)]
    check(all(p.is_file() and not p.is_symlink() and p.resolve()==p for p in modules)
          and [sha(p.read_bytes()) for p in modules]==proof['changed']['module.py'],
          '第三段实载模块与切段凭证不符')
    scenes=proof['scenes']
    held=[token for scene in scenes.values() for token in scene['records']]
    check(scenes.keys()==prior['bindings'].keys() and len(scenes)==82
          and all(s['seal']==prior['bindings'][cid]['seal'] and s['before']!=s['after']
                  and len(s['before'])==len(s['after'])==1 for cid,s in scenes.items())
          and len(held)==len(set(held))==len(prior['records'])==proof['count']==430
          and set(held)=={r['token'] for r in prior['records']},'第三段旧绑定或录制集合不符')


def executed_groups(prior):
    """只从已封存的原库判定实跑范围，发车前写入场景的动作不能证明已执行。"""
    key='S/runs/tad-sim/batches.sqlite'
    path=source_directory(prior['source'])/key
    check(path.is_file() and not path.is_symlink() and sha(path.read_bytes())==prior['sha256'][key]
          and not any(path.with_name(path.name+k).exists() for k in ('-wal','-journal')),
          '历史台账未关闭或摘要变化')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        executed={n:(cid,token) for n,cid,token in db.execute(
            """SELECT slot,cid,json_extract(result,'$.run_id') FROM slots
               WHERE json_extract(result,'$.executed')=1""")}
    if prior.get('interruptions'):
        import representative_interruption as inc
        for case in inc.check_list(prior,expected=True):
            check(executed.get(case.SLOT)==(case.CID,case.TOKEN),'中断场景与原始执行不符')
    all_rows=prior['records']+prior.get('interruptions',[])
    check({n:token for n,(_,token) in executed.items()}==
          {r['slot']:r['token'] for r in all_rows} and len(executed)==len(all_rows),
          '历史台账实跑编号与关闭凭证不符')
    return {cid for cid,_ in executed.values()}


def reopen_groups(bindings,executed,old,special,required):
    check(old.keys()==executed and executed<=bindings.keys() and sorted(special)==required
          and not old.keys()&special.keys(),'重开场景与登记范围不一致')
    # 写盘拦截可发生于首次绑定之后。续采副本不沿用尚未实跑的绑定，须重新核验。
    unstarted=bindings.keys()-executed
    check(unstarted<=special.keys() and all(
          bindings[k]==dict(seal=digest(special[k]),implementation=special[k]['implementation'])
          for k in unstarted),'未发车的旧绑定缺少相同专项重开记录')
    return sorted(unstarted)


def inspect(folder):
    d=source_directory(folder)
    q=read(d/'prepare')
    selection=read(HERE/'selection.json')
    ready=read(HERE/'integration-ready.json')
    checkpoint=EVIDENCE/f"checkpoint-{q['tag']}.json"
    prior=read(checkpoint)
    check(q['out']==d.name and q['source']==prior['source'] and not q['preview_only']
          and sha(checkpoint.read_bytes())==q['checkpoint'] and q['selection']==digest(selection)
          and q['approval']==prior['approval'] and q['stage_index'] in (1,2)
          and q['blocked']==ready['blocked'],'来源、正式范围或待接入清单变化')
    raw=(d/'progress.jsonl').read_bytes().splitlines(keepends=True)
    events=[json.loads(x) for x in raw if x.endswith(b'\n')]
    def rows(label):
        return [v for v in events if v['event']==label]
    admission,preflight,final=[rows(k) for k in ('准入来源已核对','逐项预检','预检通过')]
    check(len(admission)==len(preflight)==len(final)==1 and
          admission[0]['ns']<preflight[0]['ns']<final[0]['ns'] and
          final[0]['batch']==prior['batch'] and final[0]['plan']==prior['plan']
          and final[0]['scope']==q['approval'] and
          all(s['ns']>final[0]['ns'] for s in rows('开始')),'原生重开或准入未完成')
    check(all(preflight[0]['ns']<s['ns']<final[0]['ns'] for s in events
              if s['event'] in ('原场景重开','专项重开','缩窄场地重开')),'重开日志时间越界')
    old=unique([v['entry'] for v in rows('原场景重开')],'frozen_cid')
    special=unique([v['entry'] for v in rows('专项重开')],'frozen_cid')
    unstarted=reopen_groups(prior['bindings'],executed_groups(prior),old,special,q['reopen'])
    migration=None
    if q['transition']:
        migration=read(d/'S/runs/tad-sim/representative-migration.json')
        check(digest(migration)==q['transition'] and migration['checkpoint']==digest(prior)
              and migration['previous']==prior['implementation'] and migration['count']==len(prior['records'])+len(prior.get('interruptions',[]))
              and migration.get('interruptions',[])==prior.get('interruptions',[])
              and migration['scenes'].keys()==old.keys(),'切段凭证与关闭来源不一致')
    if q['stage_index']==2 and q['source']==THIRD_SOURCE:
        check(migration and migration==read(EVIDENCE/f'migration-R1-{THIRD_SOURCE}.json'),
              '缺少第三段的已核准切换凭证')
        third_environment(d,q,prior,migration)
    for cid,entry in old.items():
        before=entry
        if migration:
            receipt=migration['scenes'][cid]
            check(entry['checked']==receipt['after'],'原生重开内容与迁移预期不符')
            before=dict(entry,implementation=prior['implementation'],checked=receipt['before'])
        check(digest(before)==prior['bindings'][cid]['seal'],'旧绑定、场地或参数漂移')
    allowed={'S03','S04'} if q['stage_index']==1 else {'S05','S06','S07','S08','S09'}
    available=unique([g for g in ready['records'] if g['category'] in allowed],'cid')
    groups=unique([g for g in selection['groups'] if g['cid'] in available],'cid')
    check(available.keys()==groups.keys()==set(q['scope']) and set(q['reopen'])==available.keys()-old.keys(),
          '应重开与现场实际接入不一致')
    slots={s for v in groups.values() for s in v['slots']}
    done={v['slot'] for v in prior['records']+prior.get('interruptions',[]) if v['kind']=='original'}
    check(q['pending_originals']==sorted(slots-done) and len(q['queue'])==len(set(q['queue']))
          and set(n for n in q['queue'] if n<=4026)==slots-done,
          '原始位置缺失或重复进入队列')
    records=[]
    for cid,g in sorted(groups.items(),key=lambda kv:kv[1]['first']):
        entry=old.get(cid) or special[cid]
        row=g['condition']
        check(digest(row)==cid and entry['name']=='正式'+row['id'] and entry['scope']==q['approval']
              and entry['bundle']==available[cid]['bundle'] and entry['implementation']==q['implementation']
              and entry['scene_id']==entry['id'] and len(entry['checked'])==1
              and all(entry[k]==row[k] for k in ('category','zone','seed','sensor_seed')),
              f"{g['first']} 选样与原生重开条件、部署或实载地图不符")
        records.append(dict(first=g['first'],slots=g['slots'],entry=entry,existing=cid in old))
    check(len({v['entry']['id'] for v in records})==len(records),'不同条件使用同一原生编号')
    return dict(scope='原生重开和准入核对，不计作正式执行或判定。',folder=d.name,stage=q['stage_index'],
                previous=q['source'],ticket=digest(q),version=q['implementation'],approval=q['approval'],
                old=len(old),narrow=len(rows('缩窄场地重开')),selected=len(groups),reopened=len(special),
                originals=len(slots-done),pending_integration=sum(len(v['slots']) for v in q['blocked']
                if v['category'] in allowed),categories=dict(Counter(v['entry']['category'] for v in records)),
                bundles=sorted({v['entry']['bundle'] for v in records}),preflight=final[0],records=records,
                **({'unstarted_reopened':unstarted} if unstarted else {}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    result=inspect(args.folder)
    if args.save:
        path=HERE/('native-'+result['folder']+'.json')
        if path.exists():
            check(result==read(path),'与首次保存的原生重开凭证不符')
        else:
            with path.open('x') as stream:
                json.dump(result,stream,ensure_ascii=False,indent=2,allow_nan=False)
    print({k:v for k,v in result.items() if k in ('folder','old','narrow','selected','reopened',
                                                   'originals','pending_integration','categories')})
