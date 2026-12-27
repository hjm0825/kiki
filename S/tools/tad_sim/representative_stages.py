"""冻结选样与分段派车。接入范围由真实实现决定，不写回原始 311 个位置。"""
from formal import BATCH, digest, require
from formal_scene import representative_eligible as eligible
from representative import groups
from representative_cases import SEGMENTS, blockers


def inventory(rows, candidates):
    scopes = [{} for _ in SEGMENTS]
    waiting = {}
    positions = set()
    for n, item in groups(rows, candidates).items():
        row, cid = item['condition'], item['cid']
        stage, = [i for i, section in enumerate(SEGMENTS) if row['category'] in section]
        require(not positions.intersection(item['slots']) and n == item['first'] and cid == digest(row)
                and (stage == 0) == (item['stage'] == '首段待准入'), '阶段、位置或身份重叠')
        positions.update(item['slots'])
        if stage:
            require(cid not in candidates, '后段不得复用静障方向例外')
            missing = blockers(row)
            if missing:
                require(not eligible(row, candidates), '仍有阻断却可派发')
                waiting[cid] = dict(category=row['category'], first=n, slots=item['slots'], reasons=missing)
                continue
        require(eligible(row, candidates) and cid not in scopes[stage], '场景未接入或重复')
        scopes[stage][cid] = item
    require(len(positions)==311 and sum(map(len,scopes))+len(waiting)==104, '代表集数量')
    return scopes, waiting


def available(rows, candidates, stage):
    require(type(stage) is int and 0 <= stage < len(SEGMENTS), '阶段选择错误')
    return inventory(rows, candidates)[0][stage]


def schedule(db, rows, candidates):
    """先从未完成原始、诊断和补测独立求段号，再核对实际绑定所决定的派车顺序。"""
    from representative_guard import pending
    scopes, waiting = inventory(rows, candidates)
    stages = {cid:i for i, section in enumerate(scopes) for cid in section}
    require(len(stages)+len(waiting)==104, '跨段条件重复')
    future = list(db.execute('SELECT * FROM slots WHERE batch=? AND result IS NULL ORDER BY slot',(BATCH,)))
    unfinished = {r['cid'] for r in future}
    bound = {r[0] for r in db.execute('SELECT cid FROM formal_scenes WHERE batch=?',(BATCH,))}
    require(all(r['cid'] in stages for r in future if r['kind']!='original') and
            unfinished.intersection(bound) <= stages.keys(), '存在待核实的额外绑定、诊断或补测')
    from representative_recheck import requests
    index=None
    rechecks=[]
    for i,candidate in enumerate(scopes):
        if unfinished.intersection(candidate):
            index=i
            break
        if not unfinished.intersection(bound):
            rechecks=requests(db,candidate)
            if rechecks:
                index=i
                break
    section = {} if index is None else scopes[index]
    priority = pending(db, section)
    queue = pending(db, section, bound_only=False)
    require(set(r['slot'] for r in queue) == {r['slot'] for r in future if r['cid'] in section}
            and bool(queue or rechecks)==(index is not None) and not (queue and rechecks),
            '阶段清单未完整覆盖未执行位置')
    first = (priority or queue or rechecks or [dict(slot=None)])[0]['slot']
    raw = priority[0]['slot'] if priority else (future[0]['slot'] if future else None)
    blocked = sorted(waiting.values(), key=lambda item:item['first'])
    pending_slots = {r['slot'] for r in future}
    selected = [n for scope in scopes for g in scope.values() for n in g['slots']]
    missing = [n for v in blocked for n in v['slots']]
    require(set(missing) <= pending_slots and not set(missing).intersection(selected),
            '已采原始位置不能转为待接入')
    current = sorted(n for g in section.values() for n in g['slots'] if n in pending_slots)
    ready = sorted(pending_slots.intersection(selected))
    return dict(stage_index=index, next=first, full_plan_next=raw, queue=[r['slot'] for r in queue or rechecks],
                new_rechecks=rechecks,
                waiting_for_integration=len(missing), blocked=blocked, available_originals=ready,
                pending_originals=current, selected_executed=311-len(missing)-len(ready),
                reopen=sorted(section.keys()-bound), scope=sorted(section))


def compare(expected, ticket):
    require(all(k in ticket and ticket[k] == v for k,v in expected.items()) and
            type(ticket['stage_index']) is int and expected['next'] is not None,
            '阶段、场景准入或代表位置清单变化')


def authorization(state,row,active,entry):
    """准备与 SDK 启动再验同一份派车票据，禁止旧入口借用后段资格。"""
    from formal import implementation
    from representative import read
    from representative_coverage import SELECTION
    from representative_guard import events, revision
    out=state.parents[2]
    cid=digest(row)
    require(state==out/'S/runs/tad-sim' and out.name.startswith('s-q11-') and
            (out/'deployment.json').is_file() and (out/'dispatch').is_file() and
            (out/'prepare').is_file(),'缺少代表集部署或派车凭据')
    ticket=read(out/'dispatch')
    index=ticket['stage_index']
    require(ticket==read(out/'deployment.json')['ticket']==read(out/'prepare') and
            ticket['out']==out.name and ticket['selection']==SELECTION and ticket['preview_only'] is False
            and ticket['implementation']==implementation()==entry['implementation']
            and ticket['revision']==revision(out/'S') and type(index) is int and index in (1,2)
            and row['category'] in SEGMENTS[index] and active['cid']==cid and cid in ticket['scope']
            and (active['kind']!='original' or active['slot'] in ticket['pending_originals']),
            '代表集后段条件、版本或派车范围不符')
    kind='专项重开' if cid in ticket['reopen'] else '原场景重开'
    matches=[e['entry'] for e in events(out) if e['event']==kind and e['entry']['frozen_cid']==cid]
    require(matches==[entry],'派车前专项或历史重开记录不符')
