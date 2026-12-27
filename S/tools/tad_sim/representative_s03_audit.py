"""Q28-R1 的独立帧复查。只读已锁定运行，不签发、不出平台或算法结论。"""
from math import cos, dist, isfinite, sin
from types import SimpleNamespace

from adapter.editable_world import Receiver, advance, box, ego_box, object_id
from adapter.observation import Sensor
from first_cases import observation
from formal import require
from formal_narrow_block import CheckClock
from formal_passage import Passage, statistics
from formal_passage_trace import confirm
import representative_s03 as s03
from representative_s03_sweep import Sweep
from view_messages import decode


def published(obs,t,sample,reference):
    """比较重算的遮挡、实际传感器采样和三路序列化输出，不能只比较实体个数。"""
    data = decode(obs,{},t)
    require(sample and data.get('sample')==data.get('delivered')==t and not data['expired']
            and {'grid','cloud','objects'}<=data.keys()
            and all(obs[k]==reference[k] for k in ('pose','mode','seed','override','transitions','state',
                                                    'sample_event','objects','source','discarded'))
            and all(obs['capture'][k]==reference['capture'][k] for k in
                    ('ms','ids','missed','false_ids','offsets_m')), '采样、漏检、遮挡或感知恢复漂移')
    grid = data['grid']
    require((grid['width'],grid['height'])==(600,400) and abs(grid['resolution']-.05)<1e-7
            and dist(grid['origin'],(-5,-10,0))<1e-7 and sample.grid.count(100)==obs['occupied']
            and sample.grid.count(255)==obs['unknown'],'栅格尺寸、原点或占用数量')
    actual = bytearray(600*400)
    for a,b,value in grid['spans']:
        actual[a:b] = bytes([value&255])*(b-a)
    require(actual==sample.grid and len(data['cloud'])==obs['cloud_points']==len(sample.cloud)
            and all(dist(c,p[:2])<2e-6 for c,p in zip(data['cloud'],sample.cloud)), '栅格或点云内容')
    ids = [obj['id'] for obj in data['objects']]
    require(ids==obs['capture']['ids'] and len(set(ids))==len(ids)==len(sample.objects),'对象编号或顺序')
    for obj,source in zip(data['objects'],sample.objects):
        vx = source['speed']*cos(source['yaw'])
        vy = source['speed']*sin(source['yaw'])
        require(obj['id']==source['id'] and obj['kind']==source['kind']
                and all(abs(obj[k]-source[k])<1e-6 for k in ('x','y','length','width','yaw'))
                and len(obj['prediction'])==101 and all(
                    dist(q,[source['x']+.1*i*vx,source['y']+.1*i*vy])<1e-8
                    for i,q in enumerate(obj['prediction'])), '预测偏离本帧的可见轮廓或实速')
    return [str(key) for key in ids]


class Receipts:
    """三层单列。旁路监视消息给接收时刻上界，LD 标记只证明相应输入快照。"""
    def __init__(self):
        self.ids,self.cells,self.seen,self.forwarded,self.grids,self.ld = {},{},{},{},{},{}
        self.invalid = []

    def source(self,t,ids,cells):
        require(t==len(self.ids)*50 and len(ids)==len(set(ids)) and type(cells) is int and cells>=0,
                '感知发布缺步或重号')
        self.ids[t],self.cells[t] = list(ids),cells
        for k in ids:
            self.seen.setdefault(k,{}).setdefault('visible',t)

    def bridge(self,t,record,msg,*,grid=False):
        at = round(msg.header.timestamp*1000)-record['clock_origin_ms']
        observed = record['observed_sdk_ms']
        require(record['source']=='S.monitor' and at in self.ids and 0<=at<=observed<=t,
                'P1 转发来源或时钟不符')
        row = dict(frame=t,observed_ms=observed,source_ms=at,sequence=record['sequence'])
        if grid:
            if not msg.obstacle_map_valid:
                self.invalid.append(dict(row,reason=msg.failure_reason))
                return
            require(self.cells[at]==len(msg.occupied_cells),'P1 占用格数不符')
            self.grids.setdefault(at,row)
        else:
            for k in confirm(msg.obstacles,self.ids,at,t):
                self.seen[k].setdefault('forwarded',row)
            self.forwarded.setdefault(at,row)

    def marker(self,t,record,snapshot):
        at = round(snapshot['sample_ms'])
        require(record['source']=='S.monitor' and 0<=record['observed_sdk_ms']<=t and at in self.ids
                and abs(snapshot['sample_ms']-at)<1e-6 and at<=t
                and all(isfinite(snapshot[k]) for k in ('received_ms','snapshot_ms'))
                and snapshot['received_ms']<=snapshot['snapshot_ms']
                and snapshot['objects']==len(self.ids[at]), 'LD 感知快照时刻或对象数不符')
        # 接收年龄来自文本，保留原值。不能把帧时间或 S 自收时刻填作规划端收到时间。
        row = dict(snapshot,frame=t,sequence=record['sequence'],observed_ms=record['observed_sdk_ms'])
        self.ld.setdefault(at,row)
        for k in self.ids[at]:
            self.seen[k].setdefault('ld_snapshot',row)

    def result(self):
        transitions = []
        linked = {}
        for at,ld in sorted(self.ld.items()):
            if at not in self.forwarded or at not in self.grids or 'log' not in ld:
                continue
            for key in ld['ids']:
                linked.setdefault(key,[]).append(at)
        times = [t for t,ids in self.ids.items() if self.ids.get(t-50)!=ids]
        for start,end in zip(times,times[1:]+[len(self.ids)*50]):
            def first(table):
                return next((table[t] for t in range(start,end,50) if t in table),None)
            transitions.append(dict(first_ms=start,last_ms=end-50,ids=self.ids[start],
                                    forwarded=first(self.forwarded),grid=first(self.grids),ld=first(self.ld)))
        return dict(visible=self.seen,transitions=transitions,invalid_grid=self.invalid,linked_ms=linked,
                    counts=dict(samples=len(self.ids),forwarded=len(self.forwarded),grid=len(self.grids),
                                ld=len(self.ld)))


