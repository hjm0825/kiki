"""S-owned static objects, advanced by the T100 SDK step before sensor generation."""
import math
import re

from .adapter_core import convex_polygons_distance, oriented_box_corners
from . import script_actor


CHANNELS = ('perception','weather')
STATIC = 1 << 30
POSE = ('x','y','yaw')
SIZE = ('length','width','height')


def object_id(cmd):
    return script_actor.BASE.get(cmd.get('kind'),STATIC)+cmd['id']


def validate(command):
    if isinstance(command,dict) and command.get('op')=='weather':
        from .weather import validate_action
        return validate_action(command)
    if isinstance(command,dict) and command.get('op')=='perception':
        from .sensor_config import fault
        return fault(command)
    if isinstance(command,dict) and 'kind' in command:
        return script_actor.validate(command)
    if not isinstance(command,dict) or command.get('op') not in ('add','move','remove'):
        raise ValueError('未知路障动作')
    op,ident = command['op'],command.get('id')
    if type(ident) is not int or not 0 < ident < STATIC:
        raise ValueError('路障编号无效')
    keys = () if op=='remove' else POSE if op=='move' else POSE+SIZE
    if set(command) != {'op','id',*keys}:
        raise ValueError('路障动作字段不符')
    for key in keys:
        value = command[key]
        if type(value) not in (float,int) or not math.isfinite(value) or key in SIZE and value<=0:
            raise ValueError('路障位姿或尺寸无效')
    return command


def schedule(entries):
    if not isinstance(entries,list):
        raise ValueError('路障事件应为列表')
    unique=set()
    for entry in entries:
        if not isinstance(entry,dict) or set(entry)!={'event','at_ms','command'}:
            raise ValueError('路障事件字段不符')
        event,t = entry['event'],entry['at_ms']
        if not isinstance(event,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,128}',event) or event in unique:
            raise ValueError('路障事件编号无效或重复')
        unique.add(event)
        if type(t) is not int or t<0 or t%50:
            raise ValueError('路障时刻须在 50 ms 仿真步上')
        validate(entry['command'])
        if 'kind' in entry['command'] or entry['command']['op'] in CHANNELS:
            raise ValueError('临时脚本请使用事件或人工操作，不可写入固定路障列表')
    return sorted(entries,key=lambda item:item['at_ms'])


def box(obj):
    return oriented_box_corners(obj['x'],obj['y'],obj['yaw'],obj['length']/2,obj['width']/2)


def ego_box(state,shape):
    dx,dy=(shape['front']-shape['rear'])/2,(shape['left']-shape['right'])/2
    c,s=math.cos(state.yaw),math.sin(state.yaw)
    return oriented_box_corners(state.x+dx*c-dy*s,state.y+dx*s+dy*c,state.yaw,
                                (shape['front']+shape['rear'])/2,(shape['left']+shape['right'])/2)


def placement(event,state,shape):
    """Resolve only manual additions, after the ego has advanced on this tick."""
    cmd=event['command']
    if cmd['op']!='add':
        return cmd,None
    c,s=math.cos(state.yaw),math.sin(state.yaw)
    def world(u,v):
        return [state.x+c*u-s*v,state.y+s*u+c*v]
    ref=event.get('reference','world')
    if ref!='world':
        u,v,a=cmd['x'],cmd['y'],cmd['yaw']
        reach=(abs(math.cos(a))*cmd['length']+abs(math.sin(a))*cmd['width'])/2
        if ref=='boundary':
            u+=shape['front']+reach if u>=0 else -shape['rear']-reach
        elif ref!='axle':
            raise ValueError('未知放置参考点')
        x,y=world(u,v)
        cmd=dict(cmd,x=x,y=y,yaw=state.yaw+a)
        if 'route' in cmd:
            cmd['route']=[world(u+dx,v+dy) for dx,dy in cmd['route']]
        validate(cmd)
    dx,dy=cmd['x']-state.x,cmd['y']-state.y
    u,v=dx*c+dy*s,dy*c-dx*s
    a=cmd['yaw']-state.yaw
    span=(abs(math.cos(a))*cmd['length']+abs(math.sin(a))*cmd['width'])/2
    gap=abs(u)-span-(shape['front'] if u>=0 else shape['rear'])
    return cmd,dict(reference=ref,forward_m=u,left_m=v,projected_gap_m=gap,
                    clearance_m=convex_polygons_distance(box(cmd),ego_box(state,shape)),
                    ego_pose=[state.x,state.y,state.yaw])


