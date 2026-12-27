"""Q28-R1 的 S04 交通世界。只取本步实测位姿，独立回读，禁止用参考位姿驱动主车。"""
import math

from adapter import editable_world as world, script_actor
from adapter.adapter_core import convex_polygons_distance
from formal import digest, require
from formal_curve_follow import Route
from formal_merge import Merge
from formal_native_inputs import frozen_car
from formal_overtake import Trial,projected
import representative_s04 as s04


def program(row):
    draft = s04.inputs(row)['draft']
    return dict(events=draft.get('events',{}),elements=draft.get('added',{}),formal_s04=s04.definition(row))


def _verified(config,shape):
    frozen_car(shape)
    row = s04.by_cid(config['formal_s04']['cid'])
    expected = program(row)
    require(not s04.blockers(row) and digest(config)==digest(expected),'S04 通道未核实或运行配置漂移')
    del expected['formal_s04']
    return expected, None if expected['events'] else Runtime(row),s04.positions(row)['start']['pose']


def _inputs(ms,state,traffic,manual,patch,start=None):
    require(type(ms) is int and ms>=0 and ms%50==0 and not (traffic or manual or patch)
            and all(script_actor.number(v) for v in (state.x,state.y,state.yaw,state.speed)),
            'S04 时钟、位姿或未声明输入')
    if not ms and start is not None:
        require(math.dist((state.x,state.y),start[:2])<=.03 and
                abs(math.remainder(state.yaw-start[2],math.tau))<=.002 and state.speed==0,
                'S04 与 SDK 初始回读不符')


def _local_to_map(a,obj,ms,car):
    x,y = a.xy(obj['x'],obj['y'])
    result = dict(obj,x=x,y=y,yaw=math.remainder(a.heading+obj['yaw'],math.tau))
    if 'script_id' not in obj:
        key = obj.get('id',1)
        result.update(id=script_actor.BASE[obj['kind']]+key,script_id=key,source='S',
                      created_ms=0,source_ms=ms,height=car['dimensions']['height_m'])
    require(result['source_ms']==ms and result['created_ms']<=ms and 'route' not in result,
            'S04 动态对象泄漏路线或时序变化')
    return result


class Crossing:
    def __init__(self,p,x):
        self.p = p
        start,end = p['offset_m']
        require(p['actor']=='行人' and (start,end)==(-4.5,4.5) and not p['forced_stop']
                and not p['occlusion'],'S04 横穿类别、位置或路权')
        cmd = dict(op='add',kind='pedestrian',id=23,x=x,y=start,yaw=math.pi/2,
                   length=.5,width=.5,height=1.7,speed=0.,route=[[x,0. if 'center_hold_s' in p else end]])
        self.actor = script_actor.apply(script_actor.validate(cmd),None,0)
        self.previous = self.trigger = self.stop = self.resume = self.done = None

    def move(self,ms,**kwargs):
        cmd = dict(op='script',kind='pedestrian',id=23,speed=self.p['speed_mps'],**kwargs)
        self.actor = script_actor.apply(script_actor.validate(cmd),self.actor,ms)

    def step(self,ms,head):
        p = self.p
        self.actor = script_actor.advance(self.actor,ms)
        a = self.actor
        gap = a['x']-head
        if self.trigger is None and self.previous is not None and self.previous>p['trigger_gap_m']>=gap:
            self.trigger = ms
            self.move(ms)
        self.previous = gap
        if a['y']==0 and a['speed']==0 and self.stop is None:
            self.stop = ms
        fault = None
        if self.stop is not None:
            if ms==self.stop+1000*p['center_hold_s']:
                self.resume = ms
                self.move(ms,route=[[a['x'],p['offset_m'][1]]])
            if ms==self.stop+1000*p['drop_after_stop_s']:
                fault = dict(op='perception',action='perturb',ego='Ego_001',target_id=a['id'],
                             frames=round(20*p['drop_s']),values=dict(miss_rate=1.))
        if a['y']==p['offset_m'][1] and not a['speed'] and self.done is None:
            self.done = ms
        proof = dict(gap_m=gap,trigger_ms=self.trigger,stopped_ms=self.stop,resume_ms=self.resume,
                     finished_ms=self.done)
        return [script_actor.public(self.actor)],proof,fault


