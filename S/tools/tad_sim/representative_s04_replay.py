"""只读核验已锁定 S04 原件。逐帧回放世界和感知，分列 S 发布、转发与 LD 接收。"""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import struct
from types import SimpleNamespace

from adapter import editable_world as world, weather
from adapter.adapter_core import convex_polygons_distance
from adapter.observation import Sensor
from business_map import canonical
from first_cases import observation
from first_trace import sweep
from formal import APPROVAL,BATCH,INITIAL,digest,require
from formal_native_inputs import frozen_car,verify
from release_store import digest_file
import representative_s04 as s04
from representative_s04_world import Receiver,program

OBJECTS_TOPIC = '/perception/prediction/objects'
GRID = '/occupancy_grid'
CLOUD = '/segmented_cloud_pure'


def _ros(payload,kind):
    from pilot_readback import decode
    return decode(dict(cdr_zlib=payload,type=kind))


def _header(header,ms,name):
    t = header.stamp
    require(t.sec*10**9+t.nanosec==(ms+1000)*10**6 and header.frame_id==name,
            'S04 发布时戳或坐标系')


def _point(point,x,y,z):
    require((point.x,point.y,point.z)==(x,y,z),'S04 位置、速度、尺寸或预测内容')


def publications(obs,sample):
    """反序列化实际三条输出。对象和 101 点只允许由该帧的可见部分生成。"""
    ms = sample.ms
    raw = obs['cdr_zlib']
    require(set(raw)=={OBJECTS_TOPIC,GRID,CLOUD},'S04 缺少或多出感知通道')
    objects = _ros(raw[OBJECTS_TOPIC],'perception_fuse_msgs/msg/DetectedObjectArray')
    grid = _ros(raw[GRID],'nav_msgs/msg/OccupancyGrid')
    cloud = _ros(raw[CLOUD],'sensor_msgs/msg/PointCloud2')
    for msg,axis in ((objects,'map'),(grid,'base_link'),(cloud,'base_link')):
        _header(msg.header,ms,axis)
    require(len(objects.objects)==len(sample.objects),'S04 对象数量与可见部分不符')
    for obj,src in zip(objects.objects,sample.objects):
        _header(obj.header,ms,'map')
        x,y,z = src['x'],src['y'],src['height']/2
        yaw = src['yaw']
        vx,vy = src['speed']*math.cos(yaw),src['speed']*math.sin(yaw)
        require(obj.id==src['id'] and obj.label==src['kind'] and obj.valid and obj.pose_reliable and
                obj.velocity_reliable and obj.space_frame=='map' and abs(obj.heading-yaw)<1.e-6 and
                len(obj.predicted_trajectory)==101,'S04 实际对象身份、状态或预测点数')
        _point(obj.pose.position,x,y,z)
        q = obj.pose.orientation
        require((q.x,q.y,q.z,q.w)==(0.,0.,math.sin(yaw/2),math.cos(yaw/2)),'S04 姿态四元数')
        _point(obj.dimensions,src['length'],src['width'],src['height'])
        _point(obj.velocity.linear,vx,vy,0.)
        for i,p in enumerate(obj.predicted_trajectory):
            _header(p.header,ms+100*i,'map')
            _point(p.point,x+vx*(i*.1),y+vy*(i*.1),z)
    info = grid.info
    _point(info.origin.position,-5.,-10.,0.)
    q = info.origin.orientation
    require((q.x,q.y,q.z,q.w)==(0.,0.,0.,1.) and (info.width,info.height)==(600,400)
            and abs(info.resolution-.05)<1.e-7 and bytes(grid.data)==sample.grid and
            obs['occupied']==sample.grid.count(100) and obs['unknown']==sample.grid.count(255),
            'S04 整张栅格或统计有偏差')
    require(cloud.width==obs['cloud_points']==len(sample.cloud) and cloud.height==1 and
            cloud.point_step==12 and cloud.row_step==12*cloud.width and cloud.is_dense and
            not cloud.is_bigendian and [(p.name,p.offset,p.datatype,p.count) for p in cloud.fields]
            ==[(axis,4*i,7,1) for i,axis in enumerate('xyz')] and
            bytes(cloud.data)==b''.join(struct.pack('<fff',*pt) for pt in sample.cloud),'S04 点云有偏差')