def swept_clear(start,end,obstacles):
    """Bound every corner's travel over a subinterval by translation + arc length.

    Distance to the polygon at its midpoint must exceed that bound. Bisect
    ambiguous intervals, rejecting unresolved contact within a millimetre.
    """
    if not obstacles:
        return True
    dx,dy=end['x']-start['x'],end['y']-start['y']
    turn=math.remainder(end['yaw']-start['yaw'],math.tau)
    travel=math.hypot(dx,dy)+abs(turn)*math.hypot(start['length'],start['width'])/2
    if not math.isfinite(travel):
        raise ValueError('路障移动路径无效')
    stack=[(.5,.5)]
    while stack:
        mid,half=stack.pop()
        current=box(dict(start,x=start['x']+mid*dx,y=start['y']+mid*dy,yaw=start['yaw']+mid*turn))
        distance=min(convex_polygons_distance(current,p) for p in obstacles)
        if distance>travel*half:
            continue
        if distance==0 or travel*half<=.001 or half<2**-40:
            return False
        stack.extend([(mid-half/2,half/2),(mid+half/2,half/2)])
    return True


def materialize(command,previous,ms):
    if 'kind' in command:
        return script_actor.apply(command,previous,ms)
    if command['op']=='move':
        return dict(previous,**{k:command[k] for k in POSE})
    return dict(id=STATIC+command['id'],native_id=command['id'],native_type=-1,kind='static',
                source='S',speed=0.,created_ms=ms,**{k:command[k] for k in POSE+SIZE})


def contacts(objects,barriers):
    result=[]
    for actor in objects:
        if actor['kind'] not in ('vehicle','pedestrian'):
            continue
        for barrier in barriers:
            clearance=convex_polygons_distance(box(actor),box(barrier))
            if clearance==0:
                result.append(dict(actor=actor['id'],kind=actor['kind'],static=barrier['id'],
                                   phase='before_actions',source_ms=actor.get('source_ms'),
                                   actor_xy=[actor['x'],actor['y']],static_xy=[barrier['x'],barrier['y']],
                                   speed=actor['speed'],clearance_m=clearance))
    return result


def checked_action(origin,command,trigger):
    if origin=='formal' and trigger and command.get('speed')==-1.:
        from representative_s03 import Runtime
        if isinstance(trigger,Runtime) and trigger.validates_reverse(command):
            return command
    return validate(command)


def advance(live,ms,trigger=None):
    paths,updated={},{}
    for key,v in live.items():
        if v['kind']=='static':
            paths[key]=[(0.,1.,v['x'],v['y'],v['yaw'],0.,0.)]
            updated[key]=v
        else:
            paths[key]=[]
            if v['speed']<0:
                from representative_s03 import Runtime,advance_reverse
                if not (isinstance(trigger,Runtime) and trigger.number==1564
                        and trigger.reversed is not None and trigger.last==ms-50):
                    raise RuntimeError('未核准的对车倒退')
                updated[key]=advance_reverse(v,ms,paths[key])
            else:
                updated[key]=script_actor.advance(v,ms,paths[key])
    return updated,paths


def script_contacts(traffic,live,paths):
    barriers=[o for o in live if o['kind']=='static']
    moving=[o for o in live if o['kind']!='static']
    result=contacts([*traffic,*moving],barriers)
    for i,obj in enumerate(moving):
        for other in [*barriers,*moving[:i]]:
            if convex_polygons_distance(box(obj),box(other))==0.:
                continue
            crossing=script_actor.first_contact(obj,other,paths)
            if crossing and crossing['fraction']>0:
                entry=dict(actor=obj['id'],kind=obj['kind'],phase='between_steps',source_ms=obj['source_ms'],
                           contact_ms=obj['source_ms']-50+50*crossing['fraction'],clearance_m=0.,**crossing)
                if other['kind']=='static':
                    entry.update(static=other['id'],static_xy=entry.pop('other_xy'))
                else:
                    entry.update(other=other['id'],other_kind=other['kind'])
                result.append(entry)
        for other in [*traffic,*moving[:i]]:
            if convex_polygons_distance(box(obj),box(other))==0.:
                result.append(dict(actor=obj['id'],other=other['id'],kind=obj['kind'],
                                   other_kind=other['kind'],phase='before_actions',source_ms=obj['source_ms'],
                                   source='S',other_source=other.get('source'),other_source_ms=other.get('source_ms'),
                                   actor_xy=[obj['x'],obj['y']],other_xy=[other['x'],other['y']],
                                   speed=obj['speed'],clearance_m=0.))
    return result


