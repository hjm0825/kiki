"""S09 恢复的负例。起步帧、时钟、请求与回执均按实际观测条件约束。"""
import sys
from types import SimpleNamespace

import pytest

import recovery_review as a


def row(t,**kwargs):
    v=dict(ms=t,x=190.,y=370.,speed=0.,brake=1.,throttle=0.,accepted=True,epoch=1,task='run/1',nav_task='run/1',
           sequence=t//50,source=t-50,sdk_source=t-50,plan_valid=False,plan=None,nav=[],ordinary=None)
    return dict(v,**kwargs)


def test_stop_uses_contiguous_window_after_event():
    rows=[row(t) for t in range(0,1550,50)]
    rows[4]['speed']=.051
    rows[25]['speed']=-.05
    rows[27]['speed']=-.06
    assert a.stop_after(rows,50)==dict(braking=50,low=250,confirmed=1250,restart=1350)
    assert a.stop_after(rows,400)==dict(braking=400)
    assert not a.stop_after(rows,None)


def test_location_without_request_not_bad_quality_simulation():
    rows=[row(t,signals=[],dev=0.,code=2) for t in range(0,1100,50)]
    info=dict(zone_frames=len(rows),requests=0,quality_samples=0)
    marks,q=a.location(3850,rows,info)
    assert marks=={'locate.enter':0} and q['changed_frames']==0
    assert q['configured_x_dev']==2. and q['sent_x_dev'] is q['sent_locate_type'] is None
    text=report(3850,marks,q)
    assert 'x_dev 预设 2，未发出切换输入' in text and '切换时实发' not in text
    assert 'locate_type=0 记为未知' in text and '2 表示错误' in text and '2 m' not in text
    rows[-1].update(dev=2.,code=0)
    info['quality_samples']=1
    with pytest.raises(ValueError):
        a.location(3850,rows,info)


def test_location_marks_use_integral_frame_keys_and_preserve_received_stamps():
    rows=[row(t,x=180.01,signals=[],dev=0.,code=2) for t in range(0,1150,50)]
    rows[0]['speed']=.2
    rows[3]['signals']=[(100.,'g2l')]
    for r in rows[-2:]:
        r.update(dev=2.,code=0)
    raw,q=a.location(3850,rows,dict(zone_frames=len(rows),requests=1,quality_samples=2))
    marks=a.frame_marks(raw,rows)
    assert type(q['first_signal'][0][0]) is float
    assert str(marks['locate.request'])=='100' and rows[marks['locate.request']//50]['ms']==100
    for invalid in (-50,50.1,25,1150,False,'100',float('nan'),float('inf')):
        with pytest.raises(ValueError):
            a.frame_marks({'locate.request':invalid},rows)


def test_location_received_while_near_edge_and_stopped():
    rows=[row(t,x=180.01,signals=[],dev=0.,code=2) for t in range(0,1150,50)]
    rows[0]['speed']=.2
    rows[3]['signals']=[(100,'g2l')]
    rows[-2].update(dev=2.,code=0)
    rows[-1].update(dev=2.,code=0,speed=.1)
    info=dict(zone_frames=len(rows),requests=1,quality_samples=2)
    m,q=a.location(3850,rows,info)
    assert m['locate.request_seen']==150 and m['locate.input']==1050 and m['locate.restart']==1100
    assert q['sent_x_dev']==q['configured_x_dev']==2. and q['sent_locate_type']==0
    assert '切换时实发 x_dev=2、locate_type=0' in report(3850,m,q)
    normal=[dict(v,dev=0.) for v in rows]
    m0,p0=a.location(3823,normal,info)
    assert p0['sent_x_dev']==0. and '切换时实发 x_dev=0' in report(3823,m0,p0)
    with pytest.raises(ValueError):
        a.location(3823,rows,info)
    assert a.metric_check(3823,m,{},{})==[]
    with pytest.raises(ValueError):
        a.metric_check(3850,m,{},{})
    rows[0]['speed']=0.
    with pytest.raises(ValueError):
        a.location(3850,rows,info)
    rows[0]['speed']=.2
    rows[6]['signals']=[(250,'l2g')]
    with pytest.raises(ValueError):
        a.location(3850,rows,dict(info,requests=2))
    rows[6].update(signals=[],x=178.99)
    with pytest.raises(ValueError):
        a.location(3850,rows,info)


def stream_fixture(start=1000,duration=1000):
    end=start+duration
    rows=[row(t,x=189.99 if t<start else 190.,missing=start<=t<end) for t in range(0,end+200,50)]
    return rows,dict(start_ms=start,expected_recovery_ms=end,missing=duration//50)


@pytest.mark.parametrize('group,duration',[(3901,1000),(3919,5000)])
def test_actual_missing_duration(group,duration):
    rows,p=stream_fixture(duration=duration)
    end=p['expected_recovery_ms']
    rows[-4].update(plan_valid=True,plan=end-50)
    rows[-3].update(plan_valid=True,plan=end)
    m,q=a.stream(group,rows,[],p,{})
    assert m==dict(fault=1000,input_restored=end,fresh_plan=end+50) and q['missing']==duration//50
    rows[24]['missing']=False
    with pytest.raises(ValueError):
        a.stream(group,rows,[],p,{})


def test_release_tick_cannot_explain_earlier_motion():
    rows,p=stream_fixture()
    rows[-4]['speed']=.2
    m,q=a.stream(3901,rows,[dict(low_ms=50,confirmed_ms=1050,resume_ms=2000)],p,{})
    assert q['early_or_old']==[2000] and q['moved_at_release']
    assert a.metric_check(3901,m,q,dict(wrong_restart=dict(ms=2000,value=1)))==[2000]


@pytest.mark.parametrize('consumed,matched,wrong',[(1950,True,True),(2000,True,False),(None,True,False),(1900,False,False)])
def test_first_motion_after_delivery_needs_matching_task_and_sequence(consumed,matched,wrong):
    rows,p=stream_fixture()
    rows[-3].update(speed=.2,throttle=.5,brake=0.)
    state=dict(stamp=2000,consumed=consumed,reason='tracking')
    p['first_restart']=dict(frame=dict(ms=2050),tracker=state if matched else None)
    _,q=a.stream(3901,rows,[dict(low_ms=50,confirmed_ms=1050,resume_ms=2050)],p,
                 {(1,'run/1' if matched else 'run/2',41):state})
    assert q['early_or_old']==([2050] if wrong else [])


def lp():
    events={}
    for i,(key,t) in enumerate(zip(['sent','offline','starting','online'],[50,100,1100,1200])):
        events[key]=dict(phase=key,ms=t,wall_ns=5+i,binary='a',command='b')
    events['sent'].update(scope='token',signal='SIGTERM',old_pid=7,parent=5,old_start=10,parameters=a.digest([1]))
    events['offline'].update(old_pid=7,old_start=10,pidfd_exit=True)
    events['starting'].update(new_pid=8,new_start=20)
    events['online'].update(new_pid=8,parameters=[1],readback=True)
    phase='armed'
    rows=[]
    for t in range(0,1350,50):
        event=next((v for v in events.values() if v['ms']==t),None)
        if event:
            phase=event['phase']
        rows.append(row(t,x=189 if t==0 else 190,process=dict(phase=phase,receipt=event)))
    topics=['/local_planner/planning_input','/trajectory_infos','/local_planner/planning_result']
    old={k:[f'{1+i:032x}'] for i,k in enumerate(topics)}
    new={k:[f'{4+i:032x}'] for i,k in enumerate(topics)}
    # 本地样例按新录制协议构造，保留主观察旧端点，复读时清除。
    kinds=dict(zip(topics,['ld_decider_msgs/msg/PlanningInput','ld_planning_msgs/msg/TrajectoryInfos',
                           'ld_decider_msgs/msg/PlanningResult']))
    def raw(ids):
        data={k:[['/','local_path_planner',gid,kinds[k]] for gid in ids[k]] for k in topics}
        for j,name in enumerate(('local_decision_node','tad_t100_runtime','c1_control')):
            data[topics[0]].append(['/',name,f'{j+7:032x}',kinds[topics[0]]])
        return data
    events['sent'].update(domain=11,before=old,baseline=raw(old))
    events['offline'].update(observer_domain=11,observer_init_ns=10)
    events['starting'].update(domain=11)
    events['online'].update(after=new)
    observations=[]
    for t in (1150,1200):
        def graph(primary):
            return dict(raw=dict(primary=raw(primary),fresh=raw(new)),primary=primary,fresh=new,joint=True,
                        pending=[],peer_pending=[],peer_missing=[],unconfirmed_outputs=[])
        g=dict(version='lp-dual-v3',ms=t,old_pid=7,new_pid=8,new_start=20,domain=11,requested=True,
               recheck=graph(new)['raw'],**graph({k:old[k]+new[k] for k in topics}))
        if t==1200:
            g['confirmed']=graph(new)
        rows[t//50]['lp_outputs']=[]
        rows[t//50]['process']['graph']=g
        observations.append((t,g))
    return rows,dict(events=events,confirmation=False,trajectory={},
                     observer=dict(count=2,digest=a.digest(observations)))


def test_formal_restart_requires_shared_baseline():
    rows,d=lp()
    del d['events']['sent']['baseline']
    with pytest.raises(ValueError,match='新实录遗漏独立共享基准'):
        a.restart(rows,'token',d)


def test_process_restart_is_not_confirmation():
    rows,detail=lp()
    rows[-1]['speed']=.11
    m,q=a.restart(rows,'token',detail)
    assert m['lp.stopped']==1050 and m['lp.online']==1200 and m['lp.motion_without_confirmation']==1300
    assert q['confirmation'] is False


@pytest.mark.parametrize('phase,key,v',[('sent','scope','another'),('offline','pidfd_exit',False),
    ('starting','new_start',10),('starting','new_pid',7),('starting','new_pid',5),('online','parameters',[2]),
    ('online','readback',False),('online','command','c')])
def test_false_or_ambiguous_restart(phase,key,v):
    rows,d=lp()
    d['events'][phase][key]=v
    with pytest.raises(ValueError):
        a.restart(rows,'token',d)


def test_continue_does_not_release_emergency():
    rows=[row(t,button=1) for t in range(0,1100,50)]
    r=dict(request=dict(navigation='continue',task='run/1',scene_epoch=1),sent_ms=None,error='本任务没有可解除的导航暂停请求')
    rows[-2]['ordinary']=r
    info=dict(attempt=r,forwarded=False,lp={})
    m,_=a.emergency(rows,info)
    assert m['ordinary_continue']==m['emergency_stopped']==1000
    rows[-1]['speed']=.11
    m,q=a.emergency(rows,info)
    assert m['emergency_wrong_restart']==1050
    with pytest.raises(ValueError):
        a.metric_check(3973,m,q,{})
    rows[-1]['button']=0
    with pytest.raises(ValueError):
        a.emergency(rows,info)


def link_rows():
    rows=[row(t,callbacks=[[t//50,True if t<250 else None,t,0,1,t]],gate=None if t<800 else 800,
              reason='accepted' if t<800 else 'timeout',button=int(t>800)) for t in range(0,950,50)]
    for r in rows:
        r.update(sequence=min(r['sequence'],4),accepted=r['ms']<800,button_sequence=100+r['sequence'])
    return rows


def link_details():
    return dict(channel=a.CMD,gate_ms=500,cut_samples=14,timeout_samples=3,lp={},
                last_delivered=dict(sequence=4,stamp=200,seen=200),
                first_dropped=dict(sequence=5,stamp=250,seen=250),
                timeout=dict(ms=800),emergency=dict(ms=850))


def test_lost_control_before_button():
    rows=link_rows()
    d=link_details()
    marks,q=a.interrupted(rows,d)
    assert marks=={'link.anchor':200,'link.cut':250,'link.timeout':800,'link.emergency':850}
    assert q['stationary'] and q['dropped']==14
    rows[16]['button']=1
    with pytest.raises(ValueError):
        a.interrupted(rows,d)
    rows[16].update(button=0,sequence=15)
    with pytest.raises(ValueError):
        a.interrupted(rows,d)
    rows[16].update(sequence=4)
    rows[8].update(nav=['continue'])
    with pytest.raises(ValueError):
        a.interrupted(rows,d)
    rows[8].update(nav=[])
    rows[5].update(sequence=1)
    with pytest.raises(ValueError):
        a.interrupted(rows,d)
    rows[5].update(sequence=4)
    rows[4]['callbacks'][0][3]=.1
    with pytest.raises(ValueError):
        a.interrupted(rows,d)


def report(first,marks,proof):
    entry=dict(first=first,slot=first,marks=marks,evidence=proof,platform='通过',algorithm='待判定',
               triggered=a.triggered(first,marks,proof))
    return a.render(dict(source='sample',pending=[],runs=[entry]))


def test_simulated_button_does_not_confirm_lp_or_execution():
    rows=link_rows()
    info=link_details()
    m,q=a.interrupted(rows,info)
    assert a.triggered(4021,m,q) and q['command'] is None and 'link.emergency_request' not in m
    text=report(4021,m,q)
    assert '未见 LP 急停位回调日志' in text and 'S 未记录符合原判口径的急停轨迹标志' in text
    assert '任务与队列独立锁定未核实' in text and '通过 / 待判定' in text
    rows[-2]['estop_commands']=[dict(sequence=11,issued=800,observed_sdk_ms=850,seen=850)]
    rows[-1]['estop_commands']=[dict(sequence=12,issued=None,observed_sdk_ms=850,seen=900)]
    assert a.interrupted(rows,info)[1]['command'] is None
    rows[-1]['estop_commands'].append(dict(sequence=130,issued=850,observed_sdk_ms=850,seen=900))
    m,q=a.interrupted(rows,info)
    assert m['link.emergency_request']==900 and q['command']['sequence']==130 and a.triggered(4021,m,q)
    assert q['command']['timing_notes']==['轨迹与模拟输入同戳']
    assert '未见 LP 急停位回调日志' in report(4021,m,q)
    assert '源戳 850，接收步 850，归档帧 900' in report(4021,m,q)


def test_trajectory_needs_original_rx_and_matches_recorded_command(monkeypatch):
    monkeypatch.setitem(sys.modules,'pilot_readback',SimpleNamespace(decode=lambda w:w['message']))
    def wire(t,src,msg,seq,stamp):
        return dict(observed_sdk_ms=t,source=src,message=msg,sequence=seq,sdk_ms=stamp)
    def frame(t):
        button=wire(t,'S.tx',SimpleNamespace(data=int(t>=50)),t//50,t)
        return dict(sim_ms=t,sdk_ms=t,x=189.+t/50,y=370.,speed=0.,plan_valid=False,plan_ms=None,
                    outputs=dict(applied_task='run/1'),navigation=dict(task='run/1'),
                    world=dict(token='run',epoch=1),wire={a.BUTTON:[button]},
                    control=dict(accepted=True,brake=1.,throttle=0.,sequence=0,reason='accepted',source_ms=0,lease_age={}))
    frames=[frame(t) for t in (0,50,100)]
    def packet(seq,stamp,value):
        msg=SimpleNamespace(estop_command=SimpleNamespace(command=value))
        return wire(50,'S.rx',msg,seq,stamp)
    frames[-1]['wire'][a.PLAN]=[packet(1,50,0),packet(2,0,1),packet(3,50,1),packet(4,100,1)]
    run=SimpleNamespace(run_id='run',manifest=dict(frame_count=3),frames=lambda _:iter(frames))
    assert all('wire:'+a.PLAN in a.channels(k) for k in (3973,4021))
    rows,_,_=a.unpack(3973,run)
    command=dict(sequence=3,issued=50,seen=100)
    info=dict(command=command,lp=dict(callback=dict(line=3,text='e_stop=true, raw_data=0x1'),
                                      protection=dict(line=5,text='e_stop=1, e_stop_first=0'),release=dict(line=6)))
    marks,q=a.emergency(rows,info)
    assert marks['emergency_command']==100 and q['command']==dict(
        command,observed_sdk_ms=50,button_sequence=1,timing_notes=['轨迹与模拟输入同戳'])
    assert not a.triggered(3973,marks,q)
    text=report(3973,marks,q)
    assert 'LP 急停位回调日志第 3 行' in text and 'LP 保护分支日志第 5 行' in text and '释放日志第 6 行' in text
    for bad in (None,dict(command,sequence=4),dict(command,issued=0),dict(command,seen=50)):
        with pytest.raises(ValueError,match='急停轨迹'):
            a.emergency(rows,dict(info,command=bad))
    frames[-1]['wire'][a.PLAN][2]['source']='S.tx'
    with pytest.raises(ValueError,match='原始信号来源'):
        a.unpack(3973,run)


def test_lp_substrings_do_not_prove_the_simulated_input():
    lp=dict(callback=dict(line=4,text='e_stop=true, raw_data=0x11'),
            protection=dict(line=6,text='e_stop=0, e_stop_first=1'))
    assert a.lp_flags(lp)==dict(callback=False,protection=False)
    assert a.lp_flags({})==dict(callback=None,protection=None)
    rows=[row(t,button=1) for t in range(0,1100,50)]
    rows[-2]['ordinary']=reply=dict(request=dict(navigation='continue',task='run/1',scene_epoch=1),
                                  sent_ms=None,error='本任务没有可解除的导航暂停请求')
    m,q=a.emergency(rows,dict(lp=lp,attempt=reply,forwarded=False))
    assert a.triggered(3973,m,q)
    text=report(3973,m,q)
    assert '第 4 行未核实 raw_data=0x1' in text and '第 6 行未核实 e_stop=1' in text


@pytest.mark.parametrize('sequence,issued,observed,warning',[
    (116,850,850,'记录序号'),(119,850,800,'接收步或记录序号'),(122,900,850,'轨迹源戳晚于接收步')])
def test_keep_original_mark_when_order_is_inconclusive(sequence,issued,observed,warning):
    rows=link_rows()
    seen=850 if observed==800 or sequence==116 else 900
    rows[seen//50]['estop_commands']=[dict(sequence=sequence,issued=issued,observed_sdk_ms=observed,seen=seen)]
    m,q=a.interrupted(rows,link_details())
    assert m['link.emergency_request']==seen and a.triggered(4021,m,q)
    text=report(4021,m,q)
    assert warning in text and 'S 侧实收不能代替 C1 接收' in text


@pytest.mark.parametrize('first',[3973,4021])
def test_trajectory_mark_checked_against_original_and_replay(first,monkeypatch):
    import recovery_sources
    if first==3973:
        rows=[row(t,x=189. if not t else 190.,button=int(t>0),button_sequence=1) for t in (0,50,100)]
        details=dict(emergency=dict(lp={},command=dict(sequence=3,issued=50,seen=100)))
        key,name='emergency_command','emergency_pressed'
        marks={key:100,name:50,'emergency_braking':50}
    else:
        rows=link_rows()
        details=dict(control_loss=link_details())
        key='link.emergency_request'
        marks={'link.anchor':200,'link.cut':250,'link.timeout':800,'link.emergency':850,key:900}
    t=rows[-1]['ms']
    rows[-1]['estop_commands']=[dict(sequence=3 if first==3973 else 130,issued=t-50,observed_sdk_ms=t,seen=t)]
    monkeypatch.setattr(a,'unpack',lambda *_:(rows,{},{}))
    monkeypatch.setattr(recovery_sources,'lp_lines',lambda _:iter(()))
    r=dict(details=dict(details,stops=[]),frames=marks,triggered=first==4021,issues=[],business_metrics={})
    replay=dict(mapping={'review.'+k:t for k,t in marks.items()},samples={str(t):rows[t//50] for t in marks.values()})
    run=SimpleNamespace(path=None)
    assert a.one(first,run,r,replay)['marks']==marks
    r['frames']=dict(marks,**{key:t-50})
    with pytest.raises(ValueError,match='原始关键帧'):
        a.one(first,run,r,replay)
    r['frames']=marks
    replay['mapping']['review.'+key]=t-50
    with pytest.raises(ValueError,match='恢复回放定位错误'):
        a.one(first,run,r,replay)


def cache_fixture():
    rows=[row(t,accepted=False) for t in range(0,1300,50)]
    rows[0]['nav']=['pause']
    rows[-4]['nav']=['continue']
    rows[-2].update(accepted=True,throttle=.1,speed=.1,brake=0)
    plans={1050:[dict(seen=1050)]}
    prior=dict(sequence=21,seen=1050,stamp=1050,received=1050)
    tracker=dict(sequence=24,seen=1150,stamp=1150,consumed=1050,received=1050,reason='tracking')
    command=dict(t=1200,sequence=24,source=1150,throttle=.1,brake=0,speed=.1)
    responses=dict(pause=dict(state='pause',line=1),**{'continue':dict(state='continue',line=2)})
    q=dict(held=[dict(control=command,tracker=tracker,plan=plans[1050][0])],responses=responses,
           ordered_callbacks=True,in_simulation_window=True,observed_after=1,before=prior,at_request=plans[1050][0])
    return rows,plans,{(1,'run/1',21):prior,(1,'run/1',24):tracker},q


def test_old_plan_driving_requires_tracker_and_ordered_callbacks():
    rows,plans,states,q=cache_fixture()
    m,p=a.cache(rows,plans,states,q)
    assert m['plan.old_motion']==m['plan.old_drive']==m['plan.held']==1200
    q.update(ordered_callbacks=False,responses={})
    m,p=a.cache(rows,plans,states,q)
    assert m['plan.unconfirmed_motion']==1200 and 'plan.old_motion' not in m
    with pytest.raises(ValueError):
        a.cache(rows,plans,{},q)


@pytest.mark.parametrize('change',['same_stamp','duplicate','late','source','missed'])
def test_ambiguous_plan_not_credited(change):
    rows,plans,states,q=cache_fixture()
    if change=='same_stamp':
        states[1,'run/1',24]['consumed']=1100
    if change=='duplicate':
        plans[1050].append(dict(seen=1050))
    if change=='late':
        plans[1050][0]['seen']=1100
    if change=='source':
        rows[-2]['sdk_source']=1100
    if change=='missed':
        rows[-2]['accepted']=False
    with pytest.raises(ValueError):
        a.cache(rows,plans,states,q)


def test_cache_requires_prior_same_task_and_received_stamp():
    rows,plans,states,proof=cache_fixture()
    prior=states.pop((1,'run/1',21))
    states[1,'run/2',21]=prior
    with pytest.raises(ValueError):
        a.cache(rows,plans,states,proof)
    states[1,'run/1',21]=prior
    prior['seen']=1100
    with pytest.raises(ValueError):
        a.cache(rows,plans,states,proof)
    prior.update(seen=1050,received=600)
    plans[600]=[dict(seen=650)]
    proof['at_request']=plans[600][0]
    m,p=a.cache(rows,plans,states,proof)
    assert p['in_window'] and a.triggered(4003,m,p)
    assert m['plan.before_continue']==1050
    prior['received']=599
    plans[599]=[dict(seen=650)]
    with pytest.raises(ValueError):
        a.cache(rows,plans,states,proof)
    proof.update(in_simulation_window=False,at_request=None)
    m,p=a.cache(rows,plans,states,proof)
    assert not a.triggered(4003,m,p) and m['plan.old_motion']==1200


def test_trigger_is_separate_from_safety_result():
    for first in (3823,3850):
        assert not a.triggered(first,{'locate.enter':0},{})
        assert a.triggered(first,{'locate.enter':0,'locate.input':1050},{})
    for first in (3901,3919):
        assert not a.triggered(first,dict(fault=1000),{})
        assert a.triggered(first,dict(fault=1000,input_restored=6000),{})
    assert not a.triggered(3943,{'lp.sent':100},{})
    assert a.triggered(3943,{'lp.online':2100},{})
    e=dict(reply=dict(error='本任务没有可解除的导航暂停请求'),lp={})
    assert not a.triggered(3973,dict(emergency_pressed=50),e)
    e['lp']['callback']=dict(line=2)
    assert a.triggered(3973,dict(emergency_pressed=50),e)
    assert not a.triggered(4003,{'plan.pause':10},{})
    marks={'link.cut':250,'link.timeout':800}
    assert not a.triggered(4021,marks,{})
    marks['link.emergency']=850
    assert a.triggered(4021,marks,{})
    marks['link.emergency']=800
    with pytest.raises(ValueError):
        a.triggered(4021,marks,{})
