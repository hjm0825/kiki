"""Q28.2 按独立的核查清单逐组保留未执行原因。原始 82 组的依据及摘要不变。"""
from collections import Counter
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

from formal import APPROVAL, BATCH, PLAN, digest, require
from formal_gate import ARCHIVE, DOCS, PILOT, REVIEWS
from probes.pilot_stats import fingerprint as recording_fingerprint
from recording_storage import logs, open_log
from release_store import fingerprint, digest_file


SELECTION='c7dda35cf16c5d099a897d7be5dc132304c30f5843f1a109370a073658ca3eab'
PROOF='ba94ba458c091d515569476507b3d16f743215f6f5530fb9d1935b65f5a94daf'
MODULE='S/runs/tad-sim/modules/P1_Planning'
MOVE='move_base/src/move_base.cpp'
GP='route_planner/core/src/planner.cpp'
LAUNCH='p1_planning/launch/planning.launch.py'
ROUTE='sta_nav_srvs/srv/GetRoutePath.srv'
ACTION='move_base_msgs/action/MoveBase.action'

# 这里列的是不可表达的必备前提。停车、感知缺帧、重规划等相邻行为须另外执行。
BASIS={
    'traffic':dict(clause=['Q23.7'],owner='P1.0.0 move_base',
        reason='区域回调仅按 point.x 推定区域编号。相同编号的错车、错请求、过期、旧地图和旧业务版本没有独立校验。上层放行只比较 point.x，回显原文不能证明校验。',
        source=[(MOVE,754,811),(MOVE,935,951)],plan=[1268,1273],pilot=[13,14]),
    'area':dict(clause=[f'Q25.{i}' for i in range(1,7)],owner='P1.0.0 正式启动链及区域接入',
        reason='正式链没有独立 obs_check 规则入口。旧区域读取仅认 check 和 nocheck。三份试跑可见 obs_check 要素与对象输入，但旧交叉检查区域数为零。基础避碰不能证明规定规则生效。',
        source=[(LAUNCH,51,116),('route_map_server/src/map_parser.cpp',365,385),
                (MOVE,972,989),(MOVE,1082,1159),(MOVE,1606,1614)],plan=[1313,1328],pilot=[20,21,28]),
    'proposal':dict(clause=['Q26.4','Q26.5'],owner='P1.0.0 任务与全局重规划',
        reason='阻塞后自动申请替换路径，接口没有待审候选、对应授权、拒绝或暂缓及候选失效的状态和回执。保留自动替换及失败保护的其他用例。',
        source=[(ACTION,1,11),(ROUTE,1,14),(MOVE,255,319),(MOVE,2646,2675),(MOVE,2714,2722),(MOVE,3284,3293)],
        plan=[1345,1346,1354,1356],pilot=[22,23,24]),
    'closure':dict(clause=['Q26.6','Q26.7'],owner='P1.0.0 任务与道路阻塞管理',
        reason='每次请求读取路线图。GP 按值接收图，仅 type 11 重规划按点云调高本次图中边的权重。无跨任务封路记录及按记录人工解封入口。试跑等待日志只说明计时分支。',
        source=[(ACTION,1,11),(ROUTE,1,14),(MOVE,255,319),(MOVE,2714,2722),(MOVE,3284,3293),
                ('route_planner/src/route_planner.cpp',756,802),(GP,441,444),(GP,833,835),(GP,1503,1524)],
        plan=[1347,1348,1352],pilot=[22,23,24]),
    'locate':dict(clause=['Q27.2'],owner='P1.0.0 定位切换回执',
        reason='切换控制只按 point.x 更新放行布尔值，无本次访问身份匹配。仅缺失错误访问回执校验，不推及超时、迟到、质量异常等其他用例。',
        source=[(MOVE,279,280),(MOVE,953,970),(MOVE,1825,1834)],plan=[1369],pilot=[]),
    'confirm':dict(clause=['Q27.9'],owner='P1.0.0 三级恢复确认',
        reason='暂停回调只处理布尔信号，继续回调忽略整条消息，不能识别本次与旧的人机恢复确认。C1 的执行租约仍单独实测。',
        source=[(MOVE,741,752),(MOVE,895,923)],plan=[1376],pilot=[])}


