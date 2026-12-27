"""窄通道有限墙面。每个解析面保留一个实体，世界、SDK 和回放分别按冻结源构建。"""
import math

from adapter import editable_world as world
from formal import digest,require
from formal_native_inputs import frozen_car
import representative_s03 as s03
import representative_s03_geometry as geo


def entity(wall):
    if wall['kind']=='sector':
        arc=geo.arc_for(wall)
        pose=arc.pose(math.pi/4,arc.sign*(arc.radius-sum(wall['radii_m'])/2))
        x,y,yaw=pose.x,pose.y,pose.yaw
    else:
        p=wall['points']
        x,y=[sum(axis)/len(p) for axis in zip(*p)]
        a,b=(p[0],p[1]) if wall['side']=='left' else (p[-1],p[-2])
        yaw=math.atan2(b[1]-a[1],b[0]-a[0])
    return dict(id=world.STATIC+wall['id'],kind='static',source='S',speed=0.,created_ms=0,
                x=x,y=y,yaw=yaw,height=wall['height_m'],analytic_wall=wall)


def program(row):
    return dict(events={},elements={},formal_walls=dict(cid=digest(row),walls=s03.inputs(row)['s03_walls']))


def _verified(spec,shape):
    frozen_car(shape)
    row=s03.by_cid(spec['formal_walls']['cid'])
    require(digest(spec)==digest(program(row)) and not s03.trigger(row),'解析墙身份不符或存在额外输入')
    return [entity(wall) for wall in geo.walls(row)]


def _readback(entities,shape,state):
    contour=world.ego_box(state,shape)
    gaps=[geo.clearance(item['analytic_wall'],contour) for item in entities]
    return dict(entities=entities,wall_clearance_m=gaps,
                ego_contacts=[item for item,gap in zip(entities,gaps,strict=True) if gap==0.])


class Owner(world.Owner):
    def __init__(self,token,epoch,shape,events,declared,end_ms=None,program=None):
        require(not (events or declared or end_ms),'解析墙场景不允许额外对象')
        self.walls=_verified(program,shape)
        super().__init__(token,epoch,shape,[],[])

    def step(self,ms,state,traffic,manual,replies=(),publish=None,patch=None,channels=None,dispatch_ms=None):
        require(not (traffic or manual or replies or patch),'解析墙场景出现额外输入')
        packet=super().step(ms,state,traffic,manual,replies,publish,patch,channels,dispatch_ms)
        packet.update(_readback(self.walls,self.shape,state))
        return packet


class Receiver(world.Receiver):
    def __init__(self,token,epoch,program=None,shape=None):
        self.walls=_verified(program,shape)
        super().__init__(token,epoch,shape=shape)

    def accept(self,ms,packet,traffic,expected_actions=None,state=None,manual=(),patch=None,dispatch_ms=None):
        require(not (traffic or expected_actions or manual or patch or packet['events'] or packet['results']
                     or packet['manual_triggers'] or packet['script_contacts'] or packet['clearances'])
                and packet['permits']==dict(visits={},sends=[],replies=[],last_send=None,last_reply=None),
                '解析墙场景出现未声明动作或反馈')
        expected=_readback(self.walls,self.shape,state)
        require(set(packet)=={'token','epoch','ms','results','events','clearances','permits',
                               'event_overrides','manual_triggers','script_contacts',*expected}
                and digest({k:packet[k] for k in expected})==digest(expected),'解析墙实体、净距或接触回读不同')
        empty=dict(packet,entities=[],ego_contacts=[])
        del empty['wall_clearance_m']
        super().accept(ms,empty,traffic,[],state,manual,patch,dispatch_ms)
        return self.walls
