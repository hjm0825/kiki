"""P2 Q21.8 supplemental parameter grid. The original S selection remains closed."""
from copy import deepcopy

from adapter import editable_world as world
from formal import digest,require
from formal_native_inputs import frozen_car
from formal_taper import profile
from representative_s03_geometry import walls, clearance
from representative_walls import entity


def program(row):
    # profile() checks the complete signed condition, including the zero-length step.
    segments=profile(row)
    data=walls(row)
    require(len(data)==2*len(segments) and len({item['id'] for item in data})==len(data),
            '变宽通道双侧实体数量或形状编号错误')
    return dict(events={},elements={},formal_walls=dict(cid=digest(row),walls=data,
                profile=[list(x) for x in segments],source='P2-Q21.8'))


def _entities(case,shape):
    frozen_car(shape)
    if case['clause'] in ('Q21.6','Q21.7'):
        from .curved import program as make
    else:
        make=program
    expected=make(case['condition'])
    require(case['cid']==expected['formal_walls']['cid'] and not case['objects']
            and not case['draft'] and case['source']=='P2-Q28-R1' and
            case['inputs']['s03_walls']==expected['formal_walls']['walls']
            and digest(case['program'])==digest(expected),'解析通道参数、实体或版本不同')
    return [entity(part) for part in expected['formal_walls']['walls']]


def _contacts(actors,shape,pose):
    body=world.ego_box(pose,shape)
    gaps=[clearance(actor['analytic_wall'],body) for actor in actors]
    return dict(entities=actors,wall_clearance_m=gaps,
                ego_contacts=[actor for actor,gap in zip(actors,gaps) if gap==0.])


class Owner(world.Owner):
    def __init__(self,case,token,epoch,shape):
        self.parts=_entities(case,shape)
        super().__init__(token,epoch,shape,[],[])

    def step(self,ms,state,traffic,manual,replies=(),publish=None,patch=None,channels=None,dispatch_ms=None):
        require(not (traffic or manual or replies or patch),'解析通道不接受额外指令')
        packet=super().step(ms,state,traffic,manual,replies,publish,patch,channels,dispatch_ms)
        packet.update(_contacts(deepcopy(self.parts),self.shape,state))
        return packet


class Receiver(world.Receiver):
    def __init__(self,case,token,epoch,shape):
        self.parts=_entities(case,shape)
        super().__init__(token,epoch,shape=shape)

    def accept(self,ms,packet,traffic,expected_actions=None,state=None,manual=(),patch=None,dispatch_ms=None):
        require(not (traffic or manual or patch or expected_actions or packet['events'] or packet['results']
                     or packet['manual_triggers'] or packet['script_contacts'] or packet['clearances']) and
                packet['permits']==dict(visits={},sends=[],replies=[],last_send=None,last_reply=None),
                '解析通道出现未绑定的输入')
        expected=_contacts(self.parts,self.shape,state)
        require(set(packet)=={'token','epoch','ms','results','events','clearances','permits',
                              'event_overrides','manual_triggers','script_contacts',*expected} and
                digest({k:packet[k] for k in expected})==digest(expected),
                '实际解析墙体、接触或净距与独立复算不符')
        empty=dict(packet,entities=[],ego_contacts=[])
        del empty['wall_clearance_m']
        super().accept(ms,empty,traffic,[],state,manual,patch,dispatch_ms)
        return deepcopy(self.parts)
