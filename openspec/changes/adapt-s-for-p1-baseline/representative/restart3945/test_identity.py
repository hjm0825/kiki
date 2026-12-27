"""只用隔离发现原件和内存时序。反例均不能发布上线，不能写入正式实录。"""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from formal import digest
import representative_lp_restart as lp
import representative_lp_dual as dual
import representative_lp_identity as identity
from recovery_sources import dual_observations

HERE=Path(__file__).resolve().parent
D=lp.read(HERE.parent/'stopped3945/domain-95-20261227T143302+0800.json')
U=lp.OUTPUT[0]
O=D['before']
N=D['after']


def raw(index=-1):
    return deepcopy(D['raw_changes'][index]['raw'])


def test_actual_delay_typed_unchanged_gid_and_legacy_refusal():
    from stopped3945.discovery import frozen_endpoints
    assert '规划输出出现其他发布者' in frozen_endpoints(raw(1)['primary'])['refusal']
    state=identity.Identity(O)
    steps=[state.observe(raw(i)) for i in range(len(D['raw_changes']))]
    assert [v['joint'] for v in steps]==[False,False,False,False,True]
    assert steps[1]['pending']==[['primary',U,N[U][0]]]
    assert not steps[2]['pending'] and steps[-1]['fresh']==N
    assert steps[-1]['primary'][U]==sorted(O[U]+N[U])


@pytest.mark.parametrize('topic',dual.TOPICS)
@pytest.mark.parametrize('side',identity.SIDES)
def test_unresolved_last_required_endpoint_never_authenticates(topic,side):
    g=raw()
    g[side][topic][-1][:2]=identity.UNKNOWN
    state=identity.Identity(O)
    for _ in range(3):
        obs=state.observe(g)
        assert not obs['joint'] and len(obs['pending'])==1
    assert state.observe(raw())['joint']


@pytest.mark.parametrize('case',['named','one_missing','namespace','gid','old','empty','duplicate','foreign',
                                 'wrong_type','other_topic','silent_loss','cross_topic','hidden_consumer','reused',
                                 'old_in_new','unknown_old','absent','one_side','wrong_type_peer','wrong_name_input'])
def test_reject_conflicts_and_loss(case):
    state=identity.Identity(O)
    state.observe(raw(1))
    a=raw()
    src=a['primary'][U]
    dst=a['fresh'][U]
    candidate=src[-1]
    if case=='named':candidate[1]='different_planner'
    elif case=='one_missing':candidate[1]=identity.UNKNOWN[1]
    elif case=='namespace':candidate[0]='/other'
    elif case=='gid':candidate[2]='f'*48
    elif case=='old':candidate[2]=O[U][0]
    elif case=='empty':candidate[2]='0'*48
    elif case=='duplicate':src.append(deepcopy(candidate))
    elif case=='foreign':src.append(['/','other','a'*48,candidate[-1]])
    elif case=='wrong_type':candidate[-1]='other'
    elif case=='other_topic':candidate[2]=O[lp.INPUT][0]
    elif case=='silent_loss':src.pop()
    elif case=='cross_topic':candidate[2]=N[lp.INPUT][0]
    elif case=='hidden_consumer':a['fresh'][lp.INPUT].append(['/','observer',N[U][0],identity.TYPES[lp.INPUT]])
    elif case=='reused':candidate[2]=dst[0][2]='a'*48
    elif case=='old_in_new':dst[0][2]=O[U][0]
    elif case=='unknown_old':src[0][:2]=identity.UNKNOWN
    elif case=='absent':a=raw(0)
    elif case=='one_side':del a['fresh']
    elif case=='wrong_type_peer':dst[0][-1]='something'
    elif case=='wrong_name_input':a['fresh'][lp.INPUT][0][0]='/other'
    with pytest.raises(ValueError):
        state.observe(a)


def test_no_regression_no_leakage_between_restarts():
    a=identity.Identity(O)
    a.observe(raw())
    with pytest.raises(ValueError):
        a.observe(raw(1))
    b=identity.Identity(N)
    assert b.known=={} and b.published=={}
    with pytest.raises(ValueError):
        b.observe(raw())
    with pytest.raises(ValueError):
        duplicate_spawn()


def duplicate_spawn():
    restart=lp.Restart()
    restart.child=NS(pid=9)
    restart.spawn(NS())


def context():
    sent=dict(scope='a'*32,domain=95,old_pid=D['old_pid'],old_start=1,ms=50,before=O)
    off=dict(old_pid=sent['old_pid'],old_start=1,ms=100,pidfd_exit=True,observer_domain=95,observer_init_ns=1)
    start=dict(domain=95,new_pid=D['new_pid'],new_start=10,ms=1100)
    end=dict(after=N,new_pid=D['new_pid'],readback=True,ms=1250)
    return sent,off,start,end


def sequence():
    sent,off,start,end=context()
    state=identity.Identity(O)
    steps=[]
    for t,i in [(1150,1),(1200,-1),(1250,-1)]:
        v=state.observe(raw(i))
        g=dict(ms=t,version=identity.VERSION,raw=raw(i),old_pid=sent['old_pid'],domain=95,
               new_pid=end['new_pid'],new_start=10,requested=t>=1200,**v)
        if t>=1200:g['recheck']=raw()
        if t==1250:g['confirmed']=dict(raw=raw(),**v)
        steps.append((t,g))
    return steps


def replay(steps):
    sent,off,start,end=context()
    state=identity.Identity(O)
    for t,g in steps:
        dual.verify_sample(sent,off,start,g,t,end if t==end['ms'] else None,state=state)