def packet_before_receipt(frame,ms,latest,observed):
    """从 SDK 记录还原接收前的包，每次事件的回读来源和首次时刻须能对上。"""
    packet = deepcopy(frame['world'])
    received,timestamp = packet.pop('traffic_received'),packet.pop('traffic_time')
    require(packet.pop('observed_ms')==ms and received is bool(frame['native_messages']['TRAFFIC']) and
            (timestamp is not None)==received,'世界回读时刻或原生来源')
    for record in packet['events']:
        event = record['event']
        if record['occurrence']>=latest.get(event,{}).get('occurrence',0):
            latest[event] = deepcopy(record)
        for k,action in record['actions'].items():
            if action['effective_ms'] is not None:
                key = event,record['occurrence'],k
                seen = observed.setdefault(key,ms)
                source={'perception':'S_sensor_config','weather':'S_weather_config'}.get(
                    action['command']['op'],'sdk_world')
                require(action['observed_ms']==seen==action['effective_ms'] and
                        action.pop('observation_source')==source,'事件生效与回读不一致')
                action['observed_ms'] = None  # SDK 写回前，原事件保留该字段。
    require(packet.pop('latest_events',{})==latest,'最新事件与实际发生记录不符')
    return packet


class Frames:
    """可逐帧调用。任何实录通道缺失或错代均中断核验，不补点。"""
    def __init__(self,row,token,epoch):
        self.row = row
        self.token = token
        self.vehicle = frozen_car()
        self.shape = self.vehicle['envelope_m']
        self.radius = math.hypot(max(self.shape['front'],self.shape['rear']),max(self.shape['left'],self.shape['right']))
        self.receiver = Receiver(token,epoch,program(row),self.shape)
        self.sensor = Sensor(observation())
        self.weather = weather.Weather(dict(weather.factory(),override_file=True))
        self.latest,self.observed = {},{}
        self.state = self.dispatch = self.still = None
        self.clock = -50
        self.collided = False
        self.source = {}
        self.last = {}
        self.stream = hashlib.sha256()
        self.result = dict(truth={},first_visible_ms={},contacts_ms=[],uncertain_ms=[],stops=[],missed_ms=[],
                           trigger_ms=None,permit_sends=[],permit_echoes=[],target_minimum={},observed_frames=0,
                           milestones=[],missing_plan=0,waiting_first_plan=0,post_plan_gap=0,
                           script_contacts_ms=[])
        self.axis = s04.roads.axis(row)
        self.origin = self.slope = None

    def _packet(self,ms,frame):
        return packet_before_receipt(frame,ms,self.latest,self.observed)

    def _motions(self,ms,pose,actors,packet):
        shape = self.shape
        ego = world.ego_box(pose,shape)
        result = self.result
        if self.state:
            travel,_ = sweep(self.state,pose,self.radius)
            bound = travel+self.radius*abs(math.remainder(pose.yaw-self.state.yaw,math.tau))
        minimum = None
        for actor in actors:
            key = actor['id']
            near = convex_polygons_distance(ego,world.box(actor))
            minimum = near if minimum is None else min(minimum,near)
            prior = self.last.get(key)
            if not prior:
                result['truth'][key] = [dict(ms=ms,speed=actor['speed'])]
            elif (prior['speed']==0)!=(actor['speed']==0):
                result['truth'][key].append(dict(ms=ms,speed=actor['speed']))
            if near<result['target_minimum'].get(key,{}).get('clearance_m',math.inf):
                result['target_minimum'][key] = dict(ms=ms,clearance_m=near,ego_speed=pose.speed,
                                                      target_speed=actor['speed'])
            if prior and (pose.yaw!=self.state.yaw or actor['yaw']!=prior['yaw']):
                # 只把可证明的远离段排除。近距旋转帧保留待整车连续扫掠复核。
                radius = math.hypot(actor['length'],actor['width'])/2
                if self.row['clause']=='Q22.22':
                    p = self.row['params']
                    length = min(p.get('out_back_m') or [p['shift_length_m']])
                    k = p['shift_m']*math.pi/(2*length)
                    other = .05*p['speed_mps']*(math.hypot(1,k)+radius*k*math.pi/length)
                elif self.row['clause']=='Q22.7':
                    other = .05*prior['speed']*(1+(self.radius+radius)/self.row['params']['radius_m'])
                else:
                    other = .05*prior['speed']
                if 0<near<=bound+other:
                    result['uncertain_ms'].append(dict(ms=ms,id=key))
        if packet['ego_contacts'] or minimum==0:
            self.collided = True
            result['contacts_ms'].append(ms)
        if packet['script_contacts']:
            result['script_contacts_ms'].append(ms)
        if abs(pose.speed)>.05:
            if result['stops'] and self.still==result['stops'][-1]['low_ms']:
                result['stops'][-1]['resume_ms']=ms
            self.still = None
            result.setdefault('started_ms',ms)
        elif 'started_ms' in result:
            if self.still is None:
                self.still = ms
            if ms-self.still==1000:
                result['stops'].append(dict(low_ms=self.still,confirmed_ms=ms,clearance_m=minimum))
        self.state,self.last = pose,{o['id']:o for o in actors}
        return 0. if packet['ego_contacts'] else minimum

    def _measure(self,ms,frame,pose,actors,packet):
        p = self.row['params']
        lead = actors[0]
        proof = packet.get('s04',{})
        local = self.axis.local(pose)
        head = max(x for x,y in world.ego_box(local,self.shape))
        current = self.axis.local(SimpleNamespace(**lead))
        polygon = world.box(dict(lead,x=current.x,y=current.y,yaw=current.yaw))
        gap = min(x for x,y in polygon)-head
        result = self.result
        reasons = []
        if not ms:
            self.origin = lead['x']
            reasons.append('初态')
        prior = self.last.get(lead['id'])
        if prior:
            slope = round((lead['speed']-prior['speed'])*20,6)
            if self.slope!=slope and (self.slope is not None or slope):
                reasons.append('目标变速')
            self.slope = slope
            if not proof and result['trigger_ms'] is None:
                at = p.get('at_m',20 if self.row['clause'] in ('Q22.12','Q22.14') else None)
                if at and prior['x']-self.origin<at<=lead['x']-self.origin:
                    result['trigger_ms'] = ms
                    reasons.append('前车累计行程达到条件')
        if self.axis.crossing is not None:
            occupied = min(y for x,y in polygon)<=1.5 and max(y for x,y in polygon)>=-1.5
            if occupied!=result.get('occupied',False):
                result['occupied'] = occupied
                reasons.append('进入冲突区' if occupied else '驶离冲突区')
            gap = self.axis.crossing-head
        if proof.get('station_m') is not None:
            gap = proof['longitudinal_m']
            zone = '入弯前' if proof['station_m']<0 else '弯中' if proof['station_m']<15*math.pi/2 else '弯后'
            if result.get('curve_stage')!=zone:
                result['curve_stage'] = zone
                reasons.append(zone)
        if self.row['clause']=='Q22.22':
            left,right = max(y for x,y in polygon),min(y for x,y in polygon)
            region = '主车道' if left<1.5 else '相邻车道' if right>1.5 else '压线'
            if result.get('merge_stage')!=region:
                result['merge_stage'] = region
                reasons.append(region)
        for field in ('trigger_ms','stopped_ms','resume_ms','finished_ms'):
            if ms==proof.get(field):
                reasons.append(field)
        if packet['permits']['sends'] or packet['permits']['replies']:
            reasons.append('许可通信')
        if frame['observation']['transitions']:
            reasons.append('感知切换')
        if self.dispatch is not None:
            if frame['plan_ms'] is None:
                result['missing_plan'] += 1
                if 'first_valid_plan' in result:
                    result['post_plan_gap'] += 1
                    result.setdefault('interrupted_at',ms)
            if frame['plan_valid'] and 'first_valid_plan' not in result:
                require(self.dispatch<=frame['plan_ms']<=ms,'首份有效规划的源时刻超界')
                result.update(first_valid_plan=ms,first_valid_source=frame['plan_ms'],
                              initial_wait_ms=ms-self.dispatch)
            if 'first_valid_plan' not in result:
                result['waiting_first_plan'] += 1
        if reasons:
            control = frame['control']
            result['milestones'].append(dict(ms=ms,events=reasons,id=lead['id'],gap_m=gap,
                clearance_m=frame['clearance'],ego_speed=pose.speed,target_speed=lead['speed'],
                planning={k:frame[k] for k in ('plan_ms','target_speed','plan_speed','plan_valid')},
                applied={k:control[k] for k in ('accepted','throttle','brake','steer','source_ms')}))

    def step(self,frame):
        ms = self.clock+50
        require(frame['sim_ms']==frame['sdk_ms']==ms and not frame['manual_requests'] and
                not frame['fixed_inputs'] and not frame['tuning']['events'] and
                not frame['navigation']['commands'],'S04 录制错帧或有外部操作')
        pose = SimpleNamespace(**{k:frame[k] for k in ('x','y','yaw','speed')})
        if ms==0:
            require(math.dist([pose.x,pose.y],s04.positions(self.row)['start']['pose'][:2])<.03
                    and pose.speed==0,'S04 初态')
        packet = self._packet(ms,frame)
        actors = self.receiver.accept(ms,packet,[],[],pose,dispatch_ms=self.dispatch)
        if self.dispatch is None and frame['task_start_ms'] is not None:
            require(frame['task_start_ms']==ms,'S04 派发时刻')
            self.dispatch = ms
        require(self.dispatch==frame['task_start_ms'] and digest(actors)==digest(frame['objects']),
                'S04 任务或交通真值错代')
        self._measure(ms,frame,pose,actors,packet)
        minimum = self._motions(ms,pose,actors,packet)
        require(frame['collision']==self.collided and frame['clearance']==minimum,
                'S04 碰撞或净距与回放不符')
        result = self.result
        if packet.get('s04',{}).get('trigger_ms')==ms:
            require(result['trigger_ms'] is None,'S04 重复触发')
            result['trigger_ms'] = ms
        result['permit_sends'].extend(packet['permits']['sends'])
        result['permit_echoes'].extend(packet['permits']['replies'])
        for action in packet['results']:
            if action['command']['op']=='perception':
                require(not self.sensor.apply(ms,action['event'],action['command']),'S04 感知干预未生效')
        native = frame['weather']['native']
        weather.verify_step(self.weather,ms,native,packet['results'],frame['weather'])
        require(native['quality']=='valid' and native['values']==self.weather.cfg['initial'] or
                ms==0 and native['quality']=='missing','S04 天气来源')
        self.sensor.weather = self.weather.sensor
        sample,log = self.sensor.step(ms,pose,actors)
        obs = frame['observation']
        extra = {'occupied','unknown','cloud_points','cdr_zlib'}
        require(sample and sample.ms==ms and obs.keys()==log.keys()|extra and
                digest(log)==digest({k:obs[k] for k in log}) and digest(sample.polygons)==digest(frame['grid_polygons']),
                'S04 真值与可见性、漏检或采样时间不符')
        publications(obs,sample)
        self.source[ms] = list(map(str,log['capture']['ids']))
        for key in self.source[ms]:
            result['first_visible_ms'].setdefault(key,ms)
        if 'drop_s' in self.row['params']:
            fault=result.setdefault('drop',dict(active_ms=[],released_ms=[],absent_ms=[]))
            override=log['override']
            if override:
                command=override['command']
                require(override['event']=='s04_crossing_drop' and command['action']=='perturb'
                        and command['target_id']==actors[0]['id'] and command['values']==dict(miss_rate=1.)
                        and command['frames']==round(20*self.row['params']['drop_s']),
                        '横穿漏检未针对冻结目标或干预参数改变')
                fault['active_ms'].append(ms)
                if not log['capture']['missed']:
                    fault['absent_ms'].append(ms)
                else:
                    require(log['capture']['missed']==[actors[0]['id']],'横穿漏检实际目标不一致')
            for change in log['transitions']:
                if change['action']=='recover':
                    fault['released_ms'].append(ms)
        if log['capture']['missed']:
            result['missed_ms'].append(ms)
        elif result['missed_ms'] and str(actors[0]['id']) in self.source[ms]:
            result.setdefault('recovered_after_drop',ms)
        result['observed_frames'] += 1
        self.stream.update(canonical([ms,vars(pose),actors,packet['results'],packet.get('s04'),obs['cdr_zlib']]))
        self.clock = ms