class Runtime:
    """独立几何程序。可离线运行未准入的参考。正式构造必须经过 Owner 和 Receiver。"""
    def __init__(self,row):
        self.row = s04.by_cid(digest(row))
        row = self.row
        self.axis = s04.roads.axis(row)
        self.script = s04.definition(row)
        self.vehicle = frozen_car()
        self.shape = self.vehicle['envelope_m']
        self.course = self.script['course']
        self.p = row['params']
        self.last = -50
        self.previous = None
        self.rejection = None
        self.live = {}
        self.reference = self.curve = self.merge = self.cross = self.trial = None
        config = program(row)
        if config['events']:
            del config['formal_s04']
            self.reference = world.Owner('S04-offline',1,self.shape,[],[],program=config)
        elif self.course=='curve':
            self.curve = Route(self.p['radius_m'],-1)
        elif row['clause']=='Q22.22':
            self.merge = Merge(self.p,self.vehicle)
        elif self.course=='cross':
            self.cross = Crossing(self.p,self.axis.crossing)
        elif self.course in ('warehouse','junction','loop'):
            from representative_s04_wait import Restricted
            self.restricted = Restricted(row,self.vehicle)
        else:
            self.trial = Trial(self.row,self.vehicle)

    def _objects(self,ms,state):
        pose = self.axis.local(state)
        head = max(x for x,y in world.ego_box(pose,self.shape))
        p = self.p
        if self.cross:
            return self.cross.step(ms,head)
        if self.curve:
            s = -p['front_rear_axle_to_entry_m']+ms*p['front_mps']/1000
            actor = self.curve.actor(s,p['front_mps'],self.shape)
            gaps = self.curve.measure(pose,self.curve.pose(s),self.shape)
            return [actor],dict(station_m=s,**gaps),None
        if self.merge:
            actors = self.merge.step(ms,pose)
            return actors,dict(trigger_ms=self.merge.start,trigger_gap_m=self.merge.gap,
                               gap_m=min(x for x,y in world.box(actors[0]))-head),None
        if self.trial:
            try:
                actors = self.trial.step(ms,pose)
            except ValueError as exc:
                # Trial.place 全部落点通过才提交。拒绝后保留原世界，记录实际触发，不逐帧重投。
                if not ms or '投放冲突或超界' not in str(exc) or self.rejection:
                    raise
                self.rejection = dict(ms=ms,reason=str(exc),phase=self.trial.phase)
                self.trial.phase = None
                self.trial.before = projected(pose,self.trial.live[1],self.shape)
                actors = {k:script_actor.public(v) for k,v in self.trial.live.items()}
            return list(actors.values()),dict(trigger_ms=self.trial.trigger,projected=self.trial.before,
                                             rejected=self.rejection),None
        return self.restricted.step(ms,pose,head)

    def step(self,ms,state):
        _inputs(ms,state,[],[],{})
        require(ms==self.last+50,'S04 交通时钟不连续')
        self.last = ms
        if self.reference:
            return self.reference.step(ms,state,[],[],publish=lambda raw: None)
        actors,proof,fault = self._objects(ms,state)
        entities = [_local_to_map(self.axis,a,ms,self.vehicle) for a in actors]
        live = {a['id']:a for a in entities}
        require(len(live)==len(entities) and self.live.keys()<=live.keys(),'S04 目标丢失或重号')
        paths = {}
        rotating = []
        for key,obj in live.items():
            if key not in self.live:
                occupied = [world.ego_box(state,self.shape)]+[world.box(o) for o in entities if o!=obj]
                require(obj['created_ms']==ms and all(convex_polygons_distance(world.box(obj),poly)>0
                        for poly in occupied),'S04 创建时刻或落点冲突')
                continue
            before = self.live[key]
            require(obj['created_ms']==before['created_ms'],'S04 对象创建代次变化')
            if before['yaw']!=obj['yaw']:
                rotating.append(key)
            paths[key] = [(0.,1.,before['x'],before['y'],before['yaw'],
                           obj['x']-before['x'],obj['y']-before['y'])]
        # 同向平移可按线段精确求交。任一旋转段只报告端点接触，另列待扫掠复核的帧。
        old = [live[k] for k in self.live]
        for key in rotating:
            paths[key] = []
        hits = world.ego_contacts(state,self.previous,self.shape,old,paths)
        contacts = world.script_contacts([],old,paths)
        proof.update(cid=self.script['cid'],turning=rotating,
                     ego_turning=self.previous is not None and state.yaw!=self.previous.yaw)
        self.previous,self.live = state,live
        return dict(entities=entities,s04=proof,ego_contacts=hits,script_contacts=contacts,fault=fault)