def independent(steps):
    events=dict(zip(('sent','offline','starting','online'),context()))
    rows=[dict(ms=t,process=dict(graph=g)) for t,g in steps]
    return dual_observations(rows,events,dict(count=len(steps),digest=digest(steps)))


def test_both_reviews_accept_unchanged_sequence():
    steps=sequence()
    replay(steps)
    result=independent(steps)
    assert result['pending_ms']==[1150] and result['request_ms']==1200 and result['online_ms']==1250


@pytest.mark.parametrize('change',['eager','omit','ready','raw_identity','substitute','downgrade','after_request',
                                    'other_side','other_type','lost_request','confirm','recheck','withdraw','wrong_pid'])
def test_rehashed_evidence_rejected_by_two_reviewers(change):
    steps=sequence()
    first,second,final=[x[1] for x in steps]
    if change=='eager':first['requested']=True
    if change=='omit':first['pending']=[]
    if change=='ready':first['joint']=True
    if change=='raw_identity':first['raw']['primary'][U][-1][1]='not_planner'
    if change=='substitute':first['raw']['primary'][U][-1][2]='e'*48
    if change=='downgrade':first['version']=dual.VERSION
    if change=='after_request':final['raw']['primary'][U][-1][:2]=identity.UNKNOWN
    if change=='other_side':first['raw']['fresh'][U]=[]
    if change=='other_type':final['confirmed']['raw']['primary'][U][-1][-1]='new'
    if change=='lost_request':second['requested']=False
    if change=='confirm':final['confirmed']['fresh'][U]=[]
    if change=='recheck':del second['recheck']
    if change=='withdraw':second['raw']['primary'][U].pop()
    if change=='wrong_pid':second['new_pid']=99
    for checker in (replay,independent):
        with pytest.raises((ValueError,AssertionError,KeyError,TypeError)):
            checker(steps)


def runtime(tmp_path,t=1150):
    root=tmp_path/'S'
    path=root/'runs/tad-sim/runs'/('a'*32)
    path.mkdir(parents=True)
    return NS(root=root,run_dir=path,sim_ms=t,domain=95,node=NS(context=NS(get_domain_id=lambda:95)))


def controlled(tmp_path,monkeypatch):
    rt=runtime(tmp_path)
    restart=lp.Restart()
    restart.sent,restart.offline,restart.spawned,_=context()
    restart.phase='starting'
    restart.before=O
    restart.last=1100
    restart.stamps={'starting':1100}
    restart.child=NS(pid=D['new_pid'],poll=lambda:None)
    restart.child_fd=1
    restart.birth=10
    watcher=restart.observer=object.__new__(dual.Observer)
    watcher.node=NS()
    watcher.domain=95
    watcher.old=D['old_pid']
    watcher.executor=NS(spin_once=lambda **kwargs:None)
    watcher.last=watcher.attempt=watcher.identity=watcher.review=None
    monkeypatch.setattr(lp,'born',lambda pid:10)
    pair=raw(1)
    def capture(node,target):
        target.update(deepcopy(pair['primary' if node is rt.node else 'fresh']))
    monkeypatch.setattr(identity,'capture',capture)
    requests=[]
    def readback(context):
        requests.append(context.check_endpoints())
        restart.ids=N
        restart.future=object()
    monkeypatch.setattr(restart,'readback',readback)
    return rt,restart,pair,requests


def test_request_only_after_resolving_same_two_endpoints(tmp_path,monkeypatch):
    rt,r,pair,requests=controlled(tmp_path,monkeypatch)
    assert r.step(rt)['graph']['pending'] and not requests
    pair.update(raw())
    rt.sim_ms+=50
    assert r.step(rt)['graph']['joint'] and requests==[N]
    rt.sim_ms+=50
    pair['primary'][U][-1][:2]=identity.UNKNOWN
    with pytest.raises(ValueError):r.step(rt)
    assert len(requests)==1
    report=lp.read(rt.run_dir/'lp-rejection.json')
    assert report['requested'] and not report['accepted'] and report['prior']['ms']==1200


@pytest.mark.parametrize('reason',['foreign','forged_type','conflict','payload','lost','timeout','crash'])
def test_terminal_rejection_is_not_an_sdk_frame(tmp_path,monkeypatch,reason):
    rt,r,pair,requests=controlled(tmp_path,monkeypatch)
    assert r.step(rt)['graph']['pending'] and not requests
    rt.sim_ms+=50
    if reason=='foreign':pair['primary'][U][-1][:2]=['/','third_party']
    if reason=='forged_type':pair['primary'][U][-1][-1]='wrong'
    if reason=='conflict':pair['fresh'][U][0][2]='a'*48
    if reason=='payload':rt.wire=NS(rows={U:[dict()]})
    if reason=='lost':pair['primary'][U].pop()
    if reason=='crash':r.child.poll=lambda:2
    if reason=='timeout':
        for _ in range(299):
            assert not r.step(rt)['graph']['joint'] and not requests
            rt.sim_ms+=50
        assert rt.sim_ms==16150
    with pytest.raises(ValueError):r.step(rt)
    file=rt.run_dir/'lp-rejection.json'
    recorded=file.read_bytes()
    v=json.loads(recorded)
    assert v['scope']==rt.run_dir.name and not v['accepted'] and not v['requested'] and v['reason']
    assert v['prior']['ms']==rt.sim_ms-50 and v['ms']==rt.sim_ms and not requests
    if reason not in ('timeout','crash'):
        assert v['observations']['raw']==pair
    with pytest.raises(ValueError,match='已拒绝'):r.step(rt)
    assert list(rt.run_dir.iterdir())==[file] and file.read_bytes()==recorded
