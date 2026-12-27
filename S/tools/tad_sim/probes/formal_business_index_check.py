"""S05–09 关闭台账、原条件、既有材料及新增预检的一一对应。"""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from formal import BATCH,PLAN,approved,digest,require
from formal_gaps import reconcile
from formal_scene import eligible
from probes.isolated import ROOT
from release_store import digest_file


BASE = {'S05':('permit-check-21-flow','cases','offline',20),
        'S06':('dock-check-21','conditions','geometry',22),
        'S08':('block-check-21','cases','offline',5),
        'S09':('perception-check-21','groups','offline',6)}
EXTRA = {'S05':('visit',38),'S06':('dock-dynamic',25),'S07':('side-fault',8),
         'S08':('branch-reference',19),'S09':('recovery-reference',59)}
TOTAL = dict(S05=68,S06=47,S07=53,S08=48,S09=68)


def verify(item,row,positions):
    require(item['cid']==digest(row) and item.get('id',item.get('condition'))==row['id']
            and item.get('positions',item.get('slots'))==positions and item.get('clause',row['clause'])==row['clause'],
            '材料条件、编号或位置不匹配')


def verify_slots(actual,positions,cid,gaps):
    require(len(actual)==3,'关闭台账数量不符')
    for rep,(slot,key,n,result,seal,attempt) in enumerate(actual,1):
        require((slot,key,n,seal,attempt)==(positions[rep-1],cid,rep,None,None) and
                (json.loads(result) if result is not None else None)==gaps.get(slot) and
                (result is None)==(slot not in gaps),'重复号、原位置、结果、绑定或尝试不符')


def supplement_kind(row,item):
    cat = row['category']
    pending = False
    if cat=='S05':
        require(type(item.get('frames')) is int and item['frames']>0 and
                all(type(item.get(k)) is list for k in ('visits','sends')),'缺少访问过程')
    else:
        require('reference' in item,'缺少参考字段')
        ref = item['reference']
        if cat=='S07':
            require(item.get('pending_injection') is (ref is None),'侧方状态不符')
            pending = ref is None
        if cat=='S09':
            require(item.get('injected') is False,'故障注入状态不符')
            pending = ref is None
        if not pending:
            require(type(ref) is dict and bool(ref),'参考记录为空')
        if cat=='S08' and row['clause']=='Q26.9':
            require(ref.get('pending_fault')==row['params']['fault'] and ref.get('injected') is False,
                    '阻塞故障注入状态不符')
            pending = True
    return '仅列待注入' if pending else '补充材料'


def check(closed,folder):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    state = closed/'S/runs/tad-sim'
    rows,scope,*_ = approved(state)
    db = state/'batches.sqlite'
    stamp = digest_file(db)
    stamps = {}

    def load(name):
        file = folder/(name+'.json')
        stamps[name] = digest_file(file)
        doc = json.loads(file.read_bytes())
        require(doc['plan']==PLAN,'材料计划')
        return doc

    proof = load('confirmed-gaps')
    by_id = {g['cid']:g for g in proof['groups']}
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1',uri=True)) as con:
        gaps = reconcile(con,proof)
        slots = con.execute("""SELECT s.slot,s.cid,s.rep,s.result,f.seal,a.id FROM slots s
            LEFT JOIN formal_scenes f ON s.cid=f.cid AND s.batch=f.batch
            LEFT JOIN attempts a ON s.slot=a.slot
            WHERE s.batch=? AND s.kind='original' AND s.slot>=3175 ORDER BY s.slot""",(BATCH,)).fetchall()
    require(len(slots)==852 and len(gaps)==246 and min(gaps)>=3175,'关闭位置或缺口总数')
    counts = Counter()
    records = []
    for cat,(name,n) in EXTRA.items():
        original = {}
        if cat in BASE:
            base,key,feature,expected = BASE[cat]
            values = load(base)[key]
            original = {v['cid']:v for v in values}
            require(len(values)==len(original)==TOTAL[cat] and sum(feature in v for v in values)==expected,
                    '历史材料缺失或重复')
        supplement = name+'-check-4092'+('-v2' if cat in ('S07','S09') else '')
        extra = load(supplement)
        require(extra['source']==closed.name and extra['formal_executed']==0 and
                (cat not in ('S06','S08','S09') or extra['previous']==stamps[base]),'补充材料来源')
        add = {v['cid']:v for v in extra['records']}
        require(len(add)==len(extra['records'])==n,'补充预检重复或遗漏')
        for i,row in enumerate(rows):
            if row['category']!=cat:
                continue
            require(not eligible(row,scope),'正式准入变化，须重核')
            pos = [3*i+j for j in (1,2,3)]
            cid = digest(row)
            j = len(records)*3
            verify_slots(slots[j:j+3],pos,cid,gaps)
            old = original.pop(cid,None)
            if cat in BASE:
                require(old is not None,'历史条件缺失')
                verify(old,row,pos)
            gap = by_id.pop(cid,None)
            new = add.pop(cid,None)
            historic = old is not None and feature in old
            require(sum((gap is not None,new is not None,historic))==1 and
                    all((s in gaps)==(gap is not None) for s in pos),'材料未覆盖或重复计入')
            if gap:
                verify(gap,row,pos)
                source,kind = 'confirmed-gaps','已核缺口'
            elif historic:
                source,kind = base,'既有预检'
            else:
                verify(new,row,pos)
                source,kind = supplement,supplement_kind(row,new)
            counts[cat,kind] += 1
            records.append(dict(condition=row['id'],cid=cid,category=cat,clause=row['clause'],positions=pos,
                                source=source,kind=kind))
        require(not original and not add,'未消费材料')
    require(not by_id and Counter(r['category'] for r in records)==TOTAL and stamp==digest_file(db),'组数或台账变化')
    summary = {cat:{k:v for (c,k),v in counts.items() if cat==c} for cat in EXTRA}
    return dict(plan=PLAN,source=closed.name,ledger=stamp,evidence=stamps,groups=summary,records=records,
                scope='按组仅列一个主要材料入口。补充材料含部分约束和参考计算，不能作为准入、实跑或结果。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2))
