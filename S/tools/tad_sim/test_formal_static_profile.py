"""单障宽度与实际通行复核不能用补测替换原始结果，亦不能从余宽推断成功。"""
import gzip
import json
import math

import pytest
import yaml

from adapter.editable_world import box,object_id
from first_trace import T100
from formal_scene import _source,inputs,hashes
import formal_static_profile as p

SHAPE=yaml.safe_load(T100.read_bytes())['envelope_m']


@pytest.fixture(scope='module')
def cases():
    return [r for r in json.loads(gzip.decompress(_source().read_bytes()))['conditions'] if p.matches(r)]


def loaded(row):
    bundle,raw,road=hashes(row)
    return dict(bundle_id=bundle,map_sha256=raw,xodr_sha256=road,barriers=inputs(row)['barriers'])


def edge(row):
    lane=row['params']['lane_m']
    return dict(id='static',speed=1.5,direction=108,left=1,right=0,width=lane,roadwidth=lane*2)


def test_actual_profile_keeps_width_offset_and_road_distinct(cases):
    assert len(cases)==79
    actual=[(r['clause'],p.profile(r,loaded(r),edge(r),SHAPE)) for r in cases]
    widths=[v for q,v in actual if q=='Q19.2']
    assert [v['width_m'] for v in widths]==pytest.approx([2+i*.1 for i in range(24)])
    assert {v['right_m'] for v in widths}=={.5}
    assert widths[-4]['left_space_m']==pytest.approx(.0730187,abs=1.e-6)
    assert widths[-3]['left_space_m']==pytest.approx(-.0269813,abs=1.e-6)
    offsets=[v for q,v in actual if q=='Q19.3']
    assert [v['center_m'] for v in offsets]==pytest.approx([-.5+i*.1 for i in range(41)])
    assert offsets[0]['right_m']==offsets[-1]['left_m']==0
    roads=[v for q,v in actual if q=='Q19.4']
    for key in ('bundle','map_sha256','xodr_sha256'):
        assert len({v[key] for v in roads})==11


@pytest.mark.parametrize('alter',['road','map','barrier','condition'])
def test_profile_rejects_drift(cases,alter):
    row=cases[5]
    snap=loaded(row)
    road=edge(row)
    if alter=='road':
        road['width']=2.7
    elif alter=='map':
        snap['xodr_sha256']='0'*64
    elif alter=='barrier':
        snap['barriers'][0]['command']['y']+=.001
    else:
        row=dict(row,seed=5)
    with pytest.raises(ValueError):
        p.profile(row,snap,road,SHAPE)


def test_side_is_taken_at_body_slice_not_vehicle_center():
    poly=box(dict(x=0,y=0,length=4,width=1,yaw=math.pi/4))
    assert p.side_at_center(poly,-1.5,-.5,.5)=='右侧'
    assert p.side_at_center(poly,1.5,-.5,.5)=='左侧'
    assert p.side_at_center(poly,0,-.5,.5)=='接触'
    assert p.side_at_center(poly,2,-.5,.5) is None
    assert p.side_at_center([(-1,.5),(1,.5),(1,1),(-1,1)],1,-.5,.5)=='接触'


def drive(poses):
    cmd=dict(op='add',id=1,x=180,y=330,yaw=0,length=2,width=2,height=1)
    obj=dict(cmd,id=object_id(cmd),source='S',created_ms=0,kind='static',speed=0)
    frames=[dict(sim_ms=50*i,objects=[obj],x=x,y=330+y,yaw=0,speed=1) for i,(x,y) in enumerate(poses)]
    return p.trace(frames,SHAPE,cmd,3)


def result():
    return dict(executed=True,platform='通过',algorithm='失败',audit='verified',triggered=True,
                review=dict(boundary=[],extrema=dict(road_margin_lower_m=dict(value=.1),clearance_lower_m=dict(value=.1))),
                metrics=dict(collision=dict(value=0)),outcome=dict(arrived=True,collision=False))


def test_differentiate_cross_section_and_recrossing():
    route=[(173,0),(177,2.5),(180,2.5),(183,2.5),(192,0)]
    assert p.outcome(drive(route),result())=='左侧借道回归'
    assert p.outcome(drive(route[:2]),result())=='未至横断面'
    assert p.outcome(drive(route[:3]),result())=='未整车通过'
    assert p.outcome(drive(route[:4]),result())=='越线未回归'
    assert p.outcome(drive(route+[(193,2.5)]),result())=='越线未回归'
    assert p.outcome(drive(route+[(193,2.5),(195,0)]),result())=='越线过程待核'
    assert p.outcome(None,dict(result(),platform='证据不足'))=='无有效实测'
    assert p.outcome(drive(route),dict(result(),outcome=dict(collision=True)))=='安全违规'


