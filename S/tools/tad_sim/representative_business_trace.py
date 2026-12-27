"""复核后段业务实录。逐帧重放 S 世界、传感器与专项输入，分离 S 发送与 P1 内部回读。"""
import hashlib
import math
from types import SimpleNamespace

from adapter import editable_world as world,weather
from adapter.adapter_core import convex_polygons_distance
from adapter.observation import Sensor
from business_map import canonical
from first_cases import observation
from formal import digest,require
from formal_dock import TOPIC
from formal_passage_trace import finish
from representative_business import inputs
from representative_business_runtime import LOCATION,Runtime
from representative_business_safety import Sweep
from representative_cases import world_program
from representative_permit_proof import Visits,take
from representative_s04_replay import Decisions,packet_before_receipt,publications
from start_area import verify_reset


def capture(runtime,obs,sensor,t,pose,entities,polygons):
    sample,log=sensor.step(t,pose,entities)
    if not sample:
        require(runtime.clause=='Q27.4' and obs['state']=='interrupted' and
                digest(log)==digest(obs) and not polygons,'未声明的感知缺帧或断流期仍发布')
        return None
    if runtime.clause=='Q25.7':
        sample=runtime.sample(t,sample)
        log.update(original_objects=log['objects'],objects=sample.objects)
    extra={'occupied','unknown','cloud_points','cdr_zlib'}
    require(sample.ms==t and obs.keys()==log.keys()|extra and
            digest(log)==digest({k:obs[k] for k in log}) and digest(sample.polygons)==digest(polygons),
            '天气、捕获、交付对象、换号、样本时刻或栅格轮廓错配')
    publications(obs,sample)
    return [str(v['id']) for v in sample.objects]


class Lease:
    """TaskContext 与 ControlLease 成对核对，不把 50 ms 运动步长当作授权的周期。"""
    def __init__(self):
        self.last=None
        self.sync=None
        self.sequence=0
        self.max_interval=0

    def step(self,f,same):
        t=f['sdk_ms']
        sync=f['lease_readback_step']
        due=self.last is None or t-self.last>=100
        require(type(sync) is bool,'参数同步读回标记')
        if sync:
            require(self.sync is None and f['task_start_ms'] is None,'重复同步读回或派发后跳过租约')
            self.sync=t
        context,lease=(list(take(f,topic)) for topic in ('/sim/task_context','/sim/control_lease'))
        require(len(context)==len(lease)==int(due and not sync),'租约和任务不成对或发出节奏错配')
        if not lease:
            return None
        (a,ctx),(b,grant)=context[0],lease[0]
        require(same(grant.header.stamp) and same(ctx.header.stamp) and same(ctx.goal.header.stamp)
                and grant.header.frame_id=='base_link' and ctx.header.frame_id=='map'
                and a['sequence']<b['sequence'] and a['monotonic_ns']<=b['monotonic_ns']
                and a['sdk_ms']==b['sdk_ms']==t
                and grant.scene_epoch==ctx.scene_epoch==f['world']['epoch']
                and grant.task_id==ctx.task_id==f['navigation']['task']
                and grant.enabled==ctx.control_allowed==f['navigation']['active']
                and grant.sequence==self.sequence+1,'任务身份、许可序号或控制使能错误')
        if self.last is not None:
            self.max_interval=max(self.max_interval,t-self.last)
        self.sequence,self.last=grant.sequence,t
        return dict(enabled=grant.enabled,sequence=grant.sequence,task=grant.task_id,ms=t)