def ego_contacts(state,previous,shape,live,paths):
    contour=ego_box(state,shape)
    hits=[o for o in live if convex_polygons_distance(contour,box(o))==0.]
    if previous is None or previous.yaw!=state.yaw:
        return hits
    # With constant heading the integrated rear axle path is a line.
    ego=dict(id='ego',length=shape['front']+shape['rear'],width=shape['left']+shape['right'])
    x,y=[sum(values)/4 for values in zip(*ego_box(previous,shape))]
    paths['ego']=[(0.,1.,x,y,state.yaw,state.x-previous.x,state.y-previous.y)]
    for obj in live:
        if obj['kind']=='static' or obj in hits:
            continue
        crossing=script_actor.first_contact(obj,ego,paths)
        if crossing and crossing['fraction']>0:
            hits.append(dict(obj,phase='between_steps',contact=crossing))
    return hits


def engine(program):
    if not program:
        return None
    from .scene_events import Engine
    regular={k:v for k,v in program.items() if k!='formal_obstacle'}
    return Engine(**regular,validate_command=validate)


def revise(runner,patch):
    """Replace only unfired definitions. Preserve clocks and history for every other event."""
    if not patch:
        return runner
    if not runner or runner.fixed or any(runner.count.get(key) for key in patch):
        raise ValueError('固定重放或已经触发的事件不能编辑')
    if any(not row.get('enabled',True) for row in patch.values()):
        raise ValueError('冻结编辑仅支持新增或修改启用的事件')
    updated=engine(dict(events={**runner.events,**patch},elements=runner.elements,
                        baseline=runner.baseline))
    updated.last=runner.last
    updated.weather_event=runner.weather_event
    updated.history=runner.history
    updated.count.update(runner.count)
    updated.active=runner.active
    updated.completed_count=runner.completed_count
    updated.done=runner.done
    updated.latched=runner.latched-patch.keys()
    updated.since={k:v for k,v in runner.since.items() if k[0] not in patch}
    updated.clearances={k:v for k,v in runner.clearances.items() if k[0] not in patch}
    return updated


def event_step(runner,ms,state,traffic,manual,dispatch,permits,results,dispatch_ms):
    if not runner:
        return []
    actors={obj['id']:obj for obj in traffic}
    actors['ego']=dict(x=state.x,y=state.y,speed=state.speed)
    def send(uid,cmd):
        event='/'.join(map(str,uid))
        receipt=dispatch(event,cmd)
        ramp = cmd['op']=='weather' and cmd.get('duration_ms')
        return dict(error=receipt['error'],effective_ms=receipt['effective_ms'],
                    completed_ms=None if ramp else receipt['effective_ms'])
    # A successful dispatch starts a ramp. Only reaching its endpoint satisfies wait dependencies.
    feedback = {}
    for record in runner.active:
        for key,action in record['actions'].items():
            cmd = action['command']
            start = action['effective_ms']
            if cmd['op']!='weather' or start is None or not cmd.get('duration_ms'):
                continue
            uid = (record['event'],record['occurrence'],key)
            if runner.weather_event!='/'.join(map(str,uid)):
                feedback[uid] = dict(error='天气渐变被新操作替代')
            elif ms>=start+cmd['duration_ms']:
                feedback[uid] = dict(completed_ms=ms)
    trace = runner.step(ms,actors,send,[e['trigger'] for e in manual if 'trigger' in e],
                        feedback=feedback,permit=permits.tick,dispatch_ms=dispatch_ms)
    for row in results:
        if row['command']['op']=='weather' and not row['error']:
            runner.weather_event=row['event']
    return trace


def clearances(runner):
    return {'/'.join(map(str,k)):dict(v) for k,v in runner.clearances.items()} if runner else {}