def select(plan):
    require(len(plan['conditions'])==1342 and len(plan['slots'])==4026,'完整计划分母')
    groups=[]
    for ordinal,r in enumerate(plan['conditions'],1):
        p=r['params']
        if r['clause']=='Q27.2' and p.get('failure')!='错误访问回执':
            continue
        if r['clause']=='Q27.9' and p.get('invalid')!='旧确认回执':
            continue
        key=next((k for k,basis in BASIS.items() if r['clause'] in basis['clause']),None)
        if not key:
            continue
        cid=digest(r)
        offset=3*(ordinal-1)
        positions=plan['slots'][offset:offset+3]
        require(positions==[dict(slot=offset+j,rep=j,seed=r['seed'],cid=cid,id=r['id']) for j in (1,2,3)],
                '未执行位置与冻结条件不一致')
        groups.append(dict(category=r['category'],cid=cid,ordinal=ordinal,id=r['id'],clause=r['clause'],
                           trigger=r['trigger'],basis=key,slots=[item['slot'] for item in positions]))
    require(len(groups)==82 and digest([r['cid'] for r in groups])==SELECTION,'能力缺口条件范围发生变化')
    return groups


def pilot_evidence(repo,docs):
    archive=docs/'pilot/archive.json'
    require(digest_file(archive)==ARCHIVE,'试跑档案指纹')
    raw=json.loads(archive.read_bytes())
    reports={path.stem:json.loads(path.read_bytes()) for path in (docs/'pilot/reviews').glob('*.json')}
    require(digest(reports)==REVIEWS,'试跑复核摘要')
    data={}
    for slot in sorted({slot for proof in BASIS.values() for slot in proof['pilot']}):
        token,=[key for key,value in reports.items() if value['slot']==slot]
        report=reports[token]
        path=repo/PILOT/'runs'/token
        require(recording_fingerprint(path)==raw['fingerprints'][token],'佐证录制摘要')
        m=json.loads((path/'manifest.json').read_bytes())
        require(report['audit']=='verified' and not report['gaps'] and report['triggered'] and
                m['pilot']==report['config'] and m['campaign']['slot']==slot and m['run_id']==token
                and m['status']=='complete' and m['recording']=='locked','佐证试跑身份')
        if slot in (20,21,28):
            require(any(b['id']=='S_obs_check_q25_area' and b['name']=='obs_check' and b['type']==1
                        for b in report['business']) and 'LD 收到对象和预测' in report['logs']['first'],
                    '缺少独立区域或对象输入佐证')
            needle='got 0 cross check areas'
        elif slot in (13,14):
            needle='robot_area_id: '+('XXXX' if slot==13 else 's_23')+', msg_id: s_23'
        else:
            needle='of 5000.000000 seconds, and replan globalpath'
        file,=logs(path,'glog/move_base*')
        with open_log(path,file) as stream:
            found=next(((i,line.strip()) for i,line in enumerate(stream,1) if needle in line),None)
        require(found,'缺少对应的试跑原始日志')
        data[str(slot)]=dict(token=token,archive=raw['fingerprints'][token],
                             log=str(file.relative_to(repo)),line=found[0],text=found[1],
                             report=str((docs/'pilot/reviews'/(token+'.json')).relative_to(repo)))
    return data

