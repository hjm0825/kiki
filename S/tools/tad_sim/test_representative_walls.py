"""有限弧面与变宽墙体的正反例，逐格核对、独立视线与负速动作的范围。"""
from copy import deepcopy
import json
import math
import numpy as np
import pytest

from adapter.adapter_core import Pose2D,oriented_box_corners
from adapter import editable_world as world
from adapter.observation import Sensor
from adapter.visibility import View,paint,world_point
from first_cases import observation
from representative_s03_events import reference
from representative_s03_runtime import REVERSE
import representative_s03 as s03
from representative_s03 import geo
import representative_walls as walls
import representative_wall_view as sensing
from comparison import _nearest
from replay_map import ReplayMap


@pytest.fixture(scope='module')
def rows():
    return s03.conditions()


@pytest.mark.parametrize('n',[1066,1246,1426,1429])
def test_analytic_owner_receiver(rows,n):
    row=rows[n]
    shape=s03.frozen_car()['envelope_m']
    p=walls.program(row)
    assert len(p['formal_walls']['walls'])>0
    mutated=deepcopy(p)
    mutated['formal_walls']['walls'][0]['height_m']=1.1
    with pytest.raises(ValueError):
        walls.Owner('tok',1,shape,[],[],program=mutated)
    owner=walls.Owner('tok',1,shape,[],[],program=p)
    receiver=walls.Receiver('tok',1,p,shape)
    poses=[Pose2D(160.,370.,0.),Pose2D(180.,370.,0.)]
    if row['clause'] in geo.CURVES:
        poses.extend(turn.pose(t) for turn in geo.turns(row) for t in (0.,.4,1.2,math.pi/2))
    else:
        poses.extend(Pose2D(x,370.,.04) for x in (185.,195.,200.,225.))
    item=owner.walls[0]
    poses.append(Pose2D(item['x'],item['y'],item['yaw']))
    for i,pose in enumerate(poses):
        t=i*50
        packet=owner.step(t,pose,[],[])
        entities=receiver.accept(t,json.loads(json.dumps(packet)),[],[],pose)
        assert entities==packet['entities'] and len(entities)==len(geo.walls(row))
        frame=dict(x=pose.x,y=pose.y,yaw=pose.yaw,objects=entities)
        assert list(_nearest(frame,shape).values())==packet['wall_clearance_m']
        assert bool(packet['ego_contacts'])==(min(packet['wall_clearance_m'])==0.)
        if i==len(poses)-1:
            assert packet['ego_contacts']
            break
        sample,obs=Sensor(observation()).step(t,pose,entities)
        assert obs['capture']['ids']==[o['id'] for o in sample.objects]
        assert len(set(obs['capture']['ids']))==len(sample.objects)
        assert all('analytic_wall' not in o for o in sample.objects)
        if i==0:
            assert not sample.objects
        elif i==1:
            assert sample.objects and sample.grid.count(100)>0 and sample.grid.count(255)>0
        for seen in sample.objects:
            contour=oriented_box_corners(seen['x'],seen['y'],seen['yaw'],seen['length']/2,seen['width']/2)
            definition=next(o['analytic_wall'] for o in entities if o['id']==seen['id'])
            for x,y in contour:
                square=oriented_box_corners(x,y,0.,1e-6,1e-6)
                assert geo.clearance(definition,square)<.00011
    p=owner.step(t+50,pose,[],[])
    p['wall_clearance_m'][0]+=1e-5
    with pytest.raises(ValueError):
        receiver.accept(t+50,p,[],[],pose)
    replay=ReplayMap('n','EPSG:3857',(0.,0.)).frame(dict(frame=frame,actual_path=[]))
    assert all(len(o['wall_faces'])==(192 if o['analytic_wall']['kind']=='sector' else 1)
               for o in replay['objects'])


@pytest.mark.parametrize('n,offset',[(1066,0.),(1066,.8),(1246,.43),(1246,1.25)])
def test_sector_sight_and_occupancy(rows,n,offset):
    row=rows[n]
    view=View(observation())
    pose=geo.turns(row)[0].pose(offset)
    definitions=geo.walls(row)
    sectors=[sensing._sector(pose,wall) for wall in definitions]
    cuts,owner,q=sensing._slices(view,sectors)
    actual=view.empty.copy()
    sensing._occupied(q[owner>=0],view.grid,actual)
    expected=view.empty.copy()
    for poly in q[owner>=0]:
        paint(expected,view.grid,poly.tolist(),100)
    np.testing.assert_array_equal(actual,expected)
    sensing._shadows(view,cuts,owner,q,actual)
    for r in range(0,400,13):
        for c in range(0,600,17):
            if expected[r,c]==100:
                continue
            target=world_point(((c+.5)*.05-5,(r+.5)*.05-10),pose)
            shadow=any(geo.occludes(w,(pose.x,pose.y),target) for w in definitions)
            assert shadow==(actual[r,c]==-1),(n,offset,r,c,target)
    if n==1246:
        assert (2 in owner)==(offset>=.43)
        assert (3 in owner)==(offset>=1.25)


@pytest.mark.parametrize('n',[1516,1555,1558,1561,1564,1576,1762,1786,1789])
def test_obstacle_sequence_end_to_end(rows,n):
    row=rows[n]
    spec=s03.trigger(row)
    shape=s03.frozen_car()['envelope_m']
    cfg=dict(formal_obstacle=spec,events={},elements={})
    fixed=s03.inputs(row)['barriers']
    owner=world.Owner('tok',23,shape,fixed,[],program=cfg)
    receiver=world.Receiver('tok',23,cfg,shape)
    wanted=[('scene',e['event'],0,e['command']) for e in fixed]
    reverse=[]
    def feedback(t,name,cmd):
        return ''
    for t,p in reference(row,shape):
        packet=owner.step(t,p,[],[],channels={'perception':feedback})
        assert not any(r['error'] for r in packet['results'])
        assert receiver.accept(t,packet,[],wanted if not t else [],p)==packet['entities']
        v=next((o for o in packet['entities'] if o['kind']=='vehicle'),None)
        if v and v['speed']<0:
            assert n==1564 and v['speed']==-1. and v['yaw']==math.pi
            reverse.append(v['x'])
    assert bool(reverse)==(n==1564)
    assert all(abs(b-a-.05)<1e-7 for a,b in zip(reverse,reverse[1:]))
    if n==1564:
        with pytest.raises(ValueError):
            world.checked_action('manual',REVERSE,owner.obstacle_trigger)
        with pytest.raises(ValueError):
            world.checked_action('formal',REVERSE,owner.obstacle_trigger)
        with pytest.raises(ValueError):
            world.validate(REVERSE)
        with pytest.raises(ValueError):
            world.Owner('tok',23,shape,fixed,[],program=dict(cfg,formal_obstacle=dict(spec,first=1555)))
