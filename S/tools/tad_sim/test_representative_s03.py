"""Q28-R1 选样、时钟、反向权限和窄道实体的离线反例。"""
from copy import deepcopy
import json
from math import pi

import pytest

from adapter import script_actor
from adapter.adapter_core import oriented_box_corners
from adapter.editable_world import ego_box, validate
from formal import digest
from formal_native_inputs import frozen_car
from representative_s03_events import pair, pose, exercise, reference
from representative_s03_runtime import REVERSE
import representative_s03 as s03
from representative_s03 import geo


@pytest.fixture(scope='module')
def selected():
    return s03.conditions()


def test_exact_selection_excludes_mirrors_and_mutation(selected):
    assert len(selected) == len({digest(r) for r in selected.values()}) == 18
    assert {s03.first(r) for r in selected.values()} == set(s03.FIRST)
    changed = deepcopy(selected[1066])
    changed['params']['turns_deg'][0] = 90
    assert not s03.matches(changed)
    with pytest.raises(ValueError):
        s03.model(changed)
    bad = deepcopy(selected[973])
    bad['params']['preset_narrow'] = True
    with pytest.raises(ValueError):
        s03.inputs(bad)
    assert not s03.matches(dict(selected[652],sensor_seed=2))
    assert not s03.matches(dict(selected[652],category='S01'))
    rows = s03.conditions()
    rows[652]['params'].clear()
    assert s03.conditions()[652]['params']['width_m'] == 2


@pytest.mark.parametrize('n', [1516,1555,1558,1561,1564,1576,1762,1786,1789])
def test_runtime_spec_and_clock(selected,n):
    row = selected[n]
    spec = s03.trigger(row)
    shape = frozen_car()['envelope_m']
    with pytest.raises(ValueError):
        s03.Runtime.from_spec(dict(spec,first=652),shape)
    with pytest.raises(ValueError):
        s03.Runtime.from_spec(dict(spec,version='Q19'),shape)
    with pytest.raises(ValueError):
        s03.Runtime.from_spec(spec,dict(shape,right=.9))
    runtime = s03.Runtime.from_spec(spec,shape)
    with pytest.raises(ValueError):
        runtime.step(50,pose(10))
    runtime.step(0,pose(10))
    with pytest.raises(ValueError):
        runtime.step(0,pose(10))
    with pytest.raises(ValueError):
        runtime.step(50,pose(float('nan')))


@pytest.mark.parametrize('n', [1516,1555,1558,1561,1564,1576,1762,1786,1789])
def test_reference_sequences(selected,n):
    record = exercise(selected[n])
    assert record['actions']
    if n == 1576:
        assert record['final_proof']['script_stop_ms'] is not None
        assert record['final_proof']['lateral_gap_m'] < 0
    elif n == 1564:
        assert record['reverse_steps'] > 2 and record['last'][1:] == [248.,0.]
    elif n == 1555:
        turn = record['pull_out']
        assert turn['previous_endpoint_m']<0<turn['endpoint_m']
        assert min(turn[k] for k in ('ego_lower_m','boundary_lower_m','wall_lower_m'))>0.
        assert s03.Runtime(selected[1558]).spawn['y']==372.


@pytest.mark.parametrize('n', [1516,1786,1789])
def test_same_step_pose_wrong_heading(selected,n):
    row = selected[n]
    world,receiver,wanted = pair(row)
    for t,p in reference(row,world.shape):
        packet = json.loads(json.dumps(world.step(t,p,[],[])))
        if t == (50 if n == 1516 else 100):
            wrong = deepcopy(p)
            wrong.yaw = 0.
            with pytest.raises(RuntimeError):
                receiver.accept(t,packet,[],expected_actions=[],state=wrong)
            return
        receiver.accept(t,packet,[],expected_actions=wanted if not t else [],state=p)
    pytest.fail('未到达动作步')


@pytest.mark.parametrize('n', [1516,1555,1561,1576,1762,1786,1789])
def test_first_sample_is_not_a_crossing(selected,n):
    runtime = s03.Runtime(selected[n])
    for t in range(0,301,50):
        proof,action = runtime.step(t,pose(61.))
        assert proof['fired_ms'] is None and (action is None or not t)


def test_single_step_drop_and_world_must_match(selected):
    row = selected[1762]
    world,receiver,wanted = pair(row)
    t,p = next(reference(row,world.shape))
    packet = world.step(t,p,[],[])
    packet['entities'][0]['width'] += .03
    with pytest.raises(RuntimeError):
        receiver.accept(t,packet,[],state=p,expected_actions=wanted)


