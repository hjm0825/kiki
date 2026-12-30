"""Q21 motion for signed P2 extensions. Keep S's original selected scenarios separate."""
from copy import deepcopy
from math import isfinite

from adapter import editable_world as world
from formal import PLAN, digest, require
import formal_crossing
import formal_meeting
from formal_narrow import ORIGIN, verify_profile, walls
import formal_narrow_block as block
from formal_native_inputs import frozen_car
import formal_wall_gap

X,Y=ORIGIN
VERSION='P2-Q21-motion-v1'


def inputs(row):
    """Freeze the actual walls and commands, never a reference pose or a scripted ego."""
    q,p=row['clause'],row['params']
    require(row['category']=='S03' and p['preset_narrow'] is False,'禁止预置窄通道模式')
    commands={}
    if q=='Q21.9':
        data=formal_crossing.inputs(row,frozen_car()['envelope_m'])
        barriers=data['barriers']
        events=data['draft']['events']
        # Only take actions. The reference line cannot locate the front corner in a turn.
        commands['place']=events['q21_wait']['actions']['place']['command']
        commands.update({k:v['command'] for k,v in events['q21_cross']['actions'].items()})
    elif q in ('Q21.11','Q21.12'):
        barriers,commands['place']=formal_meeting.inputs(row,frozen_car())
        require(row['cases']==['S03-08-05'] and p['other_mps'] in (.5,1.,1.5),'会车脚本或速度变化')
        for key,v in (('enter',p['other_mps']),('collision_stop',0.)):
            commands[key]=dict(op='script',kind='vehicle',id=commands['place']['id'],speed=v)
    elif q=='Q21.15':
        data=formal_wall_gap.inputs(row)
        barriers=data['barriers']
        commands['wall_drop']=data['draft']['events']['q21_wall']['actions']['drop']['command']
    else:
        require(q=='Q21.16' and block.matches(row),'非原始窄通道阻塞条件')
        profile=[(p['entry_m'],p['exit_m'],2.,2.)]
        barriers=walls(profile)
        verify_profile(profile,barriers)
        if 'clear' in p:
            require(p['clear']==dict(speed_abs_mps=.05,confirm_s=1,wait_s=5,reset_on_excess=True),
                    '停稳与清障条件变化')
    spec=dict(version=VERSION,source=PLAN,condition=row['id'],cid=digest(row),
              case=row['cases'][0],origin=list(ORIGIN),barriers_sha256=digest(barriers),
              commands=commands)
    return dict(barriers=barriers,draft={}),dict(events={},elements={},formal_obstacle=spec)


def engines(case,token,epoch,shape):
    """Use the native S action and readback path, with one pose trigger per endpoint."""
    frozen_car(shape)
    owner=world.Owner(token,epoch,deepcopy(shape),deepcopy(case['objects']),[])
    receiver=world.Receiver(token,epoch,shape=deepcopy(shape))
    for endpoint in (owner,receiver):
        endpoint.obstacle_trigger=Motion(case,endpoint.shape)
    return owner,receiver