class Decisions:
    """使用已有 P1 回执与日志关联合并标签。空帧、无标签和未匹配序号分别计数。"""
    def __init__(self,run,*,traffic=False):
        from probes.formal_ld_check import snapshots
        from representative_dynamic_decisions import Observed
        self.received=Observed() if traffic else None
        self.logs = snapshots(run.path)
        self.rows,self.forwarded = {},{}
        self.counts,self.decisions = Counter(),Counter()
        self.targets = {}
        self.first_follow = {}
        self.follow_transitions = []
        self.last_follow = None

    def step(self,frame,sources,*,matched=None,decoded=None):
        from first_wire import VIS,OBJECTS,LD,visual
        if decoded is None:
            from pilot_readback import decode
        else:
            from representative_s03_cdr import decode
        from probes.formal_ld_check import reconcile
        t = frame['sdk_ms']
        def messages(topic,source,kind):
            for rec in frame.get('wire',{}).get(topic,[]):
                require(rec['type']==kind and rec['source']==source and
                        0<=rec['observed_sdk_ms']<=t,'S04 订阅来源或时刻')
                msg = decode(rec)
                if decoded is not None:
                    # Consumer owns the cache for this frame only. Never reuse by clock or sequence.
                    decoded[id(rec)] = msg
                yield rec,msg
        for rec,msg in messages(OBJECTS,'S.monitor','ld_local_decision_output_msgs/msg/ObstacleInfoArrayMsg'):
            at = round(msg.header.timestamp*1000)-rec['clock_origin_ms']
            require(sources.get(at)==[obj.obstacle_id for obj in msg.obstacles],'S04 转发错源')
            for obj in msg.obstacles:
                self.forwarded.setdefault(obj.obstacle_id,dict(at=at,observed_ms=t,sequence=rec['sequence']))
        for rec,msg in messages(VIS,'S.monitor','visualization_msgs/msg/MarkerArray'):
            marks = [v for v in msg.markers if v.action==0]
            status = [a for a in marks if a.ns=='dynamic_decision/status']
            if not status:
                self.counts['无状态标记'] += 1
                continue
            mark, = status
            sample = visual(mark,rec['clock_origin_ms'])
            if not sample:
                self.counts['无源时刻'] += 1
                continue
            seq,at = sample['seq'],sample['sample_ms']
            labels = [v for v in marks if v.ns.startswith('dynamic_decision/target/') and
                      v.ns.endswith('/label') and v.text.startswith('ID=')]
            require(seq not in self.rows and at in sources and all(v.header.stamp==mark.header.stamp for v in labels),
                    'S04 标记序号重复、无源帧或标签时刻变化')
            keys = [v.text.split()[0][3:] for v in labels]
            verified = reconcile(sample,keys,self.logs.get(seq),sources[at],t)
            self.counts[verified] += 1
            item = dict(sample,frame_ms=t,sequence=rec['sequence'],status=verified,ids=keys)
            self.rows[seq] = item
            if verified=='已核对':
                if matched is not None:
                    matched(t,rec,dict(sample,ids=keys,log=self.logs[seq]))
                for k in keys:
                    self.targets.setdefault(k,dict(item,log=self.logs[seq]))
        for rec,msg in messages(LD,'S.rx','ld_local_decision_output_msgs/msg/LocalDecisionFrameMsg'):
            b = msg.behavior_decision
            self.decisions[str((b.decision_valid,b.behavior_type,b.need_stop,b.target_obstacle_id))] += 1
            key=b.target_obstacle_id if b.decision_valid and b.behavior_type==b.BEHAVIOR_FOLLOW else None
            gap=False
            if self.received is not None:
                previous=self.received.previous
                if not self.received.accept(t,rec,b):
                    if b.decision_sequence>0:
                        continue
                    key=None
                gap=bool(key and b.decision_sequence!=previous+1)
            if gap or key!=self.last_follow:
                self.follow_transitions.append(dict(ms=t,sequence=rec['sequence'],target=key,
                                                    last_ms=t,calls=0,max_gap_ms=0))
                self.last_follow=key
            if self.follow_transitions:
                current=self.follow_transitions[-1]
                current['max_gap_ms']=max(current['max_gap_ms'],t-current['last_ms'])
                current['calls']+=1
                current['last_ms']=t
                if self.received is not None and key:
                    current.setdefault('first_decision',b.decision_sequence)
                    current['last_decision']=b.decision_sequence
            if key:
                self.first_follow.setdefault(b.target_obstacle_id,dict(ms=t,sequence=rec['sequence'],
                                            decision=b.decision_sequence,target_speed=b.target_speed))

    def summary(self):
        return dict(first_forward=self.forwarded,first_matched_ld=self.targets,markers=self.counts,
                    first_follow=self.first_follow,follow_transitions=self.follow_transitions,
                    behavior=self.decisions,log_count=len(self.logs),
                    unpaired=sorted(self.logs.keys()-self.rows.keys()),matches_sha256=digest(self.rows))