def location_frame(f,record,leases):
    """定位断流不能中断时钟、底盘实速、同任务租约发布或真实运动回读。"""
    t=f['sdk_ms']
    require(record['input']==f.get('location_input'),'定位模式记录错配')
    def one(topic):
        rows=list(take(f,topic))
        expected=0 if topic in record['suppressed'] else 1
        require(len(rows)==expected,'业务定位信号缺失、重复或断流期间仍发布 '+topic)
        if expected:
            return rows[0][1]
    def same(stamp):
        return stamp.sec*10**9+stamp.nanosec==(t+1000)*10**6
    clock,chassis=map(one,('/clock','/chassis_info'))
    require(same(clock.clock) and same(chassis.header.stamp) and abs(chassis.real_speed-f['speed']*3.6)<1.e-5,
            '定位干预期间的时钟或底盘错配')
    lease=leases.step(f,same)
    pose,odom,code,tf=map(one,LOCATION)
    if record['suppressed']:
        require(not any((pose,odom,code,tf)) and record['input'] is None,'定位断流中夹带信号')
    else:
        tr,=tf.transforms
        require(code.data==(record['input']['code'] if record['input'] else 0) and
                ('x_dev' not in record or pose.x_dev==record['x_dev']) and
                same(pose.header.stamp) and same(odom.header.stamp) and same(tr.header.stamp) and
                pose.pose==odom.pose.pose and tr.transform.rotation==pose.pose.orientation and
                (tr.transform.translation.x,tr.transform.translation.y)==(pose.pose.position.x,pose.pose.position.y)
                ==(f['x'],f['y']) and odom.twist.twist.linear.x==f['speed'],'定位输入与原始姿态不符')
    return lease


def events(index,t,f):
    def add(code,name,item):
        index.append(dict(sim_ms=t,object_id=code,action=name,params=item))
    for item in f['navigation']['commands']:
        add(0,'navigation',item)
    for kind in ('sends','replies'):
        for item in f['world']['permits'][kind]:
            add(0,'traffic_'+kind,item)
    for result in f['world']['results']:
        cmd=result['command']
        if cmd['op'] in ('perception','weather'):
            add(0,cmd['op'],result)
        else:
            add(world.object_id(cmd),'script_actor' if 'kind' in cmd else 'barrier',result)
    for item in f.get('script_feedback',[]):
        add(item['actor'],item['kind'],item)


