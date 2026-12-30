"""Q27.3 input sources. Neither the requested band nor a measured distance grants motion."""
from copy import deepcopy
from math import cos, pi, sin

from adapter import script_actor
from formal import digest,require
from formal_native_inputs import frozen_car
from ..scenarios import STEP,pose

PHYSICAL='Q27.3-physical-v1'
SENSOR='Q27.3-sensor-v1'
REENTRY='解除期间再次侵入'
INITIAL={'红区退出':.06,'红退橙':.06,'红退黄':.06,'橙区退出':.176,
         '停车前目标离开':.176,REENTRY:.176}
TARGET={'红区退出':.85,'红退橙':.16,'红退黄':.42,'橙区退出':.85,
        '停车前目标离开':.85}


def configure(task,supplement):
    """Keep the signed row and all original S inputs. Only an explicit supplement adds a body."""
    p=task['condition']['params']
    transition=p['transition']
    require(transition in INITIAL,'未知 Q27.3 保护转换')
    if supplement is not None:
        require(supplement==PHYSICAL and transition==REENTRY and task['slot'] in (3892,3893,3894),
                '补充实体仅单列于 Q27.3 再侵入专项')
        task.update(supplement=PHYSICAL,layer='新增',display_id=task['display_id']+'-'+PHYSICAL,
                    label=task['label']+' 新增实体再侵入专项')
        task['program']['p2_world']=dict(kind='intrusion',cid=task['cid'],supplement=PHYSICAL)
    # Gaps are measured from the nominal straight left body edge. During yaw changes
    # the World separately measures the entire rotated polygon and swept lower bound.
    profile=dict(source='P2-'+(PHYSICAL if supplement else SENSOR),physical=bool(supplement),
                 transition=transition,kind='pedestrian',script_id=29,
                 length_m=.5,width_m=.5,height_m=1.7,origin_y_m=task['layout']['origin'][1],
                 at_x_m=190.,offset_x_m=.75,stopped_speed_mps=.005,
                 dwell_ms=round(p['stopped_hold_s']*1000)+100,step_ms=STEP)
    if transition==REENTRY:
        # 450 ms from first departure to re-entry. Keep a single object identity.
        # Each row is [nominal side gap in m, yaw in rad]. The actor turns in place.
        profile['path']=[[g,pi/2] for g in (.176,.244,.375,.50)]+[
            [.50,pi/2-.83*i] for i in (1,2,3)]+[
            [g,-pi/2] for g in (.50,.335,.220,.176)]
    else:
        # Nonphysical transitions, including synthetic red, never add an S entity.
        profile['path']=[[g,pi/2] for g in (INITIAL[transition],TARGET[transition])]
    task.update(challenge_profile=profile,source=profile['source'])


class Intrusion:
    """Present-time stimulus. Context, observation delivery and LP outcome are checked separately."""
    def __init__(self,case):
        self.p=case['challenge_profile']
        self.shape=frozen_car()['envelope_m']
        self.path=self.p['path']
        self.first=self.still=self.exit=self.final=self.x=None
        self.actor=None
        self.last=-STEP
        self.transition=self.p['transition']
        if self.p['physical']:
            require(case['program']['p2_world']==dict(kind='intrusion',cid=digest(case['condition']),
                    supplement=PHYSICAL) and self.transition==REENTRY,'补充实体身份不符')

    def _index(self,ms,x,speed):
        p=self.p
        if self.first is None:
            if x<p['at_x_m']:return None
            self.first=ms
            self.x=x+p['offset_x_m']
        if self.exit is None:
            if abs(speed)<=p['stopped_speed_mps']:
                if self.still is None:self.still=ms
            else:self.still=None
            if self.transition=='停车前目标离开':
                if ms>self.first and abs(speed)>.05:self.exit=ms
            elif self.still is not None and ms-self.still>=p['dwell_ms']:
                self.exit=ms
        if self.exit is None:return 0
        i=min((ms-self.exit)//STEP,len(self.path)-1) if self.transition==REENTRY else 1
        if i==len(self.path)-1 and self.final is None:self.final=ms
        return i

    def _sample(self,ms,x,speed):
        p=self.p
        i=self._index(ms,x,speed)
        proof=dict(source=p['source'],physical=p['physical'],transition=self.transition,
                   source_ms=ms,trigger_ms=self.first,still_since_ms=self.still,
                   exit_start_ms=self.exit,final_input_ms=self.final,index=i)
        if i is None:return None,proof
        gap,yaw=self.path[i]
        v=0.
        if self.exit is not None and i+1<len(self.path):
            v=abs(self.path[i+1][0]-gap)*1000/STEP
        y=p['origin_y_m']+self.shape['left']+p['width_m']/2+gap
        proof.update(nominal_gap_m=gap,object_id=str(script_actor.BASE[p['kind']]+p['script_id']))
        return dict(x=self.x,y=y,yaw=yaw,speed=v),proof

    def step(self,ms,state,inputs):
        p=self.p
        require(p['physical'] and ms==self.last+STEP,'实体脚本来源或时钟不符')
        self.last=ms
        sample,proof=self._sample(ms,state.x,state.speed)
        if not sample:return [],proof,None
        def update(**values):
            cmd=script_actor.validate(dict(id=p['script_id'],kind=p['kind'],**values))
            self.actor=script_actor.apply(cmd,self.actor,ms)
        route=[[sample['x'],sample['y']]]
        if self.actor is None:
            update(op='add',length=p['length_m'],width=p['width_m'],height=p['height_m'],
                   route=route,**sample)
        else:
            update(op='move',x=sample['x'],y=sample['y'],yaw=sample['yaw'])
            update(op='script',speed=sample['speed'],route=route)
            self.actor['source_ms']=ms
        return [script_actor.public(self.actor)],proof,None

    def observe(self,ms,state,item):
        # A business receipt does not move this independently scripted object.
        pass

    def view(self,ms,context,observed,frame):
        p=self.p
        require(not p['physical'] and frame['sim_ms']==ms==self.last+STEP,
                '模拟感知输入不属于当前帧')
        self.last=ms
        hdr=observed.get('header') or {}
        fresh=(observed.get('complete') is True and hdr.get('context')==context and
               hdr.get('source')=='perception' and hdr.get('instance')==context.get('task') and
               hdr.get('stamp_ms')==ms and hdr.get('expires_ms',-1)>=ms and
               type(observed.get('objects')) is list)
        if not fresh:
            self.still=None
            proof=dict(source=p['source'],physical=False,source_ms=ms,applied=False,
                       reason='missing_or_stale_sensor',transition=self.transition)
            frame['world']['s09']=proof
            frame['challenge']=deepcopy(proof)
            return observed
        sample,proof=self._sample(ms,frame['x'],frame['speed'])
        proof['applied']=bool(sample)
        frame['world']['s09']=proof
        frame['challenge']=deepcopy(proof)
        if not sample:return observed
        obj=dict(id=proof['object_id'],kind=p['kind'],pose=pose(sample['x'],sample['y'],sample['yaw']),
                 vx=sample['speed']*cos(sample['yaw']),vy=sample['speed']*sin(sample['yaw']),
                 length=p['length_m'],width=p['width_m'],dynamic=True)
        require(all(str(o['id'])!=obj['id'] for o in observed['objects']),'模拟感知与实测对象重号')
        result=deepcopy(observed)
        result['objects'].append(obj)
        frame['challenge']['object']=deepcopy(obj)
        return result