def _dynamic(runtime,ms,state,epoch,channels=None):
    result = runtime.step(ms,state)
    fault = result.pop('fault')
    result['results'] = []
    if fault:
        cmd = world.validate(fault)
        key = 's04_crossing_drop'
        if channels is not None:
            handler = channels.get('perception')
            require(handler and handler(ms,key,cmd)=='','S04 漏检未接入或未生效')
        result['results'].append(dict(origin='event',event=key,command=cmd,trigger_ms=ms,scene_epoch=epoch,
                                      target_created_ms=0,dispatch_ms=ms,effective_ms=ms,error=''))
    return result


class Owner(world.Owner):
    def __init__(self,token,epoch,shape,events,declared,end_ms=None,program=None):
        require(not (events or declared or end_ms),'S04 不允许原生或固定对象')
        config,self.dynamic,self.start = _verified(program,shape)
        super().__init__(token,epoch,dict(shape),events,declared,end_ms,config)

    def step(self,ms,state,traffic,manual,replies=(),publish=None,patch=None,channels=None,dispatch_ms=None):
        _inputs(ms,state,traffic,manual,patch,self.start)
        require(not replies or self.permits.zones,'S04 未声明许可通信')
        packet = super().step(ms,state,traffic,manual,replies,publish,patch,channels,dispatch_ms)
        if self.dynamic:
            packet.update(_dynamic(self.dynamic,ms,state,self.epoch,channels or {}))
        return packet


class Receiver(world.Receiver):
    def __init__(self,token,epoch,program=None,shape=None):
        config,self.dynamic,self.start = _verified(program,shape)
        super().__init__(token,epoch,config,dict(shape))

    def accept(self,ms,packet,traffic,expected_actions=None,state=None,manual=(),patch=None,dispatch_ms=None):
        _inputs(ms,state,traffic,manual,patch,self.start)
        require(not expected_actions and not any(a['error'] for a in packet['results']),
                'S04 未声明动作或动作失败')
        expected = {'token','epoch','ms','results','entities','events','clearances','permits',
                    'event_overrides','manual_triggers','script_contacts','ego_contacts'}
        if self.dynamic:
            delta = _dynamic(self.dynamic,ms,state,self.epoch)
            require(set(packet)==expected|{'s04'} and digest({k:packet[k] for k in delta})==digest(delta),
                    'S04 位置、几何触发、接触或漏检回读不一致')
            packet = dict(packet,entities=[],results=[],script_contacts=[],ego_contacts=[])
            del packet['s04']
        require(set(packet)==expected,'S04 交通回读字段变化')
        items = super().accept(ms,packet,traffic,[],state,manual,patch,dispatch_ms)
        if not self.permits.zones:
            require(packet['permits']==dict(visits={},sends=[],replies=[],last_send=None,last_reply=None),
                    'S04 无许可场景出现许可痕迹')
        return delta['entities'] if self.dynamic else items
