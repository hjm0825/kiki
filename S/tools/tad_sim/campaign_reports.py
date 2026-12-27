"""从同一批次快照产生界面和六份 JSON 报告。"""
from collections import Counter,defaultdict
import json
import uuid

from campaign_results import pair
from ego_config import encode


def summary(groups,versions):
    rows=[r for g in groups for r in g['slots'] if r['kind']=='original']
    sides=[]
    for side,version in enumerate(versions):
        values=[r['result'] or {} for r in rows if r['side']==side]
        passed=sum(v.get('algorithm')=='通过' for v in values)
        sides.append(dict(versions=version,planned=len(values),passed=passed,
            rate=100*passed/len(values) if values else None,
            executed=sum(bool(v.get('executed')) for v in values),
            valid=sum(v.get('platform')=='通过' and bool(v.get('executed')) and not v.get('drift')
                      for v in values),triggered=sum(v.get('triggered') is True for v in values),
            outcomes=Counter(v.get('algorithm','未执行') for v in values),
            reasons=Counter(v.get('reason') or '尚未执行' for v in values if v.get('algorithm')!='通过')))
    result=dict(sides=sides)
    if len(versions)==2:
        pairs=[p for g in groups for p in g['pairs']]
        counts=defaultdict(Counter)
        for p in pairs:
            for key,v in p['changes'].items():
                counts[key][v['change']]+=1
        for counter in counts.values():
            counter['denominator']=sum(counter[k] for k in ('改善','持平','退化'))
        result.update(pairs=len(pairs),comparable=sum(not p['reason'] for p in pairs),
                      excluded=Counter(p['reason'] for p in pairs if p['reason']),changes=counts,
                      points=sides[1]['rate']-sides[0]['rate'] if rows else None)
    return result


def group(rows,rules,dual):
    condition=rows[0]['data']
    slots=[{k:v for k,v in r.items() if k!='data'} for r in rows]
    original=[r for r in slots if r['kind']=='original']
    lookup={(r['rep'],r['side']):r['result'] or {} for r in original}
    pairs=[]
    tags=set()
    if dual:
        for rep in sorted(set(r['rep'] for r in original)):
            a,b=lookup[rep,0],lookup[rep,1]
            comp=pair(a,b,rules)
            pairs.append(dict(comp,rep=rep,base=a.get('run_id'),candidate=b.get('run_id')))
            if any(v['change']=='退化' for v in comp['changes'].values()):
                tags.add('退化')
            if a.get('algorithm')=='失败' and b.get('algorithm')=='通过' and not comp['reason']:
                tags.add('新增通过')
    for side in (0,1):
        statuses={v['algorithm'] for (_,i),v in lookup.items() if i==side and v}
        if '失败' in statuses:
            tags.add('失败')
        if statuses & {'证据不足','不支持'}:
            tags.add('不支持或证据不足')
        if len(statuses)>1:
            tags.add('不一致')
    return dict(condition=condition,slots=slots,pairs=pairs,tags=sorted(tags))


def reports(ledger,batch):
    with ledger.transaction() as db:
        info=db.execute('SELECT * FROM batches WHERE id=?',(batch,)).fetchone()
        if not info:
            raise ValueError('未知批次')
        options=ledger._read(db,info['config'])['options']
        attempts=[dict(r,result=json.loads(r['result'] or 'null')) for r in db.execute(
            'SELECT a.* FROM attempts a JOIN slots s ON s.slot=a.slot WHERE s.batch=?',(batch,))]
        links=dict(db.execute('SELECT r.* FROM retests r JOIN slots s ON s.slot=r.slot WHERE batch=?',(batch,)))
        rows=ledger._positions(db,batch)
        entries=None
        if info['stage']=='formal' and json.loads(info['rules']).get('scope'):
            from formal_reports import bindings
            entries=bindings(db)
            registered=dict(db.execute('SELECT cid,seal FROM formal_scenes WHERE batch=?',(batch,)))
    versions=options['versions']
    rules=json.loads(info['rules'])
    by_condition=defaultdict(list)
    for r in rows:
        if r['slot'] in links:
            r['retest_of']=links[r['slot']]
        by_condition[r['cid']].append(r)
    groups=[group(v,rules,len(versions)==2) for v in by_condition.values()]
    sections=defaultdict(list)
    modes=defaultdict(list)
    for g in groups:
        sections[g['condition']['category']].append(g)
        modes[g['condition'].get('trigger','fixed')].append(g)
    def select(status):
        return [r for r in rows if (r['result'] or {}).get('algorithm') in status]
    data={'基线总览':dict(summary(groups,versions),batch=batch,name=options['name'],stage=info['stage'],
                          modes={k:summary(v,versions) for k,v in modes.items()}),
            '九类专项':{k:dict(summary(v,versions),groups=v) for k,v in sections.items()},
            '失败用例':select({'失败','场景无效','执行中断'}),
            '能力缺口':select({'不支持','证据不足'}),
            '稳定性':[g for g in groups if '不一致' in g['tags'] or any(
                r['kind']!='original' for r in g['slots'])],
            '基线版本':dict(config=info['config'],options=options,rules=rules,
                            conditions={cid:rs[0]['data'] for cid,rs in by_condition.items()},
                            attempts=attempts)}
    if entries is not None:
        from formal_reports import enrich
        return enrich(ledger.path.parent,rows,data,entries,registered)
    return data


def export(ledger,batch):
    data=reports(ledger,batch)
    directory=ledger.path.parent/'reports'/uuid.uuid4().hex
    directory.mkdir(parents=True)
    for name,content in data.items():
        (directory/(name+'.json')).write_text(encode(dict(batch=batch,report=name,data=content))+'\n')
    return dict(directory=str(directory),files=list(data))
