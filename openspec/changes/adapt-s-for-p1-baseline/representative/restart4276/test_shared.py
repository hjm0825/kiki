"""4276 原始拒绝回放及重启、订阅者归属、回读负例。不生成车辆证据。"""
from copy import deepcopy
from pathlib import Path
import pytest
from formal import digest
from restart3945.test_identity import O,N,D,U,raw,lp,identity,dual,context,controlled,dual_observations

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
REJECT=lp.read(ROOT/'S/runs/s-q11-v66j_8rv/S/runs/tad-sim/runs/1203a2c8e4204101a8d750908cf80d2e/lp-rejection.json')
PAIR=REJECT['observations']['raw']
I=lp.INPUT
V=lp.OUTPUT[1]
PEERS=[row for row in PAIR['primary'][I] if row[1]!=lp.LP]
A,B,C=[r[2] for r in PEERS]


def baseline():
    return {k:sorted([['/',lp.LP,O[k][0],kind]]+(deepcopy(PEERS) if k==I else []))
            for k,kind in identity.TYPES.items()}


def union(mode='named',source=-1):
    value=raw(source)
    for side in value:
        value[side][I].extend(deepcopy(PEERS))
    if mode in ('unknown','both'):
        for row in value['fresh'][I]:
            if row[2] in (A,B):
                row[:2]=identity.UNKNOWN
    if mode=='missing':
        value['fresh'][I]=[r for r in value['fresh'][I] if r[2]!=A]
    if mode in ('input','result','both','trajectory'):
        topic={'input':I,'result':V,'both':V,'trajectory':U}[mode]
        next(r for r in value['fresh'][topic] if r[2]==N[topic][0])[:2]=identity.UNKNOWN
    if mode=='undiscovered':
        value['fresh'][U]=[]
    if mode=='no_outputs':
        value['fresh'][V]=value['fresh'][U]=[]
    for side in value:
        for v in value[side].values():v.sort()
    return value


def test_replay_4276_rejection_with_observed_primary_as_offline_reference():
    before=REJECT['process']['sent']['before']
    assert REJECT['version']==identity.VERSION and 'baseline' not in REJECT['process']['sent']
    assert not REJECT['accepted'] and not REJECT['requested'] and REJECT['ms']==38150
    assert [r[1] for r in PEERS]==['c1_control','local_decision_node','tad_t100_runtime']
    with pytest.raises(ValueError,match='混代'):
        identity.Identity(before).observe(PAIR)
    # 原车没有采集重启前共享基准，此处仅构造离线对照，不能补作车证。
    gate=identity.Identity(before,deepcopy(PAIR['primary']))
    g=gate.observe(PAIR)
    assert not g['joint'] and not g['pending'] and not g['peer_missing'] and not gate.published
    assert g['peer_pending']==[['fresh',I,A],['fresh',I,B]]
    assert g['unconfirmed_outputs']==list(lp.OUTPUT) and not gate.requested
    assert all(identity.blocked(g,{topic:[{}]}) for topic in lp.OUTPUT)


@pytest.mark.parametrize('mode',['unknown','both','missing','input','result','trajectory','undiscovered','no_outputs','named'])
def test_isolation_with_late_resolution(mode):
    gate=identity.Identity(O,baseline())
    for _ in range(4):
        g=gate.observe(union(mode))
        assert g['joint']==(mode=='named')
        assert bool(g['peer_missing'])==(mode=='missing')
        assert bool(g['peer_pending'])==(mode in ('unknown','both'))
        assert bool(g['pending'])==(mode in ('both','result','input','trajectory'))
        for k in lp.OUTPUT:
            assert identity.blocked(g,{k:[{}]})==(bool(g['pending']) or mode=='no_outputs' or
                                                    (mode=='undiscovered' and k==U))
    assert gate.observe(union())['joint']


@pytest.mark.parametrize('case',['unknown','old','duplicate','new_type','gid','lp_namespace','cross_topic','lost_lp',
                                  'third_party','empty','duplicate_name','cross_role','missing_topic','non_list'])