class Audit:
    def __init__(self,run,row,setup,ctrl):
        from representative_business_findings import Findings
        self.m=run.manifest
        self.ctrl=ctrl
        self.setup=setup
        self.row=row
        self.dispatch=None
        self.runtime=Runtime(row)
        self.leases=Lease()
        self.inputs=inputs(row)
        self.stream=hashlib.sha256()
        self.latest,self.observed={},{}
        self.sources,self.index={},[]
        self.gaps=[]
        self.sensor=Sensor(observation())
        self.weather=weather.Weather(self.m['binding']['weather'])
        self.ld=Decisions(run)
        self.visit=Visits(row,self.runtime.elements)
        self.scan=Sweep(row,self.runtime.elements)
        program=world_program(self.m['snapshot'],self.m['formal'],row)
        self.receiver=world.Receiver(run.run_id,setup['epoch'],program=program,shape=self.runtime.shape)
        self.issues=Findings(row,run)
        self.collision=False

    def channels(self):
        from first_wire import VIS,OBJECTS,LD
        topics=[VIS,OBJECTS,LD,*self.ctrl.topics,*self.visit.topics,TOPIC]
        if self.row['category']=='S08':
            from probes.formal_block_check import COUNT
            topics.append(COUNT)
        if self.row['category']=='S09':
            topics.extend((*LOCATION,'/clock','/chassis_info','/sim/task_context','/sim/control_lease'))
        if self.runtime.switch:
            topics.extend(('/change_locate','/locate_control'))
        if self.row['clause'] in ('Q27.6','Q27.8','Q27.10'):
            topics.append('/trajectory_infos')
        if self.row['clause'] in ('Q27.8','Q27.10'):
            topics.extend(('/trouble/diagnose','/ui/continue','/ui/pause'))
        if self.row['clause'] in ('Q27.4','Q27.5','Q27.9'):
            from representative_old_plan import STATUS
            topics.append(STATUS)
        if self.row['clause']=='Q27.9':
            topics.extend(('/trajectory_infos','/ui/continue','/ui/pause'))
        return {'motion','world','observation','control','weather','navigation','decision','native','plan',
                *('wire:'+topic for topic in topics)}

    def step(self,f):
        t=f['sim_ms']
        pose=SimpleNamespace(**{k:f[k] for k in ('x','y','yaw','speed')})
        require(t==50*self.scan.frames and all(math.isfinite(x) for x in vars(pose).values()),
                '实测姿态或时钟不连续')
        if not t:
            snap=self.m['snapshot']
            verify_reset([f['x'],f['y'],f['yaw']],snap['goal_pose'],snap)
            require(pose.speed==0.,'主车起步非静止')
        self.ctrl.step(f)
        packet=packet_before_receipt(f,t,self.latest,self.observed)
        initial=[('scene',e['event'],t,e['command']) for e in self.inputs['barriers'] if e['at_ms']==t]
        prior=self.receiver.live
        _,legs=world.advance(prior,t)
        entities=self.receiver.accept(t,packet,[],initial,pose,dispatch_ms=self.dispatch)
        require(digest(entities)==digest(f['objects']),'实录真值与场景回读不同')
        if self.dispatch is None and f['task_start_ms'] is not None:
            require(self.setup['dispatch_ms']==t,'业务场景任务时刻与执行回读不符')
            self.dispatch=t
        require(f['task_start_ms']==self.dispatch,'任务时钟漂移')
        events(self.index,t,f)
        if self.runtime.switch:
            from representative_localization import replay
            replay(self.runtime,self.issues.switch,f)
        extra=self.runtime.step(t,pose,world=packet)
        require(digest(f['representative_business'])==digest(extra),'业务脚本与测量回读漂移')
        lease=location_frame(f,extra['location'],self.leases) if 'location' in extra else None
        self.visit.step(f,extra.get('global_permit'))
        dock=extra.get('dock')
        expected=dock['input_m'] if dock else None
        sent=list(take(f,TOPIC))
        require(len(sent)==int(expected is not None) and
                all(r['type']=='std_msgs/msg/Float64' and m.data==expected for r,m in sent),
                '月台距离实发值、数据类型或断流时刻不符')
        self.scan.step(t,pose,f['control'],prior,self.receiver.live,legs,packet)
        ego=world.ego_box(pose,self.runtime.shape)
        distance=min((convex_polygons_distance(ego,world.box(obj)) for obj in entities),default=None)
        if packet['ego_contacts']:
            distance=0.
        self.collision |= distance==0.
        require(f['clearance']==distance and f['collision']==self.collision,'SDK 真值接触、净距或锁存错配')
        for r in packet['results']:
            if r['command']['op']=='perception':
                require(not self.sensor.apply(t,r['event'],r['command']),'感知事件未生效')
        native=f['weather']['native']
        weather.verify_step(self.weather,t,native,packet['results'],f['weather'])
        require((native['quality']=='valid' and native['values']==self.weather.cfg['initial'])
                or (not t and native['quality']=='missing'),'天气来源或原始设定')
        self.sensor.weather=self.weather.sensor
        obs=f['observation']
        delivered=capture(self.runtime,obs,self.sensor,t,pose,entities,f['grid_polygons'])
        if delivered is not None:
            self.sources[t]=delivered
        else:
            self.gaps.append(t)
        self.ld.step(f,self.sources)
        self.issues.step(f,extra,lease,delivered)
        self.stream.update(canonical([t,vars(pose),entities,extra,obs.get('cdr_zlib'),packet['results'],
                                      packet['permits']['sends'],packet['permits']['replies']]))
        self.last=f

    def result(self,run):
        marks=dict(self.ctrl.marks,dispatch=self.dispatch)
        require(self.dispatch is not None and self.dispatch==self.setup['dispatch_ms'] and
                self.index==run.events and self.scan.frames==sum(self.ctrl.counts['gate'].values())
                ==len(self.sources)+len(self.gaps)==self.m['frame_count'],'业务事件清单、控制或感知帧数')
        finish(run.outcome,self.last,marks,self.m['formal']['observation_ms'])
        trace=self.issues.finish(marks,self.visit,self.ld.summary(),self.gaps)
        if self.row['category']=='S09':
            require(self.leases.sync is not None and self.leases.sync<self.dispatch and self.leases.sequence,
                    'S09 缺少同步读回或控制租约')
            trace['details']['leases']=vars(self.leases)
            trace['frames']['lease_readback_step']=self.leases.sync
        trace.update(control_gate=self.ctrl.counts['gate'],sweep=self.scan.result(),
                     drift='actor_contact' in self.scan.contacts)
        trace['details'].update(stream_sha256=self.stream.hexdigest(),events=len(self.index),
                                delivered=len(self.sources),interrupted_ms=self.gaps)
        return trace


def trace(run,row,setup,ctrl):
    check=Audit(run,row,setup,ctrl)
    for f in run.frames(check.channels()):
        check.step(f)
    return check.result(run)