def ledger_identity(db,manifest,row):
    """只读同条件台账。原始位置由计划给出，额外位置须查真实分配及关联，不推算编号。"""
    from campaign_gate import COUNTS
    from campaign_results import OUTCOMES
    token = manifest['request_id']
    info = manifest['formal']
    first = s04.definition(row)['first']
    cid = digest(row)
    rec = db.execute("""SELECT s.*,a.result attempt,c.data condition,b.stage,b.config,
            coalesce(h.data,f.data) entry,coalesce(h.seal,f.seal) seal
            FROM attempts a JOIN slots s ON a.slot=s.slot
            JOIN batches b ON s.batch=b.id JOIN conditions c ON b.config=c.config AND s.cid=c.cid
            JOIN formal_scenes f ON s.batch=f.batch AND s.cid=f.cid
            LEFT JOIN formal_prior_bindings h ON h.token=a.id WHERE a.id=?""",(token,)).fetchone()
    require(rec and rec['batch']==BATCH and rec['stage']=='formal' and rec['side']==0 and
            rec['cid']==cid==digest(json.loads(rec['condition']))==info['condition_sha256'] and
            rec['config']==info['plan'] and rec['result']==rec['attempt'],'S04 尝试、位置、版本或条件不符')
    if rec['result'] is not None:
        stored = json.loads(rec['result'])
        require(stored['run_id']==token and stored.get('executed') is True and stored['locked'] and
                stored['audit']=='verified','S04 历史尝试未完整核验')
    scene = json.loads(rec['entry'])
    job = {k:rec[k] for k in ('batch','cid','rep','side','kind','slot')}
    job.update(versions=INITIAL,**{k:scene[k] for k in ('scene_id','revision','defaults_revision')})
    snapshot = dict(manifest['snapshot'])
    snapshot['scene_digest'] = snapshot.pop('native_scene_digest')
    require(digest(job)==digest(manifest['campaign']) and scene['frozen_cid']==cid and
            scene['scope']==info['scope']==APPROVAL and scene['id']==job['scene_id']==snapshot['scene_id'] and
            info['scene_binding']==rec['seal']==digest(scene) and
            scene['checked']==[digest([manifest['binding'],snapshot])],'S04 当次绑定、重复号或原件摘要不符')
    group = {s['slot']:s for s in db.execute(
        'SELECT * FROM slots WHERE batch=? AND cid=? AND side=0 ORDER BY slot',(BATCH,cid))}
    original = [s for s in group.values() if s['kind']=='original']
    diagnostic = [s for s in group.values() if s['kind']=='diagnostic']
    retests = [s for s in group.values() if s['kind']=='retest']
    require(len(group)==3+len(diagnostic)+len(retests) and
            [(s['slot'],s['rep']) for s in original]==[(first+i,i+1) for i in range(3)] and
            all(s['slot']>3*sum(COUNTS.values()) for s in diagnostic+retests) and
            [s['rep'] for s in retests]==list(range(1,len(retests)+1)),'S04 原始位置或追加序号错误')

    def completed(slot):
        data = group[slot]['result']
        require(data,'S04 所引用的位置未完成')
        record = json.loads(data)
        require(record['algorithm'] in OUTCOMES and db.execute(
            'SELECT 1 FROM attempts WHERE id=? AND slot=? AND result=?',
            (record['run_id'],slot,data)).fetchone(),'S04 无对应已提交尝试')
        return record

    if diagnostic:
        require([s['rep'] for s in diagnostic]==list(range(1,8)) and
                len({completed(s['slot'])['algorithm'] for s in original})>1,
                'S04 诊断须源于原始三次分歧并完整分配七次')
    ancestry = []
    current = rec['slot']
    while True:
        origin = db.execute('SELECT original FROM retests WHERE slot=?',(current,)).fetchone()
        repair = db.execute('SELECT original,review FROM formal_repairs WHERE retry=?',(current,)).fetchone()
        if group[current]['kind']!='retest':
            require(not origin and not repair,'S04 原始或诊断位置不可充当复测')
            break
        require(origin and origin[0] in group and origin[0]<current,'S04 复测关联断裂、跨条件或成环')
        previous = origin[0]
        result = completed(previous)
        if repair:
            require(repair['original']==previous and result.get('halt') and
                    isinstance(repair['review'],str) and repair['review'].strip(),'S04 停派复核关联错误')
        else:
            require(group[previous]['kind']=='original','S04 普通复测必须来自已结束原始位置')
        ancestry.append(dict(slot=previous,kind=group[previous]['kind'],run_id=result['run_id'],
                             review=repair['review'] if repair else None))
        current = previous
    return dict(kind=job['kind'],rep=job['rep'],slot=job['slot'],source_slots=[s['slot'] for s in original],
                ancestry=ancestry,submitted=rec['result'] is not None)


