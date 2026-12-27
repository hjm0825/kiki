"""每个已接入交通脚本逐步核对运动边界，补充区间中部接触反例。"""
from types import SimpleNamespace
import math
import pytest

from adapter.adapter_core import oriented_box_corners
import representative_s04 as s04
from representative_s04_probe import Reference
from representative_s04_world import Runtime
from representative_dynamic_safety import Sweep,curve_margin


@pytest.mark.parametrize('n',[1837,1891,1930,1954,1981,2020,2092,2119,2149,2194,2224,2269,2740,2812,2833,2983,3004])
def test_actor_sweeps(n):
    row=s04.selected()[n]
    ctl=Sweep(row)
    ref=Reference(row)
    rt=Runtime(row)
    old={}
    count=0
    for ms in range(0,s04.definition(row)['observation_ms']+1,50):
        pose=ref.pose(ms,rt)
        packet=rt.step(ms,pose)
        for obj in packet['entities']:
            local=ctl.axis.local(SimpleNamespace(**obj))
            obj=dict(obj,x=local.x,y=local.y,yaw=local.yaw)
            key=obj['id']
            if key in old:
                sample,limit=ctl.actor_motion(ms,old[key],obj)
                mid=sample(.5)
                for end in (old[key],obj):
                    assert math.dist((mid['x'],mid['y']),(end['x'],end['y']))<=limit*.5+1e-7
                count+=1
            old[key]=obj
        ctl.prior_trigger=packet.get('s04',{}).get('trigger_ms')
        if ref.merge_ms is None:
            ref.merge_ms=ctl.prior_trigger
    assert count>=ms//50


def test_curve_inner_edge_not_only_corners():
    assert curve_margin(oriented_box_corners(0.,0.,0.,.01,1.))>0.
    assert curve_margin([(12.,-10.),(5.,-3.),(7.,-2.),(13.,-8.)])<0
    assert curve_margin([(14.,-15.),(15.,-15.),(15.,-25.),(14.,-25.)])>=0.


def test_contact_between_samples_and_lane_limit():
    ctl=Sweep(s04.selected()[2740])
    f=dict(sim_ms=0,x=160.,y=401.,yaw=0.,speed=0.,objects=[],collision=False,
           world=dict(script_contacts=[]))
    ctl.step(f)
    assert set(ctl.result()['contacts'])=={'no_borrow'}
    ctl=Sweep(s04.selected()[1837])
    start=dict(x=0.,y=-3.,yaw=math.pi/2,speed=120.,length=.4,width=.4)
    end=dict(start,y=3.)
    assert ctl.relative(50,lambda f: SimpleNamespace(x=0.,y=0.,yaw=0.),0.,start,end)[1]==.5
    with pytest.raises(ValueError):
        ctl.relative(50,lambda f: SimpleNamespace(x=0.,y=0.,yaw=0.),0.,dict(start,speed=1.),end)