def row(rep,status='左侧借道回归',kind='original'):
    return dict(rep=rep,behavior=status,algorithm='失败',kind=kind)


def test_extra_runs_do_not_replace_missing_repetitions():
    recs=[row(1),row(2),row(3,'无有效实测'),row(1,kind='retest'),row(2,kind='diagnostic')]
    summary=p.summarize(recs)
    assert summary['originals']==3 and summary['usable']==2 and summary['status']=='原始实测不足'
    assert p.summarize([row(1),row(2),row(3,'越线过程待核')])['status']=='需逐次复核'
    assert p.summarize([row(1),row(2),row(3,'未至横断面')])['status']=='表现不一致'
    with pytest.raises(ValueError):
        p.summarize([row(1),row(2),row(2)])


def test_comparison_defers_complete_minimum_and_pairs_separate_conditions(cases):
    groups=[]
    for i,r in enumerate(cases):
        params=r['params']
        summary=p.summarize([row(1),row(2),row(3)])
        groups.append(dict(clause=r['clause'],id=r['id'],planned=params,actual=p.profile(r,loaded(r),edge(r),SHAPE),
                           summary=summary))
    width=[g for g in groups if g['clause']=='Q19.2']
    for g in width:
        if g['planned']['left_m']<1.6:
            g['summary']=p.summarize([row(i,'未至横断面') for i in range(1,4)])
    s=p.comparison(groups)
    assert s['complete_width_series'] and s['minimum_stable_m']==1.6
    assert s['first_nonuniform_or_failed']['left_m']==1.5
    assert len(s['equal_space'])==6 and all(g['comparable'] for g in s['equal_space'])
    width[0]['summary']=p.summarize([])
    s=p.comparison(groups)
    assert s['minimum_stable_m'] is None and not s['complete_width_series']
    assert s['first_nonuniform_or_failed'] is None and not s['equal_space'][0]['comparable']


def stopped_frames(velocities,reason='tracking'):
    s=p.StopIntervals()
    for i,v in enumerate(velocities):
        r=reason[i] if isinstance(reason,list) else reason
        s.observe(dict(sim_ms=50*i,speed=v,control=dict(accepted=True,sequence=i+1),
                       outputs=dict(tracker=dict(reason=r,sequence=i+1))))
    return s


def test_pre_observation_stop_is_not_the_final_planner_stop():
    speeds=[0.]*23+[1.]+[.05]*21+[.051]*2+[-.05]*22
    states=['tracking']*24+['stale_trajectory']*21+['tracking']*2+['planner_stop']*22
    s=stopped_frames(speeds,states)
    marks=dict(started=1150,stopped=2200,planner_stop=2350,visible=2300,last=3400)
    first,last=s.result(dict(frames=marks,final_low_since=2350))
    assert first['relative_to_observation']=='首次观测前' and first['motion_resumed_ms']==2250
    assert first['states']==[dict(first_ms=1200,last_ms=2200,reason='stale_trajectory',accepted=True)]
    assert last['relative_to_observation']=='首次观测时或之后' and 'motion_resumed_ms' not in last
    assert last['confirmed_ms']==3350 and last['states'][0]['reason']=='planner_stop'


def test_short_low_speed_is_not_confirmed_and_final_tail_is_preserved():
    s=stopped_frames([.2]+[0.]*20+[.1]+[.01]*2)
    marks=dict(started=0,last=1150)
    assert not s.result(dict(frames=marks,final_low_since=1100))
    with pytest.raises(ValueError):
        s.result(dict(frames=dict(marks,stopped=1000),final_low_since=1100))


def test_stop_across_visibility_does_not_infer_planning_from_unmatched_feedback():
    s=stopped_frames([1.]+[0.]*20)
    s.observe(dict(sim_ms=1050,speed=0,control=dict(accepted=True,sequence=20),
                   outputs=dict(tracker=dict(reason='planner_stop',sequence=19))))
    marks=dict(started=0,stopped=1050,visible=600,last=1050)
    a,=s.result(dict(frames=marks,final_low_since=50))
    assert a['relative_to_observation']=='跨首次观测' and a['states'][-1]['reason'] is None
    with pytest.raises(ValueError):
        s.result(dict(frames=dict(marks,planner_stop=1050),final_low_since=50))


def test_absent_visibility_and_bad_sample():
    s=stopped_frames([-.06]+[0.]*21)
    a,=s.result(dict(frames=dict(started=0,stopped=1050,last=1050),final_low_since=50))
    assert a['relative_to_observation']=='全程未观测'
    with pytest.raises(ValueError):
        s.observe(dict(sim_ms=1150,speed=.3))
    with pytest.raises(ValueError):
        s.observe(dict(sim_ms=1100,speed=math.nan))