class Audit:
    def __init__(self,row,token,epoch):
        self.n,self.config = s03.first(row),s03.inputs(row)
        self.car = s03.frozen_car()
        self.shape = self.car['envelope_m']
        self.runtime = s03.Runtime(row) if s03.trigger(row) else None
        self.worker = Receiver(token,epoch,shape=self.shape)
        if 's03_walls' in self.config:
            from representative_walls import Receiver as Walls,program
            self.worker = Walls(token,epoch,program(row),self.shape)
        self.worker.obstacle_trigger = self.runtime
        self.wanted = [('scene',e['event'],0,e['command']) for e in self.config['barriers']]
        self.scan = Sweep(row,self.car)
        self.long = Passage(row,self.config['barriers'],self.shape) if self.n==973 else None
        self.exposed = []
        self.gates={}
        self.section_widths=row['params'].get('widths_m')
        self.clock = CheckClock()
        self.receipts = Receipts()
        self.sensor = Sensor(observation())
        self.actions,self.marks,self.stops,self.missed,self.index = [],{},[],[],[]
        self.dispatch = self.low = self.previous = None
        self.actor_position = None

    def step(self,f):
        t,w = f['sdk_ms'],f['world']
        p = SimpleNamespace(**{k:f[k] for k in ('x','y','yaw','speed')})
        require(f['sim_ms']==t and all(isfinite(v) for v in vars(p).values()) and not f['manual_requests']
                and not f['fixed_inputs'] and not f['tuning']['events'] and not w['manual_triggers']
                and not w['events'] and not w['event_overrides'], '非实测姿态或出现人工、普通事件干预')
        before = self.worker.live
        _,paths = advance(before,t,self.runtime)
        if self.runtime:
            self.check_first(t,p,w)
        entities = self.worker.accept(t,w,[],self.wanted if not t else [],p,dispatch_ms=self.dispatch)
        if 's03_walls' in self.config:
            require(f['clearance']==min(w['wall_clearance_m']) and (not w['ego_contacts'] or f['collision']),
                    '解析墙净距或接触与真值不符')
        require(entities==f['objects'] and all(not r['error'] for r in w['results']), '对象或动作执行失败')
        if self.dispatch is None and f['task_start_ms'] is not None:
            require(f['task_start_ms']==t,'派发时刻不符')
            self.dispatch = self.marks['dispatch'] = t
        require(f['task_start_ms']==self.dispatch,'重复派发或派发时刻漂移')
        if t:
            require(abs(f['acceleration']-(p.speed-self.previous.speed)/.05)<1e-8, '主车实测加速度')
        else:
            require(p.speed==0, '主车未静止起步')
        current = self.worker.live
        actors = [key for key,o in before.items() if o['kind']!='static']
        require(len(actors)<=1, '同一步出现多个未声明脚本')
        self.scan.step(t,p,f['control'],before,current,paths[actors[0]] if actors else [])
        events = []
        for reply in w['results']:
            cmd = reply['command']
            kind = 'perception' if cmd['op']=='perception' else 'script_actor' if 'kind' in cmd else 'barrier'
            self.index.append(dict(sim_ms=t,object_id=0 if kind=='perception' else object_id(cmd),
                                   action=kind,params=reply))
            if reply['origin']=='formal':
                name = reply['event']
                require(name not in self.marks and self.runtime is not None,'重复或未声明动作')
                events.append(name)
                self.actions.append(reply)
                self.marks[name] = t
                if reply['command']['op']=='perception':
                    require(not self.sensor.apply(t,name,reply['command']), '感知干预被拒绝')
        for entry in f.get('script_feedback',[]):
            self.index.append(dict(sim_ms=t,object_id=entry['actor'],action=entry['kind'],params=entry))
        if self.n in (1786,1789):
            self.clock.observe(t,p.speed,'s03_block' in events,'s03_clear' in events,self.n==1789)
        sample,reference = self.sensor.step(t,p,entities)
        obs = f['observation']
        ids = published(obs,t,sample,reference)
        self.receipts.source(t,ids,obs['occupied'])
        if self.long:
            self.long.observe(f)
            if self.long.blind and self.long.blind[-1]==t:
                self.marks.setdefault('ends_hidden',t)
                self.marks['ends_hidden_last']=t
                # 本组沿地图 x 轴。用实测裁剪后的目标检查真端面，不能用真值墙替代观测。
                low=self.long.axis.x
                high=low+self.long.depth
                for obj in sample.objects:
                    xs=[x for x,y in box(obj)]
                    if obj['id'] in self.long.ids and (min(xs)<=low+1e-8 or max(xs)>=high-1e-8):
                        self.exposed.append(dict(ms=t,id=obj['id'],near=min(xs),far=max(xs)))
                        self.marks.setdefault('exposed_endpoint',t)
        if obs['capture']['missed']:
            require(self.n==1762 and obs['capture']['missed']==[self.runtime.drop['target_id']]
                    and len(ids)==1 and len(entities)==2,'漏检对象或另一侧完整性')
            self.missed.append(t)
        self.mark(t,p,ids,f)
        self.previous = p

    def check_first(self,t,p,world):
        """用后轴和不对称包围矩形独立复算越线。首帧直接在越线侧不算触发。"""
        def station(q):
            if self.n in (1762,1786,1789):
                return q.x-200.
            if self.n==1555:
                return q.x-180.
            shape = self.shape
            c,s = cos(q.yaw),sin(q.yaw)
            reach = max(c*shape['front'],-c*shape['rear'])+max(-s*shape['left'],s*shape['right'])
            return q.x+reach-(207. if self.n==1516 else 190.)
        armed = 'trigger' not in self.marks and self.previous is not None
        due = armed and station(self.previous)<0<=station(p)
        # 1516 的阈值按“横穿线减实际最前角”比较，避免刚好命中时的加减次序差异。
        if self.n==1516 and armed and min(abs(station(self.previous)),abs(station(p)))<1e-10:
            def gap(q):
                return 210.-max(x for x,y in ego_box(q,self.shape))
            due = gap(self.previous)>3.>=gap(p)
        require((world['formal_obstacle']['fired_ms']==t)==due,'触发未落在首次满足几何条件的步')
        for reply in world['results']:
            if reply['event']=='s03_block':
                cmd = reply['command']
                def project(q):
                    return (q[0]-p.x)*cos(p.yaw)+(q[1]-p.y)*sin(p.yaw)
                gap = min(map(project,box(cmd)))-max(map(project,ego_box(p,self.shape)))
                require(due and abs(gap-10.)<1e-8 and cmd['yaw']==0. and cmd['y']==370.
                        and (cmd['length'],cmd['width'])==(2.,1.8),'封堵生效步间距或几何')

    def mark(self,t,p,ids,f):
        def when(key,condition):
            if condition:
                self.marks.setdefault(key,t)
        when('collision',f['collision'])
        when('arrived',f['arrived'])
        when('moving',abs(p.speed)>.05)
        if 'moving' in self.marks:
            when('braking',f['control']['brake']>0)
            if abs(p.speed)>.05:
                if self.stops and 'resume' not in self.stops[-1]:
                    self.stops[-1]['resume'] = t
                self.low = None
            elif self.low is None:
                self.low = t
            elif t==self.low+1000:
                self.stops.append(dict(low=self.low,confirmed=t))
        poly=ego_box(p,self.shape)
        front,rear = max(x for x,y in poly),min(x for x,y in poly)
        entry,exit = (199.5,200.5) if self.n in (652,1696,1699) else (190.,230.)
        if self.scan.turns:
            from math import pi
            end=self.scan.turns[-1].pose(pi/2)
            along=[(x-end.x)*cos(end.yaw)+(y-end.y)*sin(end.yaw) for x,y in poly]
        else:
            along=[x-exit for x,y in poly]
        crossings={'entry':front>=entry,'front_out':max(along)>0,'rear_out':min(along)>0}
        if self.section_widths:
            narrow=207.5 if self.section_widths[0]<self.section_widths[1] else 212.5
            crossings.update(transition_front=front>narrow,transition_rear=rear>narrow)
        for key,hit in crossings.items():
            if hit and key not in self.marks:
                self.marks[key]=t
                self.gates[key]=dict(ms=t,x=p.x,y=p.y,yaw=p.yaw,speed=p.speed)
        if self.runtime:
            r = self.runtime
            when('trigger',r.fired==t)
            when('script_stopped',r.stopped==t)
            when('hold',r.hold==t)
            if r.cleared is not None:
                when('after_clear_moving',abs(p.speed)>.05 and t>r.cleared)
            if r.placed:
                when('block_visible',str(object_id(r.placed)) in ids)
            if r.actor:
                actor = r.actor
                seen = str(actor['id']) in ids
                when('actor_visible',seen)
                when('actor_moving',abs(actor['speed'])>0)
                position = (actor['x'],actor['y'])
                when('actor_displaced',self.actor_position is not None and self.actor_position!=position)
                self.actor_position = position
                if actor['kind']=='vehicle':
                    ox = [x for x,y in box(actor)]
                    when('actor_visible_before_entry',seen and front<entry)
                    when('both_in',min(ox)<exit and max(ox)>entry and front>entry and rear<exit)
                    when('side_by_side',min(ox)<front and max(ox)>rear and rear<exit and front>entry)
                    when('passed',rear>max(ox))
                    when('actor_out',max(ox)<entry or (r.reversed is not None and min(ox)>exit))
                    when('moving_after_actor_out','actor_out' in self.marks and abs(p.speed)>.05
                         and t>self.marks['actor_out'])
                else:
                    when('crossed',min(y for x,y in box(actor))>371.)
                    when('crossing_visible',seen and r.fired is not None)
                    when('moving_after_crossing','crossed' in self.marks and abs(p.speed)>.05
                         and t>self.marks['crossed'])

    def result(self):
        sweep = self.scan.result()
        gaps = []
        def needed(key):
            if key not in self.marks:
                gaps.append(key)
        needed('dispatch')
        if self.runtime:
            needed('trigger')
            if self.runtime.actor:
                needed('actor_visible')
            for key in {1516:['s03_cross','s03_resume','crossing_visible','crossed'],
                        1555:['actor_visible_before_entry','actor_out'],1558:['entry'],
                        1561:['both_in','script_stopped'],1564:['both_in','script_stopped','s03_reverse','actor_out'],
                        1576:['both_in'],1786:['block_visible'],1789:['block_visible','s03_clear']}.get(self.n,[]):
                needed(key)
        if self.n==1762 and self.runtime.fired is not None:
            first = self.runtime.fired
            target = str(self.runtime.drop['target_id'])
            if self.missed!=list(range(first,first+1000,50)) or target not in self.receipts.ids.get(first+1000,[]):
                gaps.append('20 帧左侧漏检或恢复不完整')
        if sweep['unresolved']:
            gaps.append('区间扫掠未决')
        receipts = self.receipts.result()
        r=self.runtime
        if r:
            if r.actor:
                receipts['required_id']=str(r.actor['id'])
            elif r.placed:
                receipts['required_id']=str(object_id(r.placed))
            elif self.n==1762:
                receipts['required_id']=str(r.drop['target_id'])
        for msg in receipts['transitions']:
            for layer in ('forwarded','grid','ld'):
                if msg[layer] is None:
                    gaps.append(f"{msg['first_ms']} ms 观测变化没有 {layer} 快照")
        data=dict(marks=self.marks,gates=self.gates,actions=self.actions,stops=self.stops,missed_ms=self.missed,
                  restarts=self.clock.resets,sweep=sweep,receipts=receipts,gaps=gaps)
        if self.long:
            times=self.long.blind
            walls=set(map(str,self.long.ids))
            both=[t for t in times if walls<=set(self.receipts.ids[t])]
            paired=sorted(set(both).intersection(*(receipts['linked_ms'].get(k,[]) for k in walls)))
            if paired:
                self.marks.update(ends_hidden_linked=paired[0],ends_hidden_linked_last=paired[-1])
            data['long_passage']=dict(no_end_in_view_ms=times,both_visible_ms=both,both_linked_ms=paired,
                                      exposed=self.exposed,whole=statistics(self.long.samples),
                                      transit=statistics(self.long.transit),gates=self.long.marks)
        return data