def material(repo):
    repo=Path(repo).resolve()
    docs=repo/DOCS
    registry=repo/MODULE
    approval=json.loads((docs/'formal/scope-approval.json').read_bytes())
    preflight=docs/'formal/preflight.json'
    require(digest(approval)==APPROVAL and digest_file(preflight)==approval['files']['preflight.json'],
            '正式冻结依据')
    identity=json.loads(preflight.read_bytes())['modules']['planning']['identity']
    raw=gzip.decompress((docs/'conditions/plan.json.gz').read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'冻结清单')
    plan=json.loads(raw)
    require(digest_file(repo/plan['source'])==plan['source_sha256'],'条件原文')
    registration=json.loads((registry/'import.json').read_bytes())
    require(identity['version']=='P1.0.0' and registration['id']==identity['registration'] and
            identity['frozen'] and
            fingerprint(registry/'source',source_tree=True)==identity['source_sha256']==registration['source_sha256']
            and fingerprint(registry/'install')==identity['build_sha256']==registration['build_sha256'],
            'P1 版本、源码或构建产物已变化')
    return plan,identity


def citations(repo,specs):
    registry=repo/MODULE
    basis={}
    for key,spec in specs.items():
        spans=[]
        for name,first,last in spec['source']:
            file=registry/'source/src'/name
            lines=file.read_bytes().splitlines(keepends=True)
            require(first>0 and len(lines)>=last,'接口位置')
            spans.append(dict(path=str(file.relative_to(repo)),first=first,last=last,
                         sha256=hashlib.sha256(b''.join(lines[first-1:last])).hexdigest()))
        basis[key]=dict(spec,source=spans)
    return basis


def build(repo):
    repo=Path(repo).resolve()
    docs=repo/DOCS
    plan,identity=material(repo)
    basis=citations(repo,BASIS)
    groups=select(plan)
    return dict(schema=1,approval=APPROVAL,plan=PLAN,source=plan['source'],source_sha256=plan['source_sha256'],
                planning=identity,denominator=4026,groups=groups,positions=3*len(groups),
                counts=dict(Counter(r['category'] for r in groups)),selection=SELECTION,
                evidence=basis,observations=pilot_evidence(repo,docs))


def _reviewed(proof):
    """只按独立复核的完整摘要选择核查范围，不能由调用方指定位置或条数。"""
    seal=digest(proof)
    if seal==PROOF:
        return SELECTION,246,select
    import formal_direction
    require(seal==formal_direction.PROOF,'已复核的能力缺口依据发生变化')
    return formal_direction.SELECTION,6,formal_direction.select


def reconcile(db,proof):
    """检查所有计划行原位保留。任何运行或已登记场景均禁止用缺口替换。"""
    selection,expected,_=_reviewed(proof)
    require(proof['plan']==PLAN and proof['approval']==APPROVAL and proof['selection']==selection and
            digest([r['cid'] for r in proof['groups']])==selection,'核查范围')
    require(db.execute("SELECT count(*) FROM slots WHERE batch=? AND kind='original'",(BATCH,)).fetchone()[0]==4026,
            '台账分母')
    checked={}
    proof_digest=digest(proof)
    for row in proof['groups']:
        cid=row['cid']
        require(not db.execute('SELECT 1 FROM formal_scenes WHERE batch=? AND cid=?',(BATCH,cid)).fetchone(),
                '不得以未执行覆盖已绑定场景')
        require(not db.execute("SELECT 1 FROM slots WHERE batch=? AND cid=? AND (kind!='original' OR side!=0)",
                               (BATCH,cid)).fetchone(),'条件已有额外位置')
        items=db.execute("""SELECT s.slot,s.rep,s.result,a.id FROM slots s LEFT JOIN attempts a ON s.slot=a.slot
                WHERE s.batch=? AND s.cid=? AND s.kind='original' AND s.side=0 ORDER BY s.slot""",(BATCH,cid)).fetchall()
        require([s[0] for s in items]==row['slots'] and [s[1] for s in items]==[1,2,3],'计划重复号')
        basis=proof['evidence'][row['basis']]
        for slot,rep,previous,ran in items:
            result=dict(algorithm='不支持',platform='待判定',condition=cid,executed=False,
                        owner='算法',component=basis['owner'],basis=row['basis'],unsupported=basis['reason'],
                        reason='按 Q28.2 保留原位置，不重复空跑。'+basis['reason'],
                        proof=proof_digest,triggered=None)
            require(ran is None and (previous is None or json.loads(previous)==result),
                    '不得覆盖已执行尝试、异常或已登记的其他结果')
            checked[slot]=result
    require(len(checked)==expected,'未执行计划位置数量')
    return checked


