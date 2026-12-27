"""整组未触发或缺证的同条件追查。普通补测独立编号，停派修复沿用独立凭证。"""
import json

from formal import BATCH,digest,require


def reason(db,cid,group):
    require(cid==group['cid']==digest(group['condition']),'补测条件身份错配')
    rows=list(db.execute("""SELECT slot,rep,result FROM slots WHERE batch=? AND cid=?
                        AND side=0 AND kind='original' ORDER BY rep""",(BATCH,cid)))
    parents=[]
    status=None
    for r in rows:
        value=json.loads(r['result'] or 'null')
        if not value or value.get('algorithm') not in ('未触发','证据不足'):
            return
        status=status or value['algorithm']
        require(value['algorithm']==status and value.get('triggered') is (status=='证据不足')
                and value['executed'] is True and value['locked'] is True
                and value['platform']=='通过' and value['audit']=='verified' and value.get('storage')
                and not value.get('actual_failures') and not value.get('rejected')
                and not value.get('halt') and not value.get('drift') and not value['outcome']['collision']
                and value['condition']==cid and value['run_id'] and db.execute(
                    'SELECT 1 FROM attempts WHERE slot=? AND id=? AND result=?',
                    (r['slot'],value['run_id'],r['result'])).fetchone(),'补测原件或安全状态不完整')
        parents.append(dict(slot=r['slot'],rep=r['rep'],token=value['run_id'],result=digest(value),
                            reason=value['reason']))
    require(len(parents)==len({p['token'] for p in parents})==3 and
            [(p['slot'],p['rep']) for p in parents]==[(group['first']+i,i+1) for i in range(3)]
            and group['slots'] and group['slots'][0] in {p['slot'] for p in parents},
            '普通补测必须具备完整三次独立初始化')
    return dict(original=group['slots'][0],cid=cid,parents=parents,
                trigger=group['condition']['trigger'],purpose=f'三次均{status}，按原条件独立补测一次')


def requests(db,scope):
    """仅处理已绑定、三次判定相同且没有附加记录的缺证组。"""
    selected=db.execute("""
        SELECT s.cid FROM slots s JOIN formal_scenes f ON f.batch=s.batch AND f.cid=s.cid
        WHERE s.batch=? AND s.side=0 GROUP BY s.cid
        HAVING count(*)=3 AND sum(s.kind='original')=3
           AND count(DISTINCT json_extract(s.result,'$.algorithm'))=1
           AND sum(json_extract(s.result,'$.algorithm') IN ('未触发','证据不足'))=3
        ORDER BY min(s.slot)""",(BATCH,)).fetchall()
    last=db.execute('SELECT max(slot) FROM slots').fetchone()[0]
    result=[]
    for cid, in selected:
        if cid not in scope:
            continue
        why=reason(db,cid,scope[cid])
        require(why and last>=4026,'补测依据或全量计划缺失')
        result.append(dict(why,slot=last+1+len(result)))
    return result


def issue(db,scope,planned):
    """只在已获准的副本事务中写新槽位和关系。重复或失效的申请整个回滚。"""
    require(planned and planned==requests(db,scope) and
            not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),
            '普通补测签发内容变化或存在未决运行')
    for item in planned:
        target=db.execute("""INSERT INTO slots(batch,cid,side,rep,kind)
                          VALUES(?,?,0,1,'retest')""",(BATCH,item['cid'])).lastrowid
        require(target==item['slot']>4026,'补测位置并发变化')
        db.execute('INSERT INTO retests(slot,original) VALUES(?,?)',(target,item['original']))
        check_link(db,target,scope)


def check_link(db,n,scope):
    row=db.execute("""SELECT s.cid,s.rep,t.original,s.side FROM slots s JOIN retests t ON t.slot=s.slot
            WHERE s.batch=? AND s.slot=? AND s.kind='retest' AND NOT EXISTS (
                SELECT 1 FROM formal_repairs WHERE retry=s.slot)""",(BATCH,n)).fetchone()
    require(row and n>4026 and row['cid'] in scope and row['rep']==1 and row['side']==0,
            '未授权的普通补测或跨段')
    cid=row['cid']
    why=reason(db,cid,scope[cid])
    require(why and why['original']==row['original'] and db.execute(
            """SELECT count(*) FROM slots WHERE batch=? AND cid=? AND kind!='original'
                       AND slot<=?""",(BATCH,cid,n)).fetchone()[0]==1,
            '重复补测、来源错位或无同一条件的三次缺证依据')
    return dict(why,slot=n)
