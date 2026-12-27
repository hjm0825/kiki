"""从关闭台账、选样和原生重开记录独立重算分段覆盖。不会读入当前代码推断旧档可用范围。"""
from collections import Counter
import json

from formal import BATCH,digest,require
from formal_archive import ReadLedger,lineage
from representative import CHANGE,SOURCE,read
from representative_guard import events


def check_rechecks(rows,fixed,history):
    """直接由原件重建普通补测清单，独立对照各段签发与派车前登记。"""
    groups={g['cid']:g for g in fixed['groups']}
    original={r['slot']:r for r in rows if r['kind']=='original'}
    by_slot={r['slot']:r for r in rows}
    expected={}
    for r in rows:
        n=r['slot']
        if r['kind']!='retest' or n<=4107:
            continue
        parent=by_slot[r['retest_of']]
        if (parent['result'] or {}).get('halt'):
            continue  # 停派补测由 verify_retests 和 verify_repairs 逐条核验。
        cid=r['cid']
        g=groups.get(cid)
        require(g and r['side']==0 and r['rep']==1 and parent['slot']==g['slots'][0]
                and parent['kind']=='original' and r['data']==g['condition'] and digest(r['data'])==cid
                and not any(x['cid']==cid and x['slot']<n and x['kind']!='original' for x in rows),
                '代表补测来源错配或重复')
        status=parent['result']['algorithm']
        require(status in ('未触发','证据不足'),'普通补测原因不在批准范围')
        refs=[]
        for i in range(3):
            x=original[g['first']+i]
            v=x['result']
            require(x['cid']==cid and x['rep']==i+1 and x['side']==0 and v and v.get('run_id')
                    and v['condition']==cid and v['algorithm']==status
                    and v['triggered'] is (status=='证据不足')
                    and not v.get('actual_failures') and not v.get('rejected')
                    and v['executed'] is True and v['locked'] is True and v['platform']=='通过'
                    and v['audit']=='verified' and v.get('storage') and not v.get('halt')
                    and not v.get('drift') and not v['outcome']['collision'],'补测原件不完整')
            refs.append(dict(slot=x['slot'],rep=i+1,token=v['run_id'],result=digest(v),reason=v['reason']))
        require(len({p['token'] for p in refs})==3,'补测原件不是三次独立初始化')
        expected[n]=dict(slot=n,original=parent['slot'],cid=cid,parents=refs,
                         trigger=r['data']['trigger'],purpose=f'三次均{status}，按原条件独立补测一次')
    actual={}
    for ticket,log in history:
        registrations=[i for i,v in enumerate(log) if v['event']=='同条件补测登记']
        if not registrations:
            require(not ticket.get('new_rechecks') or not any(v['event']=='开始' for v in log),
                    '已开始的普通补测未登记')
            continue
        i=registrations[0]
        items=log[i]['records']
        require(len(registrations)==1 and items and items==ticket.get('new_rechecks')
                and [v['slot'] for v in items]==ticket['queue'] and ticket['next']==items[0]['slot']
                and ticket['selection']==digest(fixed) and not any(v['event']=='开始' for v in log[:i]),
                '普通补测准入凭证或登记顺序异常')
        for v in items:
            require(v['slot'] not in actual and v['cid'] in ticket['scope'],'重复登记或跨段补测')
            actual[v['slot']]=v
    require(expected==actual,'台账、补测登记和三次原件不一致')
    return sorted(expected)


def registered(out):
    for state in lineage(out/'S/runs/tad-sim',out.parents[1]):
        root=state.parents[2]
        # 103 及其祖先使用旧流程的空标记，之后每段都须能读回完整凭证。
        if root==SOURCE:
            return
        require((root/'prepare').is_file() and (root/'prepare').stat().st_size,'代表段缺少准入凭证')
        ticket=read(root/'prepare')
        log=events(root)
        if ticket.get('new_rechecks') or any(e['event']=='同条件补测登记' for e in log):
            require(ticket==read(root/'dispatch')==read(root/'deployment.json')['ticket'],
                    '补测派车凭证不一致')
            yield ticket,log
    raise ValueError('代表补测缺少位置 103 的来源')