def test_invalid_baseline(case):
    b=baseline()
    a=b[I][0]
    if case=='unknown':a[:2]=identity.UNKNOWN
    if case=='old':a[2]=O[I][0]
    if case=='duplicate':b[I].append(a)
    if case=='new_type':a[-1]='x'
    if case=='gid':a[2]='0'*48
    if case=='lp_namespace':a[:2]=['/other',lp.LP]
    if case=='cross_topic':a[2]=O[U][0]
    if case=='lost_lp':b[U]=[]
    if case=='third_party':b[V].append(['/', 'x','f'*48,identity.TYPES[V]])
    if case=='empty':b[I]=[r for r in b[I] if r[1]==lp.LP]
    if case=='duplicate_name':a[1]=PEERS[1][1]
    if case=='cross_role':a[1]=lp.LP
    if case=='missing_topic':del b[V]
    if case=='non_list':b[I]=tuple(b[I])
    with pytest.raises(ValueError):identity.Identity(O,b)


@pytest.mark.parametrize('case',['alias','type','loss','duplicate','name','mixed','added','other','other_unknown',
                                 'cross','old','new','foreign','resolved_back','primary_back','changed_gid',
                                 'wrong_ns','old_unknown','fresh_old','new_as_peer','reuse','unresolved_loss'])
def test_fail_closed(case):
    state=identity.Identity(O,baseline())
    state.observe(union('unknown' if case=='unresolved_loss' else 'named'))
    graph=union()
    one=graph['fresh'][I]
    a=next(r for r in one if r[2]==A)
    if case=='alias':a[2]=B
    if case=='type':a[-1]='x'
    if case in ('loss','unresolved_loss'):one.remove(a)
    if case=='duplicate':one.append(a)
    if case=='name':a[1]='other'
    if case=='mixed':a[0]=identity.UNKNOWN[0]
    if case=='added':one.append(['/','extra','d'*48,a[-1]])
    if case=='other':one.append(['/',lp.LP,'d'*48,a[-1]])
    if case=='other_unknown':one.append([*identity.UNKNOWN,'d'*48,a[-1]])
    if case=='cross':graph['fresh'][V][0][2]=A
    if case=='old':a[2]=O[I][0]
    if case=='new':a[2]=N[I][0]
    if case=='foreign':graph['fresh'][U][0][1]='intruder'
    if case=='resolved_back':a[:2]=identity.UNKNOWN
    if case=='primary_back':next(r for r in graph['primary'][I] if r[2]==B)[:2]=identity.UNKNOWN
    if case=='changed_gid':a[2]='b'*48
    if case=='wrong_ns':a[0]='/other'
    if case=='old_unknown':next(r for r in graph['primary'][U] if r[2]==O[U][0])[:2]=identity.UNKNOWN
    if case=='fresh_old':graph['fresh'][U].append(['/',lp.LP,O[U][0],identity.TYPES[U]])
    if case=='new_as_peer':next(r for r in one if r[2]==N[I][0])[1]='c1_control'
    if case=='reuse':a[1]=lp.LP
    with pytest.raises(ValueError):state.observe(graph)


def sequence(mode='unknown'):
    sent,off,start,end=context()
    sent.update(baseline=baseline())
    events=dict(sent=sent,offline=off,starting=start,online=end)
    state=identity.Identity(O,sent['baseline'])
    steps=[]
    for i,t in enumerate([1150,1200,1250]):
        g=union('named' if i else mode)
        status=state.observe(g)
        v=dict(ms=t,version=identity.SHARED_VERSION,raw=g,old_pid=sent['old_pid'],domain=95,
               new_pid=end['new_pid'],new_start=10,requested=i>0,**status)
        if i:v['recheck']=deepcopy(g)
        if i==2:v['confirmed']=dict(raw=deepcopy(g),**deepcopy(status))
        steps.append((t,v))
    return events,steps


def replay(events,steps,outputs=()):
    sent,off,start,end=events.values()
    state=identity.Identity(O,sent['baseline'])
    for t,g in steps:
        dual.verify_sample(sent,off,start,g,t,end if t==end['ms'] else None,state=state)
        if t==1150 and identity.blocked(g,{k:[{}] for k in outputs}):
            raise ValueError('未核实规划输出')


def review(events,steps,outputs=()):
    rows=[dict(ms=t,process=dict(graph=g),lp_outputs=outputs if t==1150 else []) for t,g in steps]
    return dual_observations(rows,events,dict(count=len(steps),digest=digest(steps)),formal_run=True)