def trace(run,row,*,observer=None):
    """由调度端核定身份后复核单条锁定录制，或经下方 review 读取已结档原件。"""
    from formal_archive import ReadLedger
    from formal_writer import completion
    from site_map import graph_diff
    from start_area import verify_reset
    m = run.manifest
    info = s04.validate(m['snapshot'],m['binding'],row)
    job = m['campaign']
    require(run.locked and run.status=='complete' and m['mode']=='formal' and m['recording']=='locked'
            and m['events_complete'] and m['request_id']==run.run_id and job['batch']==BATCH
            and job['cid']==digest(row) and job['versions']==INITIAL and job['side']==0
            and digest(info)==digest({k:m['formal'][k] for k in info}),'S04 真实运行、位置或绑定')
    with ReadLedger(run.path.parent.parent).transaction() as db:
        ledger = ledger_identity(db,m,row)
    receipt = completion(run)
    from first_wire import VIS,OBJECTS,LD
    def load(key):
        return json.loads((run.path/(key+'.json')).read_bytes())
    setup,sdk = load('module-readback'),load('sdk-execution')
    params,epoch = setup['parameters'],setup['epoch']
    expected = {k:v for role in INITIAL for k,v in m['binding'][role]['values'].items()}
    require(not setup['differences'] and setup['token']==run.run_id and
            epoch==params['c1_control/scene_epoch']==params['route_planner_node/diagnostics.scene_epoch'] and
            params['c1_control/task_id']==run.run_id and digest(expected)==digest({k:params[k] for k in expected})
            and params['local_decision_node/dynamic_decision.enabled'] is True and
            params['local_decision_node/dynamic_decision.topics.perception']==OBJECTS_TOPIC,
            'S04 运行参数、订阅或代次')
    verify_reset(sdk['start'],sdk['goal'],m['snapshot'])
    road,topic = load('route-map-service'),load('map-readback')
    require(not road['differences'] and not topic['differences'] and topic['bundle_id']==s04.hashes(row)[0]
            and topic['graph']==road['graph'] and not graph_diff(s04.model(row),topic['graph']),
            'S04 地图服务、道路或版本')
    if row['clause']=='Q22.12':
        items = {item['id']:item for item in topic['graph']['traffic']}
        elements = program(row)['elements']
        ring = elements['A']['points']
        require(items['s_22']==dict(id='s_22',name='traffic',type=0,points=ring+ring[:1]) and
                items['S_stop_stop']==dict(id='S_stop_stop',name='stop',points=elements['stop']['points']),
                'S04 排队区域或停车点未加载')
    frames = Frames(row,run.run_id,epoch)
    ld = Decisions(run,traffic=True)
    channels = {'world','observation','control','weather','navigation','decision','native','plan',
                'wire:'+VIS,'wire:'+OBJECTS,'wire:'+LD}
    if observer is not None:
        from pilot_readback import CMD,APPLIED
        channels.update(('wire:'+CMD,'wire:'+APPLIED))
        if row['clause']=='Q22.12':
            from representative_permit_proof import Visits
            channels.update('wire:'+topic for topic in Visits.topics)
    for frame in run.frames(channels):
        frames.step(frame)
        ld.step(frame,frames.source)
        if observer is not None:
            observer(frame)
        end = s04.observation_end(info,frame)
    if end:
        require(all(run.outcome[k]==v for k,v in end.items()),'S04 观察期结束状态')
    else:
        require(frame['failed'] or frame['arrived'] or frame['collision'],'S04 非预期截短')
    require(frames.clock==sdk['last_sdk_ms']==m['last_ms'] and sdk['first_sdk_ms']==0 and
            sdk['steps']==m['frame_count']==len(frames.source) and m['step_ms']==50 and
            frames.dispatch is not None and frames.dispatch==sdk['task_start_ms'],'S04 录制窗口或派发时钟')
    frames.result['decision_sequence']=ld.received.summary()
    if row['clause']=='Q22.23':
        from representative_dynamic_decisions import fusion,release
        frames.result['stop_release']=release(fusion(run.path),ld.received.rows,ld.rows,params)
    return dict(frames.result,**ledger,token=run.run_id,cid=digest(row),dispatch_ms=frames.dispatch,
                completion=receipt,manifest=digest_file(run.path/'manifest.json'),last_ms=frames.clock,
                requested_ms=info['observation_ms'],outcome=run.outcome,stream_sha256=frames.stream.hexdigest(),
                ld=ld.summary(),scope='仅作交通、感知及决策来源复核。不得据此直接签发或判定通过。')