def verify_followup(fixed,rows,reports):
    """从全部选中条件反查应登记而未登记的补测，不能只遍历已有附加位置。"""
    by_slot={r['slot']:r for r in rows}
    overview=reports['基线总览']['representative']
    sections=reports['九类专项']
    groups={v['first']:v for v in overview['investigations']}
    require(len(groups)==len(overview['investigations']),'缺证追查重复登记')
    pending=[]
    expected=set()
    for g in fixed['groups']:
        first=g['first']
        original=[by_slot[first+j] for j in range(3)]
        invalid=[]
        for r in original:
            v=r['result']
            if v and (v['platform']!='通过' or not v.get('triggered') or
                      v['algorithm'] in {'未触发','待判定','证据不足','场景无效','执行中断'}):
                invalid.append(r['slot'])
        if not invalid:
            continue
        expected.add(first)
        row=groups.get(first)
        extra=[r for r in rows if r['cid']==g['cid'] and r['kind']!='original']
        missing=sorted(r['slot'] for r in original+extra if r['result'] is None)
        if missing:
            state='仍有待执行位置'
        elif extra:
            ok=any(v['result'].get('triggered') and v['result']['platform']=='通过' and
                   v['result']['algorithm'] in ('失败','通过') for v in extra)
            state='追加实录已有触发，保留原判' if ok else '追加后仍未核清'
        elif len(original)==3 and {x['result']['algorithm'] for x in original} in (
                {'未触发'},{'证据不足'}) and all(x['result']['platform']=='通过'
                and not any(x['result'].get(k) for k in ('halt','drift','rejected','actual_failures'))
                for x in original):
            state=f"三次均{original[0]['result']['algorithm']}，待补测"
            pending.append(first)
        else:
            state='仍待追查'
        require(row and row['cid']==g['cid'] and row['original']==invalid and row['state']==state
                and row['category']==g['condition']['category'] and row['pending']==missing
                and row['trigger']==g['condition']['trigger'] and row['evidence']==g['condition']['evidence']
                and row['retests']==sorted(r['slot'] for r in extra if r['kind']=='retest')
                and row['diagnostics']==sorted(r['slot'] for r in extra if r['kind']=='diagnostic'),
                '缺证组的原始、诊断、补测或待办不一致')
    require(set(groups)==expected,'缺证组未完整追查')
    selected=set(fixed['positions']['首段待准入'])
    static=Counter()
    for k,s in sections.items():
        data=s['representative']
        require(data['investigations']==[x for x in overview['investigations'] if x['category']==k],
                '专项与总表追查清单不一致')
        if k not in ('S01','S02'):
            continue
        actual={}
        for item in data['static_receipts']:
            key=(item['slot'],item['target'])
            require(key not in actual and key[0] in selected,'重复目标或非选样静障')
            actual[key]=item
        seen=set()
        for n in selected:
            r=by_slot[n]
            v=r['result']
            if r['data']['category']!=k or not v:
                continue
            for target,entry in (v.get('review') or {}).get('objects',{}).items():
                seen.add((n,target))
                rec=actual.get((n,target))
                require(rec and rec['token']==v['run_id'] and rec['triggered']==v.get('triggered')
                        and rec['first_stop_ms']==v['review'].get('frames',{}).get('stopped')
                        and rec['final_low_since_ms']==v['review'].get('final_low_since')
                        and rec['visible_ms']==entry.get('visible') and rec['forwarded_ms']==entry.get('forwarded')
                        and rec['clearance_lower_m']==entry.get('clearance_lower_m'),'静障触发与目标回读不符')
                static['targets']+=1
                static['without_forwarding']+=int(rec['forwarded_ms'] is None)
        require(seen==actual.keys(),'静障回读多报')
    return dict(investigations=len(groups),awaiting_recheck=pending,static=dict(static))


