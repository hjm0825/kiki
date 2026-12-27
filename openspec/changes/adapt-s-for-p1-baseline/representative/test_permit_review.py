"""S05 独立核验。覆盖入区前、同帧、错区和多候选许可。"""
import pytest

import permit_review as audit


def test_early_signal_does_not_mask_waiting_or_release():
    trace=[dict(line=20,topic=audit.REGIONAL,area='s_23',run=True),
           dict(line=25,curve_end='localcurve end. currentcurve_ 1, curvenum 2'),
           dict(line=26,check='wait'),dict(line=29,check='wait'),dict(line=30,check='allow'),
           dict(line=34,check='wait')]
    items=audit.callback_order(trace)
    assert [v['event'] for v in items]==['s_23 · 运行标记 1',trace[1]['curve_end'],'等待','放行','等待']
    assert items[2]==dict(first=26,last=29,event='等待',count=2)
    assert items[-1]['count']==1
    for bad in (dict(line=34,check='wait'),dict(line=12,check='allow'),dict(line=35,check='missing')):
        with pytest.raises(ValueError):
            audit.callback_order([*trace,bad])


def fixture():
    timeline=[(50*i,x,420.,1.) for i,x in enumerate([179.,180.,190.,190.1,191.2,210.])]
    elements=dict(A=dict(kind='traffic',points=[[180.,418.],[210.,418.],[210.,422.],[180.,422.]],
                         entries={'entry':'point'},zone=23),
                  entry=dict(kind='trigger',points=[[180.,419.],[180.,421.]]),
                  point=dict(kind='stop',points=[[190.,420.]],area='A'))
    visit=dict(name='A',zone=23,entry='entry',stop='point',candidates=['entry'],entered=50,exited=250,
               cross=150,before=190.,after=190.1,stop_x=190.,permit_before=1,echo_before=[1])
    send=dict(ms=100,visit='A.1',raw=dict(point=dict(x=23.)),seq=1,valid=True,responses=[100])
    return timeline,elements,dict(visits={'A.1':visit},sends=[send]),{
        'entry.A.1':50,'exit.A.1':250,'cross.A.1':150,'before_cross.A.1':100}


@pytest.mark.parametrize('mode',['match','before','sent_at_cross','echo_at_cross','wrong_area','after_exit'])
def test_visit_order_and_identity(mode):
    f,e,p,m=fixture()
    q,s=p['visits']['A.1'],p['sends'][0]
    if mode=='before':s.update(ms=0,visit='A.0',valid=False)
    if mode=='wrong_area':
        s['raw']['point']['x']=24.
        s['valid']=False
    if mode=='sent_at_cross':s.update(ms=150,responses=[150])
    if mode=='after_exit':s.update(ms=250,responses=[250],valid=False)
    if mode=='echo_at_cross':s.update(responses=[150])
    if mode!='match':q['echo_before']=[]
    if mode not in ('match','echo_at_cross'):q['permit_before']=None
    result=audit.visits(f,e,p,m)['A.1']
    assert result['echo']==([1] if mode=='match' else [])
    assert result['before']==([1] if mode in ('match','echo_at_cross') else [])


def test_ambiguous_entry_does_not_pick_a_stop():
    f,e,p,m=fixture()
    e['A']['entries']['second']='other'
    e['second']=e['entry']
    e['other']=dict(kind='stop',points=[[191.,420.]],area='A')
    q=p['visits']['A.1']
    q.update(candidates=['second','entry'],entry=None,stop=None,cross=200,before=190.1,
             after=191.2,stop_x=191.,permit_before=None,echo_before=[])
    p['sends']=[]
    m.update({'before_cross.A.1':150,'cross.A.1':200})
    facts=audit.visits(f,e,p,m)['A.1']
    assert facts['candidates']==2 and facts['cross']==200 and facts['before']==[]
    q.update(entry='entry',stop='point')
    with pytest.raises(ValueError):
        audit.visits(f,e,p,m)


def test_disjoint_zones_have_independent_permits():
    f,e,p,m=fixture()
    f.extend([(300,220.,420.,1.),(350,230.,420.,1.),(400,231.,420.,1.)])
    e.update(B=dict(kind='traffic',points=[[220.,418.],[240.,418.],[240.,422.],[220.,422.]],
                    entries={'b_entry':'b_point'},zone=24),
             b_entry=dict(kind='trigger',points=[[220.,419.],[220.,421.]]),
             b_point=dict(kind='stop',points=[[230.,420.]],area='B'))
    m.update({'entry.B.1':300,'before_cross.B.1':350,'cross.B.1':400})
    b=dict(name='B',zone=24,entry='b_entry',stop='b_point',candidates=['b_entry'],entered=300,exited=None,
           cross=400,before=230.,after=231.,stop_x=230.,permit_before=None,echo_before=[])
    p['visits']['B.1']=b
    assert audit.visits(f,e,p,m)['B.1']['before']==[]
    b['permit_before']=1
    with pytest.raises(ValueError):
        audit.visits(f,e,p,m)