def ledger_review(state,proof):
    with closing(sqlite3.connect((state/'batches.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        return reconcile(db,proof)


def book(ledger,proof):
    """与 Ledger.unsupported 相同的归属字段。全部位置在一次事务内核查，任一冲突全部回滚。"""
    import fcntl
    from campaign import Ledger
    from ego_config import encode
    from formal import check_plan
    from formal_gate import check_stamp
    from formal_precheck import ledger_positions
    state=ledger.path.parent
    _,_,selector=_reviewed(proof)
    with ledger.path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with ledger.transaction() as db:
            meta,=db.execute("SELECT * FROM batches").fetchall()
            require(meta['id']==BATCH and meta['stage']=='formal','缺口仅限指定正式批次')
            plan=Ledger._read(db,meta['config'])
            candidates,_,rules=check_plan(state,plan)
            require(not ({g['cid'] for g in proof['groups']}&candidates),'不支持依据错误覆盖了借道行为范围')
            facts=json.loads(meta['rules'])
            check_stamp(state,facts['evidence'])
            require(facts==dict(rules,scope=APPROVAL,plan=digest(plan),evidence=facts['evidence']),'批准范围和门限')
            require(not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),'存在未决尝试')
            frozen=json.loads(gzip.decompress((state/'formal-source.gz').read_bytes()))
            ledger_positions(db,frozen['slots'],BATCH)
            require(selector(frozen)==proof['groups'],'计划与缺口不一致')
            checked=reconcile(db,proof)
            changes=0
            for slot,result in checked.items():
                changes+=db.execute("""UPDATE slots SET result=? WHERE batch=? AND slot=? AND cid=?
                        AND result IS NULL AND kind='original'
                        AND NOT EXISTS(SELECT 1 FROM attempts WHERE attempts.slot=slots.slot)""",
                        (encode(result),BATCH,slot,result['condition'])).rowcount
            require(changes in (0,len(checked)) and checked==reconcile(db,proof),'未能完整登记缺口')
            return changes


def record(repo,state,*,direction=False):
    import re
    from campaign import Ledger
    repo=Path(repo).resolve(strict=True)
    state=Path(state).resolve(strict=True)
    root=state.parents[2]
    require(root.parent==repo/'S/runs' and re.fullmatch(r's-q11-[a-z0-9_]{8}',root.name)
            and state==root/'S/runs/tad-sim' and not (root/'after.json').exists()
            and (root/'prepare').exists() and (state/'precheck.json').is_file()
            and (not (root/'dispatch').exists() or (root/'pause').is_file()),
            '只允许在本轮已预检、尚未派发或暂停的正式隔离目录登记')
    from formal_gate import _source
    file=state/'batches.sqlite'
    require(file.is_file() and not file.is_symlink() and file.stat().st_nlink==1 and _source(state)==repo,
            '既有正式隔离台账与准入源')
    if direction:
        import formal_direction
        proof=formal_direction.build(repo)
        name='direction-gaps.json'
    else:
        proof=build(repo)
        name='confirmed-gaps.json'
    require(proof==json.loads((repo/DOCS/'formal'/name).read_bytes()),'缺口凭证与原档不符')
    return book(Ledger(state),proof)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='只读核查未执行依据与正式台账')
    parser.add_argument('repo',type=Path)
    parser.add_argument('--state',type=Path)
    args=parser.parse_args()
    evidence=build(args.repo)
    if args.state:
        ledger_review(args.state.resolve(),evidence)
    print(json.dumps(evidence,ensure_ascii=False,indent=2))