class Motion:
    def __init__(self,case,shape):
        self.row=deepcopy(case['condition'])
        data,program=inputs(self.row)
        self.spec=program['formal_obstacle']
        require(case['layer']=='扩展' and case['source']=='P2-Q28-R1'
                and case['cid']==self.spec['cid'] and digest(case['inputs'])==digest(data)
                and digest(case['objects'])==self.spec['barriers_sha256']
                and digest(case['program'])==digest(program),'扩展窄道来源、实体、动作或条件漂移')
        self.barriers=data['barriers']
        self.commands=self.spec['commands']
        self.shape=shape
        self.p=self.row['params']
        self.last=-50
        self.axle=self.head=self.fired=None
        self.hold=self.finished=self.stopped=None
        self.placed=self.low=self.confirmed=self.cleared=None
        self.resets=0

    def step(self,ms,pose,objects,dispatch_ms):
        require(type(ms) is int and ms==self.last+50 and all(isfinite(v) for v in
                (pose.x,pose.y,pose.yaw,pose.speed)),'窄道时钟、位姿或速度无效')
        self.last=ms
        xs,ys=zip(*world.ego_box(pose,self.shape))
        front=max(xs)
        proof=dict(ms=ms,case=self.spec['case'],front_m=front-X,axle_m=pose.x-X,dispatch_ms=dispatch_ms)
        action=None
        if not ms:
            require(not objects,'窄道初始帧夹带其他实体')
            if 'place' in self.commands:
                action=self._issue('place')
        elif 'place' in self.commands:
            key=world.object_id(self.commands['place'])
            actor,=[o for o in objects if o['id']==key]
            require(actor['source']=='S' and actor['created_ms']==0 and actor['source_ms']==ms,
                    '脚本车或行人代次、时钟漂移')
            if self.row['clause']=='Q21.9':
                action=self._cross(ms,actor,front,proof)
            else:
                action=self._meet(ms,actor,pose.speed,xs,ys,proof)
        elif 'wall_drop' in self.commands:
            cmd=self.commands['wall_drop']
            target,=[o for o in objects if o['id']==cmd['target_id']]
            require(target['kind']=='static' and target['source']=='S' and target['created_ms']==0
                    and (target['y']>Y)==(self.p['side']=='左'),'漏检目标非原侧墙')
            proof.update(target_id=target['id'],frames=cmd['frames'])
            if self.fired is None and self.axle<X+50.<=pose.x:
                self.fired=ms
                action=self._issue('wall_drop',0)
        else:
            action=self._block(ms,pose,proof)
        self.axle,self.head=pose.x,front
        proof.update(fired_ms=self.fired,hold_ms=self.hold,finished_ms=self.finished,
                     script_stop_ms=self.stopped,low_ms=self.low,confirmed_ms=self.confirmed,
                     resets=self.resets,clear_ms=self.cleared)
        return proof,action

    def _issue(self,tag,target=None,command=None):
        cmd=deepcopy(self.commands[tag] if command is None else command)
        return dict(at_ms=self.last,event='s03_'+tag,command=world.validate(cmd),target_created_ms=target)

    def _cross(self,ms,actor,front,proof):
        p=self.p['pedestrian']
        x=X+self.p['opening_s_m']
        gap,before=x-front,x-self.head
        wanted=p['front_gap_m']
        proof.update(gap_m=gap,before_m=before,target_m=wanted)
        if self.fired is None:
            if gap<=wanted<before:
                self.fired=ms
                return self._issue('start',0)
            return
        if actor['speed']==0 and self.finished is None:
            if actor['y']==Y+p['offset_m'][1]:
                self.finished=ms
            else:
                require(p['center_hold_s'] and actor['y']==Y,'行人未在规定位置停稳')
                if self.hold is None:self.hold=ms
                if ms-self.hold==p['center_hold_s']*1000:
                    return self._issue('resume',0)

    def _meet(self,ms,actor,speed,xs,ys,proof):
        ox,oy=zip(*world.box(actor))
        gap=min(ox)-max(xs)
        side=max(min(oy)-max(ys),min(ys)-max(oy))
        wall=Y+self.p['width_m']/2-max(oy)
        require(abs(wall-self.p['right_wall_gap_m'])<1.e-8,'对向车未保持原右墙净距')
        proof.update(opposing_gap_m=gap,lateral_gap_m=side,other_front_m=min(ox)-X,
                     right_wall_gap_m=wall,other_mps=actor['speed'])
        if self.fired is None:
            if self.head<X+self.p['entry_m']<=max(xs):
                self.fired=ms
                return self._issue('enter',0)
            return
        # Same relative one-step guard as the selected S03-08-05 script.
        # A script stop cannot stand in for the ego yielding or passing.
        budget=.05*(max(self.p['limit_mps'],abs(speed))+actor['speed'])
        if (self.stopped is None and actor['speed']>0 and side<=0 and
                min(ox)>=min(xs) and gap<=budget+1.e-8):
            self.stopped=ms
            return self._issue('collision_stop',0)

    def _block(self,ms,pose,proof):
        if self.cleared is not None:return
        action=None
        if self.fired is None:
            if not self.axle<X+50.<=pose.x:return
            self.fired=ms
            self.placed=block.placement(self.row,self.shape,pose)
            proof['placement']=block.projection(self.row,self.shape,pose,self.placed,self.barriers)
            action=self._issue('block',command=self.placed)
        if abs(pose.speed)>.05:
            self.resets+=int(self.low is not None)
            self.low=self.confirmed=None
        elif self.low is None:
            self.low=ms
        elif ms-self.low==1000:
            self.confirmed=ms
        if 'clear' in self.p and self.confirmed is not None and ms-self.confirmed==5000:
            self.cleared=ms
            return self._issue('clear',self.fired,dict(op='remove',id=self.placed['id']))
        return action