@pytest.mark.parametrize('mode',['unknown','missing','input','both','trajectory','result','undiscovered','no_outputs'])
@pytest.mark.parametrize('outputs',[(),(U,),(V,),(U,V)])
def test_two_reviewers_with_outputs(mode,outputs):
    events,steps=sequence(mode)
    reject=bool(outputs) and (mode in ('input','both','trajectory','result','no_outputs') or
                                   (mode=='undiscovered' and U in outputs))
    if reject:
        for f in (review,replay):
            with pytest.raises((AssertionError,ValueError),match='未核实规划输出'):f(events,steps,outputs)
    else:
        replay(events,steps,outputs)
        r=review(events,steps,outputs)
        assert r['request_ms']==1200 and r['online_ms']==1250 and r['baseline']==digest(baseline())
        assert r['peer_wait_ms']==([1150] if mode in ('unknown','missing','both') else [])


@pytest.mark.parametrize('case',['baseline','request','joint','omit','replace','substitute','new_peer','downgrade',
                                 'back','recheck','final','old_in_fresh','omit_raw','filter','no_baseline',
                                 'type','extra','missing','hidden_output','confirmed_role'])
def test_two_reviewers_reject_rehashed_edits(case):
    events,steps=sequence()
    sent=events['sent']
    a,b,c=(g for t,g in steps)
    if case=='baseline':sent['baseline'][I][0][2]='e'*48
    if case=='request':a['requested']=True
    if case=='joint':a['joint']=True
    if case=='omit':a['peer_pending']=[]
    if case=='replace':a['peer_pending']=a['peer_pending'][:1]
    if case=='substitute':a['raw']['fresh'][I][-1][2]=N[I][0]
    if case=='new_peer':b['raw']['fresh'][I][0][1]='foreign'
    if case=='downgrade':a['version']=identity.VERSION
    if case=='back':c['raw']=union('unknown')
    if case=='recheck':b['recheck']=union('missing')
    if case=='final':c['confirmed']['raw']=union('unknown')
    if case=='old_in_fresh':c['confirmed']['raw']['fresh'][U][0][2]=O[U][0]
    if case=='omit_raw':del b['raw']['primary'][U]
    if case=='filter':b['raw']['primary'][I].pop()
    if case=='no_baseline':del sent['baseline']
    if case=='type':a['raw']['fresh'][I][-1][-1]='other'
    if case=='extra':b['raw']['fresh'][I].append(['/','extra','d'*48,identity.TYPES[I]])
    if case=='missing':a['peer_missing']=[A]
    if case=='hidden_output':a['unconfirmed_outputs']=[V]
    if case=='confirmed_role':c['confirmed']['peer_pending']=[['fresh',I,A]]
    for f in (review,replay):
        with pytest.raises((ValueError,AssertionError,KeyError,TypeError)):f(events,steps)


def test_repeat_restart_and_actual_step_limit(tmp_path,monkeypatch):
    rt,r,pair,requests=controlled(tmp_path,monkeypatch)
    r.sent.update(baseline=baseline())
    pair.update(union('unknown'))
    for _ in range(300):
        g=r.step(rt)['graph']
        assert g['peer_pending'] and not g['joint'] and not requests
        rt.sim_ms+=50
    assert rt.sim_ms==16150
    pair.update(union())
    with pytest.raises(ValueError,match='代次未证实'):r.step(rt)
    refused=lp.read(rt.run_dir/'lp-rejection.json')
    assert not refused['requested'] and refused['prior']['ms']==16100 and not requests
    assert refused['version']==identity.SHARED_VERSION and refused['process']['sent']['baseline']==baseline()
    with pytest.raises(ValueError,match='已拒绝'):r.step(rt)
    with pytest.raises(ValueError):r.spawn(rt)
    other=identity.Identity(O,baseline())
    assert not other.known and not other.published and not other.requested and other.observe(union())['joint']


def test_runtime_only_authenticates_after_all_confirmed(tmp_path,monkeypatch):
    rt,r,pair,requests=controlled(tmp_path,monkeypatch)
    r.sent.update(baseline=baseline())
    for name in ('missing','unknown','named'):
        pair.update(union(name))
        if name=='missing':
            # A、B 都尚未发现。下步二者首次出现占位符，不能让已具名的 B 回退。
            pair['fresh'][I]=[r for r in pair['fresh'][I] if r[2]!=B]
        v=r.step(rt)['graph']
        assert v['joint']==v['requested']==(name=='named')
        assert requests==([N] if name=='named' else [])
        rt.sim_ms+=50
    pair.update(union('unknown'))
    with pytest.raises(ValueError):r.step(rt)
    evidence=lp.read(rt.run_dir/'lp-rejection.json')
    assert evidence['requested'] and not evidence['accepted'] and evidence['prior']['ms']==1250
