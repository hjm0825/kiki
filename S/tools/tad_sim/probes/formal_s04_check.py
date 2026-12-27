"""Q22 按冻结计划、关闭台账和各项原始依据三方交叉对账，不接入调度。"""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from formal import PLAN, approved, digest, require
from formal_scene import eligible
from probes.isolated import ROOT
from release_store import digest_file


def source(row):
    return {
        2:'follow-reference',3:'follow-reference',4:'follow-reference',5:'follow-reference',6:'follow-reference',
        7:'curve-follow',9:'follow-reference',10:'follow-reference',11:'follow-reference',
        12:'queue',13:'queue',14:'queue',15:'overtake',17:'overtake',18:'overtake',19:'overtake',
        20:'overtake',21:'overtake',22:'merge',23:'cross-traffic',24:'visibility-wait',25:'visibility-wait',
    }[int(row['clause'].split('.')[1])]


def join(rows,slots,docs):
    records = []
    counts = Counter()
    for i,row in enumerate(rows):
        if row['category']!='S04':
            continue
        key = source(row)
        pos = [i*3+j for j in (1,2,3)]
        cid = digest(row)
        require(cid in docs[key],'缺少动态交通原条件')
        item = docs[key].pop(cid)
        require(item['positions']==pos and (key=='follow-reference' or item['condition']==row['id']),
                '动态交通位置或条件错配')
        n = len(records)*3
        require(slots[n:n+3]==[(slot,cid,k,None,None) for k,slot in enumerate(pos,1)],'关闭台账结果或重复号漂移')
        counts[row['cases'][0][:6]] += 1
        records.append(dict(condition=row['id'],cid=cid,positions=pos,clause=row['clause'],source=key))
    require(not any(docs.values()) and counts=={f'S04-{k:02d}':n for k,n in enumerate(
            [88,78,145,40,60,20,26],1)} and [s[0] for s in slots]==list(range(1804,3175)),
            '专项组数或位置有遗漏、重复')
    return counts,records


def check(closed,folder):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '须为已关闭副本')
    state = closed/'S/runs/tad-sim'
    rows,scope,*_ = approved(state)
    db = state/'batches.sqlite'
    stamp = digest_file(db)
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1',uri=True)) as con:
        slots = con.execute("""SELECT s.slot,s.cid,s.rep,s.result,f.seal FROM slots s
          JOIN batches b ON b.id=s.batch JOIN conditions c ON c.config=b.config AND c.cid=s.cid
          LEFT JOIN formal_scenes f ON f.batch=s.batch AND f.cid=s.cid
          WHERE b.stage='formal' AND s.kind='original' AND json_extract(c.data,'$.category')='S04'
          ORDER BY s.slot""").fetchall()
    docs,stamps = {},{}
    require(not any(eligible(r,scope) for r in rows if r['category']=='S04'),'正式准入已变化')
    for key in sorted({source(r) for r in rows if r['category']=='S04'}):
        path = folder/(key+'-check-4092.json')
        stamps[key] = digest_file(path)
        data = json.loads(path.read_bytes())
        require(data['plan']==PLAN and data['source']==closed.name and data['formal_executed']==0,
                '预检与冻结计划或关闭来源错配')
        if key=='follow-reference':
            require(data['previous']==digest_file(folder/'follow-verified.json'),'直道跟车原件漂移')
        docs[key] = {v['cid']:v for v in data['records']}
        require(len(docs[key])==len(data['records']),'重复条件')
    counts,records = join(rows,slots,docs)
    require(stamp==digest_file(db),'关闭台账变化')
    return dict(source=closed.name,ledger=stamp,plan=PLAN,groups=counts,records=records,evidence=stamps,
                scope='只核实各条件对应的局部预检材料与原位置。正式准入、运行和判定均未完成。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2))
