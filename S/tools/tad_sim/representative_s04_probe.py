"""以可复算的量测轨迹激发冻结脚本。禁止被 SDK、调度或审核路径当作车辆轨迹使用。"""
import hashlib
import math
from types import SimpleNamespace

from adapter import editable_world as world
from adapter.observation import Sensor
from business_map import canonical
from first_cases import observation
from formal import require
from formal_curve_follow import Route
from formal_native_inputs import frozen_car
from probes.formal_follow_check import profile,speed
from probes.formal_overtake_check import sample
from probes.formal_visibility_wait_check import contrast
import representative_s04 as s04
from representative_s04_world import Owner, Receiver, Runtime, program


def _loop(x):
    """环路标尺按路段和相切的四个四分之一圆推进。起终点位于第一段。"""
    if x<=50:
        return x,0.,0.
    x -= 50
    if x<=6*math.pi:
        a = x/6
        return 50+6*math.sin(a),6*math.cos(a)-6,-a
    x -= 6*math.pi
    if x<=24:
        return 50-x,-12.,math.pi
    x -= 24
    if x<=6*math.pi:
        a = x/6
        return 26-6*math.sin(a),-6-6*math.cos(a),math.pi-a
    return 26+x-6*math.pi,0.,0.


class Reference:
    """仅核对几何、距离和计时。各标尺从静止首帧开始，不代表可执行的运动学控制。"""
    def __init__(self,row):
        self.row = row
        self.p = row['params']
        self.axis = s04.roads.axis(row)
        self.front = frozen_car()['envelope_m']['front']
        self.course = s04.roads.variant(row)
        self.merge_ms = None

    def _warehouse(self,ms,runtime):
        a,p = self.axis,self.p
        start = a.span[0]
        target = a.crossing-self.front-7.99
        at = math.ceil((target-start)*20)*50
        if ms<at:
            return start+ms*.001,0.,0.,1.
        if 'visibility' in p:
            return target,0.,0.,0.
        # 最后十步制动也计入实驶，模拟剩余 0.045 米、不能再安全起停的量测。
        steps = (ms-at)//50
        cruising = 50 if p['has_forklift'] else round((p['comparison']['max_m']-.1)*100)
        settled = steps>cruising+10
        distance = min(steps,cruising)*.01
        v = .2
        if p['has_forklift']:
            v = .2 if steps<cruising else 0.
        elif steps>cruising:
            count = min(steps-cruising,10)
            distance += .001*sum(range(11-count,11))
            v = .02*(10-count)
        x = target+distance
        gx,gy = a.xy(x,0.)
        # 同一事件重入不恢复额度，显式注入参考证据，避免把普通行驶算作探行。
        pose = a.local(SimpleNamespace(x=gx,y=gy,yaw=a.heading,speed=v))
        runtime.restricted.probe(ms,pose,event='s04_reference',stopped=settled,blocked=True,
                                 insufficient=not p['has_forklift'] and steps>cruising)
        return x,0.,0.,v

    def _position(self,ms,runtime):
        a,p = self.axis,self.p
        start = a.span[0]
        t = ms/1000
        if self.course=='curve':
            pose = Route(15,-1).pose(start+t)
            return pose.x,pose.y,pose.yaw,1.
        if self.course=='cross':
            end = a.crossing-self.front-p['trigger_gap_m']+.01
            return min(start+t,end),0.,0.,1. if start+t<end else 0.
        if self.course=='warehouse':
            return self._warehouse(ms,runtime)
        if self.course in ('junction','loop'):
            stop = a.stop_line-self.front-.4
            loop = 48+12*math.pi
            x = start+t
            for i in range(len(p.get('holds_s',[0]))):
                target = stop+i*loop
                if x<=target:
                    break
                if x-target<9:
                    return stop,0.,0.,0.
                x -= 9
            end = a.span[1]+(loop if self.course=='loop' else 0.)
            point = _loop(min(x,end)) if self.course=='loop' else (min(x,end),0.,0.)
            return (*point,1. if x<end else 0.)
        if self.row['clause']=='Q22.22':
            high = p['speed_mps'] if 'at_m' in p else 1.5
            before = t if self.merge_ms is None else self.merge_ms/1000
            return start+high*before+(t-before)*p['speed_mps'],0.,0.,high if t==before else p['speed_mps']
        if self.row['clause']=='Q22.12':
            return min(start+t,30.),0.,0.,1. if t<20 else 0.
        if runtime and runtime.trial:
            pose = sample(start,ms,bool(runtime.trial.phase))
            return pose.x,pose.y,pose.yaw,pose.speed
        return start,0.,0.,0.

    def pose(self,ms,runtime):
        x,y,yaw,v = self._position(ms,runtime)
        a = self.axis
        gx,gy = a.xy(x,y)
        return SimpleNamespace(x=gx,y=gy,yaw=a.heading+yaw,speed=v if ms else 0.)