def review(state,token):
    from editor_scenes import EditorScenes
    from formal_archive import Catalog
    from site_map import SiteMap
    state = Path(state).resolve(strict=True)
    require((state.parents[2]/'after.json').is_file(),'S04 只读取已关闭来源')
    catalog = Catalog(state,Path(__file__).resolve().parents[3])
    run = catalog.recorded_run(token)
    m = run.manifest
    row = s04.by_cid(m['campaign']['cid'])
    origin = run.path.parent.parent
    snap = dict(m['snapshot'])
    sealed = snap['scene_digest']
    snap['scene_digest'] = snap.pop('native_scene_digest')
    scene = EditorScenes(origin/'desktop/userdata',origin/'scene-snapshots').restore(sealed)
    require(scene.configuration==dict(schema=2,snapshot=snap,binding=m['binding']),'S04 归档配置')
    site = SiteMap.load(origin,snap['bundle_id'])
    s04.native_site(site,scene,row)
    verify(scene,site,snap)
    return trace(run,row)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description='复核已关闭 S04 原件，须已有 ROS 消息类型环境')
    parser.add_argument('state',type=Path)
    parser.add_argument('token')
    args = parser.parse_args()
    print(json.dumps(review(args.state,args.token),ensure_ascii=False,allow_nan=False,indent=2))
