"""Independently advance and compare the P2 world and receiver before handing a frame to S."""
from copy import deepcopy
from adapter import editable_world as world
from adapter.adapter_core import convex_polygons_distance
from formal import digest,require


class _Stream:
    def __init__(self,case,shape):
        kind=case['program']['p2_world']['kind']
        if kind=='traffic':
            from .traffic import Traffic
            self.runtime=Traffic(case)
            self.field='s04'
        elif kind=='presence':
            from .presence import Presence
            self.runtime=Presence(case)
            self.field='s07'
        elif kind=='intrusion':
            from .protection import Intrusion
            self.runtime=Intrusion(case)
            self.field='s09'
        else:
            from .narrow import Narrow
            self.runtime=Narrow(case)
            self.field='s03'
        self.shape=shape
        self.live={}
        self.previous=None

    def step(self,ms,state,inputs,base):
        entities,proof,fault=self.runtime.step(ms,state,inputs)
        live={a['id']:a for a in entities}
        require(len(live)==len(entities) and not live.keys() & {a['id'] for a in base},
                '脚本对象重号')
        paths={}
        turning=[]
        for key,o in live.items():
            if key not in self.live:
                require(o['created_ms']==ms,'实体首次出现与创建代次不符')
                obstacles=[world.ego_box(state,self.shape)]+[world.box(t) for t in base+entities if t!=o]
                require(all(convex_polygons_distance(world.box(o),b)>0. for b in obstacles),'实体投放与已有对象冲突')
            else:
                before=self.live[key]
                require(before['created_ms']==o['created_ms'],'脚本对象代次漂移')
                if before['yaw']!=o['yaw']:
                    turning.append(key)
                    paths[key]=[]
                else:
                    paths[key]=[(0.,1.,before['x'],before['y'],before['yaw'],
                                 o['x']-before['x'],o['y']-before['y'])]
        for o in base:
            require(o['kind']=='static','禁止夹带未经核对的其他动态对象')
            paths[o['id']]=[(0.,1.,o['x'],o['y'],o['yaw'],0.,0.)]
        prior=[live[k] for k in self.live if k in live]
        hits=world.ego_contacts(state,self.previous,self.shape,prior,paths)
        contacts=world.script_contacts([],prior+base,paths)
        proof.update(turning=turning,ego_turning=self.previous is not None and self.previous.yaw!=state.yaw)
        self.live,self.previous=deepcopy(live),deepcopy(state)
        return dict(entities=entities,ego_contacts=hits,script_contacts=contacts,fault=fault,
                    **{self.field:proof})


class Duplex:
    def __init__(self,case,shape,epoch):
        self.writer=_Stream(deepcopy(case),deepcopy(shape))
        self.reader=_Stream(deepcopy(case),deepcopy(shape))
        self.epoch=epoch

    def inject(self,ms,state,packet,channels):
        inputs={}
        if channels and channels.get('probe') is not None:
            inputs['probe']=channels['probe'](ms)
        delta=self.writer.step(ms,state,inputs,packet['entities'])
        read=self.reader.step(ms,state,deepcopy(inputs),packet['entities'])
        require(digest(delta)==digest(read),'世界与独立接收端的运动、实体或故障指令不一致')
        fault=delta.pop('fault')
        if fault:
            command=world.validate(fault)
            key=self.writer.field+'_drop'
            handler=channels.get('perception') if channels else None
            require(handler and handler(ms,key,command)=='','漏检指令无通道或未实际生效')
            packet['results'].append(dict(origin='event',event=key,command=command,
                trigger_ms=ms,dispatch_ms=ms,effective_ms=ms,scene_epoch=self.epoch,
                target_created_ms=0,error=''))
        for key in ('entities','ego_contacts','script_contacts'):
            packet[key].extend(delta.pop(key))
        packet.update(delta)

    def observe(self,ms,item):
        for stream in (self.writer,self.reader):
            stream.runtime.observe(ms,stream.previous,deepcopy(item))