class Owner:
    def __init__(self,token,epoch,shape,events,declared,end_ms=None,program=None):
        from .traffic_permits import Permits
        self.permits=Permits((program or {}).get('elements',{}))
        self.runner=engine(program)
        from .formal_obstacles import create
        self.obstacle_trigger=create(program,shape)
        self.overrides={}
        self.token,self.epoch,self.shape=token,epoch,shape
        self.live,self.planned={},{}
        self.previous=None
        self.last_pose=None
        self.declared=set(declared)
        self.end={int(k):t for k,t in (end_ms or {}).items()}
        for entry in schedule(events):
            self.planned.setdefault(entry['at_ms'],[]).append(entry)

    def execute(self,command,actors,ego,ms,requested_ms):
        op=command['op']
        key=object_id(command)
        occupied={obj['id'] for obj in actors}
        if key in occupied or key in self.declared:
            return '原生静物编号冲突' if 'kind' not in command else '原生对象编号冲突'
        old=self.live.get(key)
        if old and old['created_ms']>requested_ms:
            return '操作所指的路障实例已变化' if 'kind' not in command else '脚本实例已变化'
        if op=='remove':
            if not old:
                return '待撤路障不存在' if 'kind' not in command else '临时脚本对象不存在'
            del self.live[key]
            return ''
        if (old is None)!=(op=='add'):
            return '临时脚本对象已存在或目标不存在' if 'kind' in command else '路障已存在或移动目标不存在'
        if op=='script' and command.get('speed',0)>0 and not command.get('route',old['route']):
            return '脚本已到终点，请指定新路线'
        if any(key not in self.end or ms<=self.end[key] for key in self.declared-occupied):
            return '当前步缺少原生对象，无法确认落点'
        candidate=materialize(command,old,ms)
        polygons=[ego]+[box(a) for a in actors]+[box(b) for k,b in self.live.items() if k!=key]
        if not swept_clear(old or candidate,candidate,polygons):
            return '实际落点或移动扫掠与实体冲突'
        self.live[key]=candidate
        return ''

    def step(self,ms,state,traffic,manual,replies=(),publish=None,patch=None,channels=None,dispatch_ms=None):
        if (self.previous is not None and ms!=self.previous+50) or (self.previous is None and ms!=0):
            raise RuntimeError('路障世界帧时钟不连续')
        self.previous=ms
        if patch:
            self.runner=revise(self.runner,patch)
            self.overrides.update(patch)
        ids={o['id'] for o in traffic}
        if len(ids)!=len(traffic) or ids & self.live.keys():
            raise RuntimeError('世界实体编号冲突')
        ego=ego_box(state,self.shape)
        # The vehicle step finishes before any actions at this timestamp.
        # A simultaneous removal cannot retroactively erase a contact.
        self.live,paths=advance(self.live,ms,self.obstacle_trigger)
        before=[script_actor.public(v) for v in self.live.values()]
        initial_contacts=script_contacts(traffic,before,paths)
        hits=ego_contacts(state,self.last_pose,self.shape,before,paths)
        self.last_pose=state
        results=[]
        changed=set()
        def apply(origin,event):
            command=checked_action(origin,event['command'],self.obstacle_trigger)
            measured=None
            channel=command['op'] in CHANNELS
            if origin=='manual' and not channel:
                command,measured=placement(event,state,self.shape)
            if type(event['at_ms']) is not int or not 0<=event['at_ms']<=ms:
                raise RuntimeError('路障请求时刻无效')
            key=command['op'] if channel else object_id(command)
            if origin=='manual' and event.get('scene_epoch')!=self.epoch:
                raise RuntimeError('人工操作与仿真代次不同')
            if key in changed:
                error='同一仿真步该对象已有生效操作'
            elif channel:
                handler=(channels or {}).get(key)
                error=handler(ms,event['event'],command) if handler else '运行未接入此通道'
            elif (origin=='manual' and command['op']!='add' and key in self.live and
                  self.live[key]['created_ms']!=event.get('target_created_ms')):
                error='操作所指的路障实例已变化' if 'kind' not in command else '脚本实例已变化'
            else:
                error=self.execute(command,traffic,ego,ms,event['at_ms'])
            if not error:
                changed.add(key)
            results.append(dict(origin=origin,event=event['event'],command=command,trigger_ms=event['at_ms'],
                                scene_epoch=self.epoch,target_created_ms=event.get('target_created_ms'),
                                dispatch_ms=ms,effective_ms=None if error else ms,error=error))
            if measured is not None:
                results[-1]['placement']=measured
            return results[-1]
        for e in self.planned.get(ms,[]):
            apply('scene',e)
        extra={}
        if self.obstacle_trigger:
            if manual or traffic or patch:
                raise RuntimeError('正式静障条件出现未声明输入')
            proof,action=self.obstacle_trigger.step(ms,state,before,dispatch_ms)
            extra['formal_obstacle']=proof
            if action:
                apply('formal',action)
        for e in manual:
            if 'trigger' not in e:
                apply('manual',e)
            elif (e.get('scene_epoch')!=self.epoch or not self.runner or e['trigger'] not in self.runner.events):
                raise RuntimeError('人工触发目标或代次无效')
        self.permits.begin(ms,state,replies,publish)
        trace=event_step(self.runner,ms,state,[*traffic,*before],manual,
            lambda key,cmd:apply('event',dict(event=key,command=cmd,at_ms=ms)),self.permits,results,dispatch_ms)
        items=[script_actor.public(v) for v in self.live.values()]
        return dict(token=self.token,epoch=self.epoch,ms=ms,results=results,entities=items,**extra,
                    events=trace,clearances=clearances(self.runner),permits=self.permits.frame,event_overrides=dict(self.overrides),
                    manual_triggers=[e for e in manual if 'trigger' in e],
                    script_contacts=initial_contacts,ego_contacts=hits)