def verify(out,rows,reports):
    from probes.formal_delivery import counts
    fixed=read(CHANGE/'representative/selection.json')
    ticket=read(out/'prepare')
    issued=read(out/'dispatch')
    require(issued==ticket==read(out/'deployment.json')['ticket']
            and ticket['selection']==digest(fixed) and fixed['batch']==BATCH,'关闭批次与选样凭证')
    first=set(fixed['positions']['首段待准入'])
    later=set(fixed['positions']['待接入'])
    deferred=set(fixed['positions']['延期'])
    positions=first|later
    history=set(fixed['positions']['实跑']+fixed['positions']['缺口'])
    require(len(positions)==311 and len(deferred)==3363 and len(history)==352 and
            positions|deferred|history==set(range(1,4027)),'代表集、历史与延期合计')
    with ReadLedger(out/'S/runs/tad-sim').transaction() as db:
        bound={}
        for cid,data,seal in db.execute('SELECT cid,data,seal FROM formal_scenes WHERE batch=?',(BATCH,)):
            raw=json.loads(data)
            require(digest(raw)==seal and raw['frozen_cid']==cid and cid not in bound,'场景实际登记')
            bound[cid]=seal
    seen={}
    for e in events(out):
        if e['event']=='专项重开':
            cid=e['entry']['frozen_cid']
            require(cid not in seen and (cid not in bound or bound[cid]==digest(e['entry'])),'重开证明不一致')
            seen[cid]=e['entry']
    require(set(seen)==(set(ticket['reopen']) if ticket.get('stage_index') else set()),'专项重开遗漏')
    if 'stage_index' in ticket:
        missing={n:v['reasons'] for v in ticket['blocked'] for n in v['slots']}
        require(len(missing)==ticket['waiting_for_integration'] and set(missing)<=later
                and all(missing.values()), '未接入位置缺依据')
    else:
        missing={n:['本次部署仅限 S01、S02'] for n in later}
    def check(items,summary):
        by_id={r['slot']:r for r in items if r['kind']=='original'}
        selected=[r for n,r in by_id.items() if n in positions]
        done={r['slot'] for r in selected if (r['result'] or {}).get('executed')}
        waiting=positions.intersection(by_id)-done
        connected={r['slot'] for r in selected if r['cid'] in bound}
        preflight={r['slot'] for r in selected if r['cid'] in seen}
        require(done<=connected and not set(missing).intersection(preflight|connected),'实跑和待接入交叠')
        expected={'实跑':sorted(done),'已绑定待跑':sorted(connected-done),
                  '专项重开待绑定':sorted(preflight-connected),'待接入':sorted(waiting.intersection(missing)),
                  '待原生预检':sorted(waiting-connected-preflight-set(missing))}
        view=summary['access']
        require(summary['selected']==counts(selected) and
                summary['historical']==counts([by_id[k] for k in sorted(history.intersection(by_id))])
                and summary['deferred']==len(deferred.intersection(by_id))
                and all(by_id[k]['result'] is None for k in deferred.intersection(by_id))
                and summary['pending_first']==sorted(first.intersection(waiting))
                and summary['pending_later']==sorted(later.intersection(waiting))
                and view['positions']==expected and view['stage_index']==ticket.get('stage_index')
                and view['reasons']=={str(n):missing[n] for n in expected['待接入']},
                '历史、延期或已接入位置与报告不符')
        return Counter({k:len(v) for k,v in expected.items()})
    overall=check(rows,reports['基线总览']['representative'])
    total=Counter()
    for cat,section in reports['九类专项'].items():
        total.update(check([r for r in rows if r['data']['category']==cat],section['representative']))
    require(total==overall and sum(total.values())==311,'专项汇总与总表不符')
    rechecks=check_rechecks(rows,fixed,registered(out))
    by_slot={r['slot']:r for r in rows}
    def cause(n):
        return by_slot[by_slot[n]['retest_of']]['result']['algorithm']
    return dict(positions=dict(total),deferred=len(deferred),stage_index=ticket.get('stage_index'),
                untriggered_rechecks=[n for n in rechecks if cause(n)=='未触发'],
                insufficient_rechecks=[n for n in rechecks if cause(n)=='证据不足'],
                **verify_followup(fixed,rows,reports))