@pytest.mark.parametrize('fault',['visit','permit','zone','cross','stamp','extra','mismatch','same_step'])
def test_identity_and_evidence_errors(fault):
    f,e,p,m=fixture()
    q,s=p['visits']['A.1'],p['sends'][0]
    if fault=='visit':s.update(visit='A.0',valid=False)
    if fault=='permit':q['permit_before']=2
    if fault=='zone':e['A']['zone']=24
    if fault=='cross':q['after']=190.
    if fault=='stamp':m['before_cross.A.1']=50
    if fault=='extra':p['visits']['A.2']={}
    if fault=='mismatch':s['valid']=False
    if fault=='same_step':s['responses']=[150]
    with pytest.raises(ValueError):
        audit.visits(f,e,p,m)


@pytest.mark.parametrize('fault',[None,'early','wrong','global','missing','more','skip','shift'])
def test_reported_receipts_are_checked_against_packets(fault,monkeypatch):
    from types import SimpleNamespace
    frames=[dict(sim_ms=t,sdk_ms=t,x=t/10.,y=420.,speed=1.,navigation={'checks':[]})
            for t in (0,50,100)]
    run=SimpleNamespace(frames=lambda keys:iter(frames),manifest=dict(frame_count=3))
    raw=dict(point={'x':23.})
    message=dict(ms=50,x=5.,seq=1,visit='A.1',valid=True,raw=raw,responses=[100])
    p=dict(sends=[message],echoed=[1],unmatched_ms=[],global_sends=[])
    def packets(frame,topic):
        t=frame['sim_ms']
        if topic==audit.REGIONAL and t==50:
            yield 50,raw
        if topic==audit.REPLY and t==100 and fault!='missing':
            yield (0 if fault=='early' else 50),({} if fault=='wrong' else raw)
            if fault=='more':
                yield 100,raw
        if topic==audit.GLOBAL and t==100 and fault=='global':
            yield 100,raw
    monkeypatch.setattr(audit,'messages',packets)
    if fault=='skip':frames.pop(0)
    if fault=='shift':message['responses']=[50]
    if fault:
        with pytest.raises(ValueError):
            audit.project(run,p)
    else:
        assert len(audit.project(run,p)[0])==3


@pytest.mark.parametrize('case',['match','after','not_yet','stale','invalid','other','moving','outside',
                                 'missing','not_sent','no_stop','behind','same_stamp','older_stamp'])
def test_pedestrian_hold_requires_a_prior_identified_stop(case):
    key=3758096407
    actor=dict(id=key,kind='pedestrian',script_id=23,x=189.,y=420.)
    f=dict(sim_ms=1000,x=180.,speed=.05,objects=[actor])
    d=dict(sequence=7,sdk_ms=500,valid=True,object=str(key),stop=True)
    received=[d]
    ids=[key]
    if case=='after':d['sequence']=11
    if case=='not_yet':d['sdk_ms']=1050
    if case=='stale':d['sdk_ms']=499
    if case=='invalid':d['valid']=False
    if case=='other':d['object']=str(key-1)
    if case=='moving':f['speed']=-.0501
    if case=='outside':actor['y']=421.5001
    if case=='behind':actor['x']=179.999
    if case=='missing':f['objects']=[]
    if case=='not_sent':ids=[]
    if case=='no_stop':d['stop']=False
    if case=='same_stamp':received.append(dict(d,sequence=8,valid=False))
    if case=='older_stamp':received.append(dict(d,sequence=9,sdk_ms=400,valid=False))
    # 同步内的晚到有效停因不能覆盖发令前的决定。
    received.append(dict(sequence=12,sdk_ms=1000,valid=True,object=str(key),stop=True))
    proof=audit.pedestrian_at_send(f,10,received,ids)
    assert proof['verified']==(case in ('match','older_stamp'))
    assert proof['decision']==(None if case=='after' else received[1] if case=='same_stamp' else d)


@pytest.mark.parametrize('case',['duplicate','collision','identity','shadow'])
def test_pedestrian_trace_identity(case):
    actor=dict(id=3758096407,kind='pedestrian',script_id=23,x=189.,y=420.)
    f=dict(sim_ms=1000,x=180.,speed=0.,objects=[actor])
    received=[]
    if case=='duplicate':received=[dict(sequence=1),dict(sequence=1)]
    if case=='collision':received=[dict(sequence=2)]
    if case=='identity':actor['script_id']=24
    if case=='shadow':f['objects'].append(dict(actor))
    with pytest.raises(ValueError):
        audit.pedestrian_at_send(f,2,received,[])
