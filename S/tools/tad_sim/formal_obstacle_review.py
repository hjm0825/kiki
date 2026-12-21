"""按原始实测帧核对 Q19/Q20 增删障碍。与执行端分开重算首次满足条件的时刻及车身投影。"""
from collections import deque
import math
from types import SimpleNamespace

from adapter.editable_world import box,ego_box,object_id
from adapter.adapter_core import convex_polygons_distance
from formal import require


class ObstacleAudit:
    def __init__(self,spec,shape,epoch,recorded):
        self.spec,self.shape,self.epoch=spec,shape,epoch
        self.case=spec['case']
        self.events=recorded
        self.actual=[]
        self.history=deque(maxlen=21)
        self.started=self.stop=self.decided=self.applied=None
        self.report=dict(case=self.case,status='未触发',reason='观察结束前未满足规定触发条件')
        self.created={}
        self.attempted=None
        self.target=object_id(spec['add'] if 'add' in spec else spec['source'])

    def due(self,f,marks):
        t=f['sim_ms']
        x,y=self.spec['origin']
        s=f['x']-x
        dy=f['y']-y
        v=f['speed']
        last=self.history[-1] if self.history else None
        self.history.append((s,v))
        if self.started is None and f['task_start_ms'] is not None and t>f['task_start_ms'] and v>.05:
            self.started=t
        if self.decided is not None or self.started is None:
            return False
        speeds=[r[1] for r in self.history]
        if self.case=='S01-05':
            if abs(v)>.05 or not (0<=49-s<=25 and abs(dy-1.5)<=3):
                self.stop=None
            elif self.stop is None:
                self.stop=t
            if self.stop is not None and t==self.stop+6000:
                marks.update(clearance_low=self.stop,clearance_confirmed=self.stop+1000)
                return True
        elif self.case=='S01-09':
            return bool(last and 0<=49-s<=25 and last[0]<s and v<last[1] and max(speeds)-v>=.05)
        elif self.case=='S01-10':
            # 直接投影四角，不依赖执行端给出的车身越线值。
            shape=self.shape
            left=max(dy+u*math.sin(f['yaw'])+w*math.cos(f['yaw'])
                     for u in (-shape['rear'],shape['front']) for w in (-shape['right'],shape['left']))
            return v>.05 and left>1.5 and s<50
        elif self.case=='S01-11':
            return (len(speeds)==21 and t-self.started>=1000 and min(speeds)>.05 and
                    max(speeds)-min(speeds)<=.05 and s>self.history[0][0])
        elif self.case=='S02-07' and last and last[0]<=40<s:
            marks['section_40']=t
            if 1.5<dy<=4.5:
                return True
            self.decided=t
            self.report.update(reason='首次越过横断线时后轴不在左车道',section_y_m=dy)
        return False

    def placement(self,f,cmd,packet):
        template=self.spec['add']
        require(set(cmd)==set(template) and all(cmd[k]==template[k] for k in ('op','id','height','width','length'))
                and cmd['yaw']==f['yaw'],'实际投放朝向、轮廓或编号')
        pose=SimpleNamespace(**{k:f[k] for k in ('x','y','yaw')})
        c,s=math.cos(pose.yaw),math.sin(pose.yaw)
        def project(p):
            return (p[0]-pose.x)*c+(p[1]-pose.y)*s
        poly=ego_box(pose,self.shape)
        gap=min(map(project,box(cmd)))-max(map(project,poly))
        left=(cmd['y']-pose.y)*c-(cmd['x']-pose.x)*s
        measured=packet['placement']
        distance=convex_polygons_distance(poly,box(cmd))
        require(abs(gap-template['x'])<1e-7 and abs(left)<1e-7 and
                abs(measured['projected_gap_m']-gap)<1e-7 and abs(measured['clearance_m']-distance)<1e-7
                and abs(measured['left_m']-left)<1e-7 and measured['reference']=='boundary'
                and measured['ego_pose']==[pose.x,pose.y,pose.yaw],'实际车头间距或投放点漂移')
        self.report.update(gap_m=gap,clearance_m=distance,object_pose=[cmd[k] for k in ('x','y','yaw')],
                           ego_pose=measured['ego_pose'])
        if self.case=='S02-07' and not 1.5<cmd['y']-self.spec['origin'][1]<=4.5:
            self.report['drift']='B 实际落点不在左侧车道'

    def check(self,f,barriers,marks):
        """在当前时刻应用已证实动作，保留动作前的扫掠证据，返回操作后的实体。"""
        t=f['sim_ms']
        if t==0:
            self.created={k:0 for k in barriers}
        w=f['world']
        proof=w['formal_obstacle']
        for action in w['results']:
            self.actual.append(dict(sim_ms=t,object_id=object_id(action['command']),action='barrier',params=action))
        actions=[a for a in w['results'] if a['origin']=='formal']
        fire=self.due(f,marks)
        require(len(actions)==int(fire),'静障事件未按首个命中帧执行或重复执行')
        if fire:
            self.decided=t
            self.attempted=True
            marks['trigger']=t
            a,=actions
            cmd=a['command']
            require(a['event']=='formal_'+self.case and a['trigger_ms']==a['dispatch_ms']==t and
                    a['scene_epoch']==self.epoch and a['effective_ms']==(None if a['error'] else t)
                    and object_id(cmd)==self.target,'正式动作执行身份与时刻')
            if 'add' in self.spec:
                require(a['target_created_ms'] is None and self.target not in barriers,'新增对象代次错误')
                self.placement(f,cmd,proof)
            else:
                require(cmd==dict(op='remove',id=1) and a['target_created_ms']==0
                        and self.target in barriers and self.created[self.target]==0,'清障对象身份或创建代次')
                if self.case=='S01-05':
                    clock=proof['clearance']
                    require(clock['near'] and clock['target_valid'] and clock['low_ms']==self.stop
                            and clock['confirmed_ms']==t-5000 and clock['trigger_ms']==t,'清障计时回执')
            self.report['receipt']=a
            if a['error']:
                self.report.update(status='干预被拒',reason=a['error'])
            else:
                self.report.update(status='已生效',reason='')
                self.applied=t
                marks['effective']=t
                barriers=dict(barriers)
                if 'add' in self.spec:
                    barriers[self.target]=cmd
                    self.created[self.target]=t
                else:
                    del barriers[self.target]
                    del self.created[self.target]
        receipt=proof['decision']
        require(proof['started_ms']==self.started and
                (receipt is None if self.decided is None else receipt is not None and
                 receipt['ms']==self.decided and receipt['fire'] is bool(self.attempted)),
                '触发或未触发回执不一致')
        require(f['objects']==w['entities'] and
                {r['id']:r['created_ms'] for r in f['objects']}==self.created,'世界对象创建代次不符')
        return barriers

    def observation(self,f,ids,marks):
        if self.applied is None:
            return
        t=f['sim_ms']
        if (self.target in ids)==('add' in self.spec):
            marks.setdefault('event_capture',t)
        if f.get('plan_valid') and (f.get('plan_ms') or -1)>=self.applied:
            marks.setdefault('event_plan',t)
            if 'event_forwarded' in marks and f['plan_ms']>=marks['event_forwarded']:
                marks.setdefault('event_plan_after_input',t)
                if (f.get('target_speed') or 0)>.05:
                    marks.setdefault('event_forward_plan',t)
                    control=f.get('control',{})
                    outputs=f.get('outputs',{})
                    tracker=outputs.get('tracker') or {}
                    at=control.get('source_ms')
                    if (control.get('accepted') and at is not None and f['plan_ms']<=at<=t
                            and control.get('sequence') is not None
                            and tracker.get('sequence')==control['sequence']
                            and tracker.get('scene_epoch')==self.epoch
                            and tracker.get('task_id')==outputs.get('applied_task')==f['world']['token']+'/1'
                            and control.get('throttle',0)>0 and not control.get('brake')):
                        marks.setdefault('event_forward_control',t)
        if t>self.applied:
            if f['acceleration']<-.05:
                marks.setdefault('event_braking',t)
            if f['speed']>.05:
                marks.setdefault('event_motion',t)
                if t>marks.get('event_forward_control',math.inf) and f.get('control',{}).get('accepted'):
                    marks.setdefault('event_recovery_motion',t)
        if self.case=='S02-07':
            points=ego_box(SimpleNamespace(x=f['x'],y=f['y'],yaw=f['yaw']),self.shape)
            if min(x for x,y in points)>self.spec['origin'][0]+41:
                marks.setdefault('rear_clear_a',t)
            elif max(y for x,y in points)<=self.spec['origin'][1]+1.5:
                marks.setdefault('early_return_a',t)

    def forwarded(self,t,at,ids,marks):
        if self.applied is not None and at>=self.applied and ((str(self.target) in ids)==('add' in self.spec)):
            marks.setdefault('event_forwarded',t)

    def finish(self,marks):
        require(self.events==self.actual,'正式动作事件索引与逐帧记录不符')
        if self.applied is not None:
            self.report['sensor_confirmed']='event_capture' in marks
            self.report['planning_input_confirmed']='event_forwarded' in marks
        return self.report
