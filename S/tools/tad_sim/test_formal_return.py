"""Q20 回归过程按相邻帧和实际车身位置分列，包含未完整回归及未触发的反例。"""
import math

import pytest

from formal_return import measure, positions
from probes.formal_return_check import timing


def sample(i, x, y, tail=None):
    return dict(ms=i*50, s_m=x, y_m=y, min_s_m=x-1, max_s_m=x+2,
                tail_s_m=x-1 if tail is None else tail, min_y_m=y-.75,
                max_y_m=y+.75, distance_m=i*.08)


def test_right_after_placement_when_tail_has_not_cleared():
    frames = [sample(i,x,y) for i,(x,y) in enumerate([
        (39.96,2.5),(40.02,2.49),(40.08,2.46),(40.14,2.43),(40.20,2.42)])]
    r = measure(frames,41.,47.,dict(created_ms=50,view_ms=50,visible_ms=100,ld_received_ms=150))
    assert r['tail_past_a'] is r['entire_past_a'] is None
    assert not r['full_returns'] and r['first_right_step_ms']==50
    assert r['before_tail']==[0,1] and r['after_creation_before_tail']==[1]
    first,after = r['steps']
    assert not first['continuation'] and after['continuation']
    assert first['input_order']['created_ms']=='同一采样步'
    assert after['input_order']['created_ms']=='起点帧或更早'
    assert after['input_order']['visible_ms']=='同一采样步'
    assert after['input_order']['ld_received_ms']=='在后'
    assert after['distance_m']==pytest.approx(.24) and after['right_m']==pytest.approx(.07)


def test_step_straddling_clearance_is_not_wholly_before_or_after():
    s = [sample(i,41.95+.05*i,2.5-.01*i) for i in range(5)]
    d = measure(s,41.,50.,dict(created_ms=0,visible_ms=None))
    assert d['tail_past_a']['ms']==100 and d['before_tail']==[0]
    assert [r['tail'] for r in d['steps']]==['尾部未过 A','尾部跨 A 远端','尾部已过 A']
    assert d['in_gap_steps']==[2] and d['in_gap'][0]['start']['ms']==100
    assert d['steps'][2]['input_order']['visible_ms']=='无对应记录'


def test_partial_motion_precedes_larger_peak_and_final_return():
    ys = [0.,1.,2.4,2.2,2.2,2.5,2.15,1.9,1.7,.75,.6]
    data = [sample(i,41.5+i*.1,y) for i,y in enumerate(ys)]
    d = measure(data,41.,44.3,dict(created_ms=0,visible_ms=170))
    assert d['first_left']['ms']==50 and d['first_right_step_ms']==150
    assert d['first_reach_b']['ms']==400 and d['full_returns'][0]['start']['ms']==450
    assert d['first_full_before_b'] is None
    peak = d['max_centering_before_b']
    assert peak['start']['ms']==250 and peak['end']['ms']==350
    assert peak['toward_center_m']==pytest.approx(.6)
    assert len(d['before_first_reach_b'])==3
    assert d['in_gap_steps'] and not d['steps'][1]['continuation']


def test_reentries_and_distance_in_original_lane():
    ys = [2.,1.,.75,.6,.5,1.,1.5,1.,.5]
    d = measure([sample(i,44.+i*.08,y) for i,y in enumerate(ys)],41.,60.,dict(created_ms=0))
    assert d['first_full_before_b']['ms']==100
    a,b = d['full_returns']
    assert a['distance_m']==pytest.approx(.16) and b['duration_ms']==0
    assert d['max_centering_before_b']['toward_center_m']==pytest.approx(1.5)


def test_no_trigger_and_no_false_placement_or_return():
    data = [sample(i,17.+i*.01,4.e-13*(-1)**i) for i in range(7)]
    r = measure(data,41.,None,dict(created_ms=None))
    assert not r['steps'] and r['max_centering_before_b'] is None and not r['full_returns']
    assert not r['after_creation_before_tail'] and r['first_right_step_ms'] is None
    visited = [sample(i,39.+i*.01,2.+4.e-13*(-1)**i) for i in range(7)]
    assert not measure(visited,41.,None,dict(created_ms=None))['steps']


def test_overlap_leaves_no_axial_gap_and_still_records_shift():
    r = measure([sample(i,41.+i*.1,2.4-.01*i) for i in range(15)],41.,42.,dict(created_ms=0))
    assert r['before_tail'] and not r['in_gap'] and not r['in_gap_steps']
    assert r['max_centering_before_b'] is None and not r['before_first_reach_b']


@pytest.mark.parametrize('error', ['ms','distance','time','early','missing'])
def test_reject_gaps_and_malformed_events(error):
    s = [sample(i,39.+i*.07,2.) for i in range(3)]
    marks = dict(created_ms=50,visible_ms=50)
    if error=='ms': s[1]['ms']+=50
    if error=='distance': s[1]['distance_m']=.4
    if error=='time': marks['visible_ms']=150
    if error=='early': marks['visible_ms']=0
    if error=='missing': marks['created_ms']=None
    with pytest.raises(ValueError):
        measure(s,41.,52.,marks)


def test_rotated_body_uses_tail_corners_not_axle():
    frame = dict(sim_ms=0,x=172.05,y=332.,yaw=math.pi/6,speed=1.)
    shape = dict(front=2.,rear=1.,left=.75,right=.4)
    point, = positions([frame],shape)
    assert point['s_m']>42 and point['tail_s_m']==pytest.approx(42.05-math.sqrt(3)/2-.375)
    assert point['tail_s_m']<41 and point['max_s_m']==pytest.approx(42.05+math.sqrt(3)+.2)
    with pytest.raises(ValueError):
        list(positions([frame,dict(frame,x=173.,sim_ms=50)],shape))


def test_mismatch_between_forwarded_message_and_ld_reception():
    obj = dict(created_ms=0,in_view=[{'first_ms':0}],visible=[{'first_ms':50}],
               forwarded=dict(ms=100,source_ms=50,proof=dict(sequence=7)))
    item = dict(visible_ms=50,forwarded=dict(ms=100,source_ms=50,sequence=7),first_ld=None)
    d = timing(obj,item)
    assert d['forwarded_ms']==100 and d['ld_received_ms'] is None
    item['forwarded']['sequence']=8
    with pytest.raises(ValueError):
        timing(obj,item)