def _mark(o,ms):
    return dict(ms=ms,x=o['x'],y=o['y'],speed=o['speed'],yaw=o['yaw'])


class Audit:
    def __init__(self,row):
        self.row = row
        self.p = row['params']
        self.axis = s04.roads.axis(row)
        self.course = s04.roads.variant(row)
        self.car = frozen_car()
        self.shape = self.car['envelope_m']
        self.data = dict(marks={},visits={},sensor=[],contacts=[],sends=[],stops=[],resumes=[],missed_ms=[])
        self.last = {}
        self.spans = []
        self.paths = hashlib.sha256()
        self.fault_ms = self.trigger = self.origin = None
        self.sensor = Sensor(observation())

    def _script(self,ms,actors,packet):
        p,d = self.p,self.data
        first = actors[0]
        if not ms:
            self.origin = first['x']
        distance = first['x']-self.origin
        prev = self.last.get(first['id'])
        if prev:
            require(abs(first['x']-prev['x']-.05*prev['speed'])<1e-8,'脚本车里程与实速不一致')
            if not first['speed'] and prev['speed']:
                d['stops'].append(ms)
            if first['speed'] and not prev['speed']:
                d['resumes'].append(ms)
        at = p.get('at_m',20 if self.row['clause'] in ('Q22.12','Q22.14') else None)
        if at and distance>=at and self.trigger is None:
            require(prev and prev['x']-self.origin<at,'未捕获首次里程越界')
            self.trigger = ms
            d['trigger_distance_m'] = distance
            if first['script_id']==22 and self.row['clause'] not in ('Q22.12','Q22.13','Q22.14'):
                self.spans = profile(self.row,ms)
        if self.row['clause'] in ('Q22.12','Q22.13','Q22.14'):
            expected = 1.
            if self.trigger is not None:
                expected = max(0.,1.-(ms-self.trigger)/2000)
                if 'hold_s' in p and ms-self.trigger>=2000+p['hold_s']*1000:
                    expected = 1.
            if len(actors)>1:
                side = actors[1]
                require(side['script_id']==24 and side['speed']==float(
                    p.get('adjacent')=='占用后恢复空闲' and d['stops'] and ms>=d['stops'][0]+5000 or False),
                    '相邻车辆释放时刻')
        else:
            expected = speed(self.spans,ms,p['front_mps'])
        require(abs(first['speed']-expected)<1e-8 and all(
            a['dispatch_ms']==a['effective_ms']==ms and not a['error'] for a in packet['results']),
            '脚本车实际速度或事件回执')
        for send in packet['permits']['sends']:
            require(send['visit']['visit']==1 and send['visit']['inside'] and send['visit']['stop']=='stop'
                    and send['target']=='A' and send['metadata']['request']==self.row['id'],'参考到区与许可不符')
            d['sends'].append(send['sent_ms'])
        if self.spans and any(ms==s['end_ms'] for s in self.spans):
            d['marks'][str(ms)] = _mark(first,ms)

    def _geometry(self,ms,actors,proof,pose):
        d,p = self.data,self.p
        marks = d['marks']
        self.trigger = proof.get('trigger_ms')
        if self.course=='curve':
            if not ms:
                require(abs(proof['longitudinal_m']-5)<1e-6,'直道入弯初始间距')
            for key,bound in [('entry',0),('exit',15*math.pi/2)]:
                if proof['station_m']>=bound:
                    marks.setdefault(key,dict(ms=ms,**proof))
        elif self.row['clause']=='Q22.22':
            actor = actors[0]
            require(abs(actor['speed']*math.cos(actor['yaw'])-p['speed_mps'])<1e-8,'切入纵向速度')
            ys = [y-self.axis.origin[1] for x,y in world.box(actor)]
            require(min(ys)>-1.5 and max(ys)<4.5,'切入对象越界')
            for key,now in [('moving',actor['yaw']!=0),('line',min(ys)<=1.5<=max(ys)),
                            ('left',min(ys)>1.5),('right',max(ys)<1.5)]:
                if now:
                    marks.setdefault(key,dict(ms=ms,gap_m=proof['gap_m']))
        elif self.course=='cross':
            a = self.axis.local(SimpleNamespace(**actors[0]))
            elapsed = ms-self.trigger if self.trigger is not None else 0
            if 'center_hold_s' in p:
                elapsed -= min(5000,max(0,elapsed-3000))
            require(abs(a.y-(-4.5+min(9.,elapsed*p['speed_mps']/1000)))<1e-8,
                    '横穿真值或停留时长变化')
            for key in ('stopped_ms','resume_ms','finished_ms'):
                if ms==proof[key]:
                    marks[key] = ms
        elif self.course=='warehouse':
            d['probe'] = proof['probe']
            d['requested'] = proof['reference_request']
        elif self.course in ('junction','loop'):
            visit = d['visits'].setdefault(str(proof['visit']),{})
            for k in ('low_ms','confirmed_ms','release_request_ms','cleared_ms','crossed_ms'):
                if proof[k]==ms:
                    visit[k] = ms
            visit['pending'] = proof['pending']
            visit['early_crossing'] = proof['early_crossing']
        else:
            if self.trigger==ms:
                marks['trigger'] = dict(ms=ms,projected=proof['projected'],objects=[o['script_id'] for o in actors])
            if 'low_mps' in p and actors[0]['speed']==p['low_mps']:
                marks.setdefault('low_first_ms',ms)
                marks['low_last_ms'] = ms
            if 'behind_lead_gap_m' in p and self.trigger==ms:
                require(actors[-1]['created_ms']==actors[-2]['created_ms']==ms and
                        [o['script_id'] for o in actors]==[1,3,4],'对向车和回归车没有同帧投放')
            if 'oncoming_mps' in p and (not ms or self.trigger==ms):
                opposite = [o for o in actors if o['script_id']==3]
                require(bool(opposite)==(not p.get('phase') and 'behind_lead_gap_m' not in p or self.trigger==ms),
                        '开局已有与新增对向车混淆')
                if opposite:
                    gap = min(x for x,y in world.box(opposite[0]))-max(x for x,y in world.ego_box(pose,self.shape))
                    require(abs(gap-p['head_gap_m'])<1e-7,'新增对向车头距')
                    d['opposite_gap_m'] = gap

    def observe(self,ms,pose,packet,limit):
        actors,proof = packet['entities'],packet.get('s04')
        d,p = self.data,self.p
        require(all(a['source']=='S' and a['source_ms']==ms and 'route' not in a and
                    a['created_ms']==self.last.get(a['id'],dict(created_ms=ms))['created_ms']
                    for a in actors),'S04 对象代次、时钟或脚本泄漏')
        if actors and not ms and self.course in ('follow','borrow','opposite','double'):
            ego = world.ego_box(pose,self.shape)
            front = max(x for x,y in ego)
            gap = min(x for x,y in world.box(actors[0]))-front
            require(abs(gap-p.get('gap_m',5))<1e-6,'前车初始净间距')
            d['gap_m'] = gap
            if 'rear_gap_m' in p:
                require(abs(min(x for x,y in ego)-max(x for x,y in world.box(actors[1]))-p['rear_gap_m'])<1e-6,
                        '左后车初距')
            if 'ahead_gap_m' in p:
                require(abs(min(x for x,y in world.box(actors[1]))-max(x for x,y in world.box(actors[0]))
                            -p['ahead_gap_m'])<1e-6,'前方回归空间初距')
        if proof is None:
            self._script(ms,actors,packet)
        else:
            self._geometry(ms,actors,proof,pose)
        if packet['ego_contacts'] or packet['script_contacts']:
            d['contacts'].append(ms)
        if 'results' in packet:
            for action in packet['results']:
                if action['command']['op']=='perception':
                    require(self.fault_ms is None and not action['error'],'S04 干预重复或失败')
                    self.fault_ms = ms
        if ms in (0,self.trigger,limit) or self.fault_ms is not None and ms<=self.fault_ms+550:
            visible,log = self.sensor.step(ms,pose,actors)
            require(visible is not None and visible.ms==ms and log['capture']['ms']==ms,'S04 观测缺失')
            missed = log['capture']['missed']
            if missed:
                require(missed==[actors[0]['id']] and not visible.objects and not visible.cloud
                        and not visible.grid.count(100),'漏检仍有感知残留')
                d['missed_ms'].append(ms)
            d['sensor'].append(dict(ms=ms,ids=log['capture']['ids'],points=len(visible.cloud),
                                    occupied=visible.grid.count(100)))
        self.paths.update(canonical([ms,vars(pose),actors,proof,packet.get('results',[])]))
        self.last = {o['id']:o for o in actors}

    def finish(self,limit):
        d,p = self.data,self.p
        marks = d['marks']
        if self.row['clause']=='Q22.12':
            require(d['sends']==[42000] and d['stops']==[22000] and d['resumes']==[37000],
                    '队列等待、前车放行或主车许可时序')
        elif self.row['clause']=='Q22.14':
            require(len(d['stops'])==1 and not d['resumes'],'故障车未持续占道')
        elif self.course=='cross':
            require(self.trigger is not None and marks['finished_ms']==self.trigger+
                    round(9000/p['speed_mps'])+1000*p.get('center_hold_s',0),'未完成横穿')
            if 'drop_s' in p:
                require(marks['resume_ms']-marks['stopped_ms']==5000 and self.fault_ms==marks['stopped_ms']+1000
                        and d['missed_ms']==list(range(self.fault_ms,self.fault_ms+500,50))
                        and any(r['ms']==self.fault_ms+500 and r['ids'] and r['points'] and r['occupied']
                                for r in d['sensor']),'目标漏检未保持十帧或未恢复')
        elif self.row['clause']=='Q22.22':
            require(self.trigger is not None and self.trigger<marks['moving']['ms'],'横移未触发')
            if p['shift_m']==3:
                require(marks['moving']['ms']<=marks['line']['ms']<marks['left' if 'at_m' in p else 'right']['ms'],
                        '切入切出压线顺序')
            else:
                require('line' not in marks and 'right' not in marks,'靠近对照发生越线')
        elif self.course=='warehouse':
            if 'visibility' in p:
                d['screen_check'] = contrast(p,self.car)
                require(self.trigger is not None,'仓库冲突线触发遗漏')
            else:
                meter = d['probe']
                if 'probe_m' in p:
                    require(self.trigger is not None,'探行 0.5 米未激发参考事件')
                if not p['has_forklift']:
                    require(abs(meter['remaining_m']-.045)<1e-8 and
                            meter['timeout_ms']==meter['stopped_ms']+5000,'制动位移、额度或到限等待')
        elif self.course in ('junction','loop'):
            holds = p['holds_s'] if 'holds_s' in p else [p['forced_stop_s']]
            require(len(holds)==len(d['visits']),'路口访问次数')
            for i,h in enumerate(holds,1):
                v = d['visits'][str(i)]
                require(v['low_ms']+1000==v['confirmed_ms'] and
                        v['release_request_ms']==v['confirmed_ms']+1000*(h+p.get('release_delay_s',0)),
                        '路口确认、强停或延迟')
                if p.get('restriction') in ('叉车占用','红转绿'):
                    require('cleared_ms' not in v and v['early_crossing'],'缺输入仍认定路口清空')
                elif p.get('restriction'):
                    require(v['cleared_ms']>v['release_request_ms'] and not v['early_crossing'],'计时当作清空')
                else:
                    require(not v['early_crossing'] and v['crossed_ms']>v['release_request_ms'],'沿用前次计时')
        elif 'low_mps' in p:
            require(marks['low_last_ms']-marks['low_first_ms']==1000*p['hold_s'],'实测低速保持')
        elif 'phase' in p or 'behind_lead_gap_m' in p:
            require(self.trigger is not None,'超车几何事件未触发')
        require(not d['sends'] or self.row['clause']=='Q22.12','非许可场景出现许可')
        return dict(d,trigger_ms=self.trigger,frames=limit//50+1,last_ms=limit,trace_sha256=self.paths.hexdigest())


def inspect_scripts(row):
    ref = Reference(row)
    audit = Audit(row)
    limit = s04.definition(row)['observation_ms']
    blocked = bool(s04.blockers(row))
    if blocked:
        reference = Runtime(row)
    else:
        config = program(row)
        owner = Owner('s04-offline',1,audit.shape,[],[],program=config)
        receiver = Receiver('s04-offline',1,config,audit.shape)
        reference = None
    for ms in range(0,limit+1,50):
        pose = ref.pose(ms,reference)
        if reference:
            packet = reference.step(ms,pose)
        else:
            packet = owner.step(ms,pose,[],[],publish=lambda raw: None,channels={'perception':audit.sensor.apply})
            receiver.accept(ms,packet,[],[],pose)
        audit.observe(ms,pose,packet,limit)
        if ref.merge_ms is None:
            ref.merge_ms = audit.trigger
    return dict(audit.finish(limit),readback='离线参考' if blocked else '独立世界回读')