def test_clear_resets_on_reverse_and_wait_uses_sim_time(selected):
    runtime = s03.Runtime(selected[1789])
    runtime.step(0,pose(49.95,1.))
    proof,cmd = runtime.step(50,pose(50.,1.))
    assert cmd['event']=='s03_block' and proof['placement']['gap_m']==pytest.approx(10)
    for t in range(100,8601,50):
        speed = -.050001 if t==2500 else -.05
        report,action = runtime.step(t,pose(50.1,speed))
        if t == 1100:
            assert report['confirmed_ms']==1100
        if t == 2500:
            assert report['resets']==1 and report['confirmed_ms'] is None
        if t == 8550:
            assert action['event']=='s03_clear' and action['target_created_ms']==50
        else:
            assert action is None


def test_scoped_reverse_and_generation(selected):
    blocked = s03.Runtime(selected[1561])
    with pytest.raises(ValueError):
        validate(REVERSE)
    assert not blocked.validates_reverse(REVERSE)
    runtime = s03.Runtime(selected[1564])
    for t,p in reference(selected[1564],runtime.shape):
        proof,cmd = runtime.step(t,p)
        if proof['reverse_ms'] is not None:
            assert runtime.validates_reverse(cmd['command'])
            assert not runtime.validates_reverse(dict(REVERSE,speed=-2.))
            wrong = dict(runtime.actor,created_ms=50)
            with pytest.raises(ValueError):
                s03.advance_reverse(wrong,t+50)
            with pytest.raises(ValueError):
                s03.advance_reverse(dict(runtime.actor,yaw=0.),t+50)
            with pytest.raises(ValueError):
                s03.advance_reverse(runtime.actor,t+100)
            segments = []
            moved = s03.advance_reverse(runtime.actor,t+50,segments)
            assert moved['yaw']==pi and moved['speed']==-1.
            assert moved['x']-runtime.actor['x']==pytest.approx(.05)
            assert segments[0][-2:] == (.05,0.)
            runtime.step(t+50,p)
            assert not runtime.validates_reverse(REVERSE)
            return
    pytest.fail('未实际执行倒退')


def test_wrong_target_and_no_swapped_authority(selected):
    runtime = s03.Runtime(selected[1576])
    _,action = runtime.step(0,pose(10))
    assert action['command']['y']+action['command']['width']/2 == pytest.approx(370+1.55-.2)
    actor = script_actor.public(runtime.actor)
    actor.update(source_ms=50,speed=.25)
    with pytest.raises(ValueError):
        runtime.step(50,pose(10),[actor])


@pytest.mark.parametrize('n', [1066,1246])
def test_bend_caps_sweep_and_exact_width(selected,n):
    row = selected[n]
    turns = geo.turns(row)
    shaped = s03.inputs(row)['s03_walls']
    car = frozen_car()['envelope_m']
    assert len(shaped)==len(turns)*2
    for i,arc in enumerate(turns):
        left,right = shaped[i*2:i*2+2]
        assert [left['side'],right['side']] == ['left','right']
        poly = ego_box(arc.pose(pi/4),car)
        direct = arc.measure(poly)
        assert sorted(geo.clearance(x,poly) for x in (left,right)) == pytest.approx(sorted(direct.values()))
        for wall,sign in [(left,1),(right,-1)]:
            point = arc.pose(pi/4,sign)
            assert geo.clearance(wall,oriented_box_corners(point.x,point.y,point.yaw,.005,.005))==0.
    # 入口外 1 m，即使恰好对正墙体也不与延伸圆相交。
    assert geo.clearance(shaped[0],oriented_box_corners(189.,371.5,0.,.25,.1)) == pytest.approx(.75)
    if n == 1246:
        assert turns[0].pose(pi/2)==turns[1].start
        assert s03.positions(row)['goal']['pose']==[216.,354.,0.]
    else:
        assert s03.positions(row)['goal']['pose']==[198.,352.,-pi/2]


def test_transition_mirrors_remain_distinct(selected):
    a,b=[s03.inputs(selected[n])['s03_walls'] for n in (1426,1429)]
    assert len(a)==len(b)==6 and digest(a)!=digest(b)
    for i in range(81):
        x = 40.+i/2.
        expected = 1.+max(0.,min(.5,.1*(x-57.5)))
        for pieces,station in ((a,x),(b,120.-x)):
            for sign in (1,-1):
                inside = oriented_box_corners(150.+station,370.+sign*(expected-.002),0.,.0001,.0001)
                edge = oriented_box_corners(150.+station,370.+sign*expected,0.,.0001,.0001)
                assert min(geo.clearance(w,inside) for w in pieces)>0.
                assert min(geo.clearance(w,edge) for w in pieces)==0.