class Receiver:
    """Check the independent worker's response against observed transitions before recording."""
    def __init__(self,token,epoch,program=None,shape=None):
        self.shape=shape
        self.last_pose=None
        from .traffic_permits import Permits
        self.permits=Permits((program or {}).get('elements',{}))
        self.runner=engine(program)
        from .formal_obstacles import create
        self.obstacle_trigger=create(program,shape)
        self.overrides={}
        self.token,self.epoch=token,epoch
        self.live={}
        self.last=-50

    def accept(self,ms,packet,traffic,expected_actions=None,state=None,manual=(),patch=None,dispatch_ms=None):
        if (not isinstance(packet,dict) or packet.get('token')!=self.token or packet.get('epoch')!=self.epoch
                or ms!=self.last+50 or packet.get('ms')!=ms or not isinstance(packet.get('entities'),list)
                or not isinstance(packet.get('results'),list)):
            raise RuntimeError('路障状态缺失、错代或时刻不一致')
        expected,paths=advance(self.live,ms,self.obstacle_trigger)
        before=[script_actor.public(v) for v in expected.values()]
        if self.shape:
            if packet.get('ego_contacts')!=ego_contacts(state,self.last_pose,self.shape,before,paths):
                raise RuntimeError('主车接触记录与操作前实体不一致')
        if patch:
            self.runner=revise(self.runner,patch)
            self.overrides.update(patch)
        if packet.get('event_overrides',{})!=self.overrides:
            raise RuntimeError('冻结事件修改与运行回读不一致')
        if self.obstacle_trigger:
            if manual or traffic or patch:
                raise RuntimeError('正式静障条件出现未声明输入')
            proof,action=self.obstacle_trigger.step(ms,state,before,dispatch_ms)
            if packet.get('formal_obstacle')!=proof:
                raise RuntimeError('正式静障触发帧或间距与 SDK 复算不符')
            if action:
                expected_actions=list(expected_actions or [])
                expected_actions.append(('formal',action['event'],ms,action['command']))
                replies=[r for r in packet['results'] if r['origin']=='formal']
                if len(replies)!=1 or replies[0].get('target_created_ms')!=action['target_created_ms']:
                    raise RuntimeError('正式动作代次或回执数不符')
        elif 'formal_obstacle' in packet or any(r['origin']=='formal' for r in packet['results']):
            raise RuntimeError('未声明的正式静障动作')
        permits=packet.get('permits',{})
        if self.permits.zones:
            replies=permits.get('replies',[])
            self.permits.begin(ms,state,[r for r in replies if r['phase']=='before'],lambda raw: None)
        if self.runner:
            if packet.get('manual_triggers')!=[e for e in manual if 'trigger' in e]:
                raise RuntimeError('人工触发与实际请求不同')
            pending=iter([reply for reply in packet['results'] if reply['origin']=='event'])
            expected_actions=list(expected_actions or [])
            def check(key,cmd):
                reply=next(pending,None)
                if not reply or reply['event']!=key or reply['command']!=cmd:
                    raise RuntimeError('事件动作与下发清单不符')
                expected_actions.append(('event',key,ms,cmd))
                return reply
            trace=event_step(self.runner,ms,state,[*traffic,*before],manual,check,self.permits,packet['results'],dispatch_ms)
            if packet.get('clearances',{})!=clearances(self.runner):
                raise RuntimeError('清障接近、停稳或等待计时与实测帧不符')
            if packet.get('events')!=trace or next(pending,None):
                raise RuntimeError('事件条件、动作或反馈记录不一致')
        if self.permits.zones:
            self.permits.receive([r for r in replies if r['phase']=='after'],'after')
            if permits!=self.permits.frame:
                raise RuntimeError('许可访问、应答或发送记录与事件不一致')
        if not self.permits.zones and (permits.get('sends') or permits.get('replies')):
            raise RuntimeError('无区域时出现许可通信')
        if expected_actions is not None:
            if state is not None and self.shape:
                additions={e['event']:placement(e,state,self.shape) for e in manual
                           if e.get('command',{}).get('op')=='add'}
                expected_actions=[(origin,k,t,additions[k][0] if origin=='manual' and k in additions else cmd)
                                  for origin,k,t,cmd in expected_actions]
                for r in packet['results']:
                    if r['origin']=='manual' and r['event'] in additions and r.get('placement')!=additions[r['event']][1]:
                        raise RuntimeError('主车相对放置间距与执行帧不一致')
            observed=[(r['origin'],r['event'],r['trigger_ms'],r['command']) for r in packet['results']]
            if observed!=expected_actions:
                raise RuntimeError('路障回读动作与下发清单不符')
        changed=set()
        manual_targets={e['event']:e.get('target_created_ms') for e in manual}
        for reply in packet['results']:
            cmd=checked_action(reply['origin'],reply['command'],self.obstacle_trigger)
            key=cmd['op'] if cmd['op'] in CHANNELS else object_id(cmd)
            if (reply['scene_epoch']!=self.epoch or reply['dispatch_ms']!=ms or
                    reply['effective_ms']!=(None if reply['error'] else ms)):
                raise RuntimeError('路障动作时间错误')
            if reply['error']:
                if ms==0 and reply['origin']=='scene' and cmd['op']=='add':
                    raise RuntimeError(f"初始路障 {cmd['id']} 未生效：{reply['error']}")
                continue
            if cmd['op'] in CHANNELS:
                if key in changed:
                    raise RuntimeError('同一步重复应用通道干预')
                changed.add(key)
                continue
            if (key not in expected)!=(cmd['op']=='add') or key in changed:
                raise RuntimeError('路障动作与上一帧不一致')
            if reply['origin']=='manual' and reply['event'] in manual_targets and cmd['op']!='add':
                if (reply.get('target_created_ms')!=manual_targets[reply['event']]
                        or expected[key]['created_ms']!=reply.get('target_created_ms')):
                    raise RuntimeError('目标实例创建时刻不一致')
            changed.add(key)
            if cmd['op']=='remove':
                del expected[key]
            else:
                new=materialize(cmd,expected.get(key),ms)
                if self.shape and state is not None:
                    obstacles=[ego_box(state,self.shape)]+[box(o) for o in traffic]
                    obstacles.extend(box(o) for k,o in expected.items() if k!=key)
                    if not swept_clear(expected.get(key,new),new,obstacles):
                        raise RuntimeError('成功回执与执行帧实体或扫掠冲突')
                expected[key]=new
        entities=[script_actor.public(v) for v in expected.values()]
        if packet['entities']!=entities or expected.keys() & {o['id'] for o in traffic}:
            raise RuntimeError('路障回读缺失或重号')
        if packet.get('script_contacts')!=script_contacts(traffic,before,paths):
            raise RuntimeError('脚本车接触记录不一致')
        self.last,self.live=ms,expected
        self.last_pose=state
        return entities
