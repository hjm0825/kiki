"""Q18 单条实录只读索引。输出仿真毫秒、SI 实测及复算范围，不作准入判定。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.adapter_core import convex_polygons_distance, convex_polygons_overlap
from adapter.editable_world import box, ego_box, object_id
from ego_geometry import expected, require_equal
from first_cases import MODEL, require, run_config, sdk_site
from history import read_run
from release_store import digest_file
from site_map import SiteMap
from start_area import verify_reset
from view_messages import decode


CHANNELS = {'motion','world','observation','self_rx','control','decision','navigation','plan','weather'}
T100 = Path(__file__).resolve().parents[2]/'vehicle/t100.yaml'


def hull(corners):
    """单调链凸包，保留静止时及共线平移时的整车外廓。"""
    def chain(points):
        stack = []
        for x,y in points:
            while len(stack) >= 2:
                (a,b),(u,v) = stack[-2:]
                if (u-a)*(y-b) > (v-b)*(x-a):
                    break
                stack.pop()
            stack.append((x,y))
        return stack[:-1]
    points = sorted(set(corners))
    return chain(points)+chain(reversed(points))


def sweep(previous, pose, radius):
    # TadRosRuntime._advance 每步按定曲率推进后轴。任一点圆弧至对应弦的最大偏差
    # <= 后轴弓高 + 该点至后轴半径 × (1-cos(转角/2))。弦落在两帧车身凸包内。
    turn = math.remainder(pose.yaw-previous.yaw, math.tau)
    dx,dy = pose.x-previous.x, pose.y-previous.y
    chord = math.hypot(dx,dy)
    mid = previous.yaw+turn/2
    if (abs(turn) > .06 or chord > .150001 or
            abs(dx*math.sin(mid)-dy*math.cos(mid)) > 1e-8):
        raise ValueError('位姿变化与 T100 单步定曲率模型不符')
    error = chord*math.tan(abs(turn)/4)/2 + radius*(1-math.cos(turn/2))
    return (chord*turn/(2*math.sin(turn/2)) if turn else chord),error


def sensor(frame):
    """读取实际序列化样本，目标与预测共用消息，另核点云和整张栅格。"""
    obs,ms = frame['observation'],frame['sdk_ms']
    data = decode(obs,{},ms)
    if (data.get('sample')!=ms or data.get('delivered')!=ms or data.get('expired') or
            not {'grid','cloud','objects'}<=data.keys()):
        raise ValueError('CDR 缺失、损坏、延迟或时刻不符')
    grid = data['grid']
    if ((grid['width'],grid['height'])!=(600,400) or abs(grid['resolution']-.05)>1e-7
            or math.dist(grid['origin'],(-5,-10,0))>1e-7):
        raise ValueError('输入栅格尺寸、分辨率或原点不符')
    objects = data['objects']
    ids = [o['id'] for o in objects]
    counts = dict(objects=len(ids),prediction=sum(len(o['prediction']) for o in objects),
                  cloud=len(data['cloud']),grid=sum(b-a for a,b,v in grid['spans'] if v==100),
                  unknown=sum(b-a for a,b,v in grid['spans'] if v==-1))
    if (obs['capture']['ids']!=ids or obs['capture']['ms']!=ms or obs['mode']!='ideal'
            or obs['override'] or obs['capture']['missed'] or obs['capture']['offsets_m']
            or obs['capture']['false_ids'] or counts['unknown']!=obs['unknown']
            or counts['cloud']!=obs['cloud_points'] or counts['grid']!=obs['occupied']):
        raise ValueError('采样记录与 CDR 内容不符')
    if any(len(o['prediction'])!=101 or any(p!=[o['x'],o['y']] for p in o['prediction']) for o in objects):
        raise ValueError('静障预测与当前静止观测不符')
    return ids,counts,objects,data['cloud']


class Trace:
    def __init__(self, run, vehicle):
        manifest = run.manifest
        cfg = run_config(manifest)
        require(manifest.get('q18')==cfg and manifest['request_id']==run.run_id, '运行配置及编号')
        require(manifest['mode'] in ('platform_check','batch') and run.locked,'首测原始锁定录制')
        require(run.schema==2 and run.status!='recording','已结束的新版实录')
        snap = manifest['snapshot']
        require_equal(snap['ego_geometry'],expected(vehicle),'录制主车')
        self.run = run
        self.vehicle = vehicle
        self.shape = vehicle['envelope_m']
        self.radius = math.hypot(max(self.shape['front'], self.shape['rear']),
                                 max(self.shape['left'], self.shape['right']))
        self.case = cfg['case']
        self.barrier = snap['barriers'][0]['command'] if snap['barriers'] else None
        self.ident = object_id(self.barrier) if self.barrier else None
        self.origin = cfg['origin_m']
        self.prev = self.last_wall = self.still = self.moved = self.removal = self.low = None
        self.goal_low = None
        self.frames = self.distance = self.seen = self.before = self.unexpected = 0
        self.marks, self.gaps, self.extrema = {},{},{}
        self.reasons, self.decisions, self.roads = Counter(),Counter(),Counter()
        self.tracker_links, self.lease = Counter(),Counter()
        self.rejections,self.stops=[],[]
        self.plans, self.moving_plans, self.overspeed = Counter(),Counter(),[]
        self.weather = Counter()
        self.events, self.wall_gaps = [],[]
        self.times = {}
        self.summary = dict(run_id=run.run_id, case=self.case, scene=snap['scene_digest'],
            map=snap['bundle_id'], recording=manifest['recording'], locked=run.locked,
            mode=manifest['mode'],status=run.status, outcome=run.outcome,
            config=cfg, envelope_m=self.shape, initial_barrier=self.barrier,
            weather=manifest['binding']['weather'],native_weather_quality=self.weather,
            sensor_config=manifest['binding']['observation'],
            source='时间为 SDK 毫秒，sim_ms 为回放定位。s、y 相对直道右车道起点，左正。净距单位米，速度单位米每秒。',
            sweep='相邻完整帧四角凸包外扩定曲率弓高。lower 为保守下界，sample 为帧上最小值。撤障步仍计入步前实体。',
            response='按实发给运动模型的归一化控制及冻结 T100 参数复算相邻帧速度、弧长、航向变化。tracker_links 只计控制获准帧。',
            interruptions='rejections 为起步后拒控的连续帧区间。stops 为起步后连续低速满秒的区间。两种租约标记可重叠，单列实际帧数。',
            observation='按 S 实际发布的 CDR 解码。self_rx 为 S 自订阅。P1 实际接收、独立方向授权及内部路宽需另查。',
            plan_note='按派发后每帧 S 对轨迹与计算结果的匹配状态计数。missing 含超过 500 ms 无新匹配，不单凭此判断规划端漏发。',
            clock='仅记录单调时钟间隔和仿真步长，冻结操作仍须对照协调器回执。',
            missing=self.gaps, times=self.times, samples=self.marks, extrema=self.extrema,
            actions=self.events, longest_wall_intervals=self.wall_gaps)

    def gap(self, name, ms=None):
        item = self.gaps.setdefault(name,dict(first_ms=ms,count=0))
        item.update(last_ms=ms,count=item['count']+1)

    def extreme(self, name, value, high=False):
        if value is None:
            return
        current = self.extrema.get(name)
        if not current or (value>current['value'] if high else value<current['value']):
            self.extrema[name]=dict(value=value,sdk_ms=self.t,sim_ms=self.sample['sim_ms'],
                                    s=self.sample['s'],y=self.sample['y'])

    def mark(self, name, condition=True):
        if condition and name not in self.marks:
            self.marks[name]=self.sample
            self.times[name]=self.t
            if self.prev and name in ('geometric_entry','removed','started','restarted','failed','arrived'):
                self.marks['before_'+name]=self.marks['last']

    def interval(self,items):
        if not items or self.t!=items[-1]['last_ms']+50:
            items.append(dict(first_ms=self.t,frames=0,rejected=0,lease_flags=0,
                              first_speed=self.sample['speed'],first_target=self.sample['target_speed'],
                              first_s=self.sample['s'],first_brake=self.sample['brake']))
        age=self.sample['lease_age']
        item=items[-1]
        item.update(last_ms=self.t,frames=item['frames']+1,last_speed=self.sample['speed'],
                    rejected=item['rejected']+int(not self.sample['accepted']),
                    lease_flags=item['lease_flags']+int(age['wall_only_expired'] or age['confirming_renewal']))

    def motion(self, f):
        t = self.t
        q,cmd,out = f['q18'],f['control'],f['outputs']
        speed = f['speed']
        if not t:
            pose=[f[k] for k in ('x','y','yaw')]
            verify_reset(pose,self.run.manifest['snapshot']['goal_pose'],self.run.manifest['snapshot'])
            if speed!=0:
                raise ValueError('首帧主车未静止')
        self.sample.update(speed=speed,acceleration=f['acceleration'],clearance=f.get('clearance'),
            plan_ms=f['plan_ms'],plan_status=f['plan_status'],target_speed=f['target_speed'],
            accepted=cmd['accepted'],sequence=cmd['sequence'],source_ms=cmd['source_ms'],
            lease_age=cmd['lease_age'],
            throttle=cmd['throttle'],brake=cmd['brake'],steer=cmd['steer'],gate=cmd['reason'],
            arrived=f['arrived'],failed=f['failed'],collision=f['collision'])
        self.reasons[str(cmd['reason'])]+=1
        self.extreme('peak_speed',speed,True)
        self.extreme('peak_target_speed',f['target_speed'],True)
        self.extreme('maximum_acceleration',f['acceleration'],True)
        self.extreme('minimum_acceleration',f['acceleration'])
        self.extreme('max_lateral_m',self.sample['y'],True)
        self.extreme('min_lateral_m',self.sample['y'])
        if f['task_start_ms'] is not None:
            self.plans[f['plan_status']]+=1
            age=cmd['lease_age']
            self.extreme('max_lease_wall_ms',age['wall_ms'],True)
            self.extreme('max_lease_sim_ms',age['sim_ms'],True)
            for state in ('wall_only_expired','confirming_renewal'):
                if age[state]:
                    self.lease[state]+=1
                    self.mark(state)
                    if abs(speed)>.05:
                        self.lease[state+'_in_motion']+=1
                    if not cmd['accepted']:
                        self.lease[state+'_with_rejected_control']+=1
            if abs(speed)>.05:
                self.moving_plans[f['plan_status']]+=1
                self.mark('moving_without_matching_plan',not f['plan_valid'])
        if abs(speed)>1.5:
            self.mark('over_1_5')
            if not self.overspeed or t!=self.overspeed[-1]['last_ms']+50:
                self.overspeed.append(dict(first_ms=t,frames=0))
            interval=self.overspeed[-1]
            interval.update(last_ms=t,frames=interval['frames']+1)
        self.mark('collision',f['collision'])
        self.mark('dispatch',f['task_start_ms']==t)
        self.mark('arrived',f['arrived'])
        if f['arrived'] and abs(speed)<=.05:
            if self.goal_low is None:
                self.goal_low=t
        else:
            self.goal_low=None
        stable=self.goal_low+1000 if self.goal_low is not None and t-self.goal_low>=1000 else None
        if self.goal_low!=q.get('goal_low_ms') or stable!=q.get('goal_stable_ms'):
            self.gap('终点低速确认与连续实速计时不符',t)
        self.mark('goal_stable',stable==t)
        self.mark('failed',f['failed'])
        self.mark('timeout',q['notices'])
        self.mark('accepted_control',cmd['accepted'])
        self.mark('drive',cmd['accepted'] and cmd['throttle']>0)
        self.mark('brake_in_motion',cmd['accepted'] and cmd['brake']>0 and abs(speed)>.05)
        self.mark('plan',f['plan_valid'] and f['plan_ms'] is not None and f['task_start_ms'] is not None)
        weather=f['weather']
        native=weather['native']
        self.weather[native['quality']]+=1
        fixed=self.summary['weather']
        if native['quality']=='valid':
            self.summary.setdefault('first_native_weather',native)
            if native['values']!=fixed['initial']:
                self.gap('原生天气与固定设置不同',t)
        if weather['setting']!=fixed['initial'] or weather['effects']!=fixed['effects'] or weather['override']:
            self.gap('S 天气或影响开关变化',t)
        tracker = out.get('tracker')
        if cmd['accepted']:
            linked=tracker and tracker.get('sequence')==cmd['sequence']
            self.tracker_links['matched' if linked else 'missing']+=1
            self.mark('tracker_sequence_match',linked)
            self.mark('tracker_sequence_missing',not linked)
        ld = out.get('ld')
        if ld and ld['valid'] and 0<=t-ld['sdk_ms']<=500:
            self.decisions[str(ld['behavior'])]+=1
            self.roads.update(str(r['value']) for r in ld['roads'])
            self.sample['ld']={k:ld.get(k) for k in ('sdk_ms','target','maximum','behavior','reason','stop','object')}
            self.mark('ld_stop',ld['stop'])
            self.mark('ld_bypass',ld['behavior']==4)
        if abs(speed)>.05:
            self.still=None
            if f['task_start_ms'] is not None and t>f['task_start_ms']:
                self.mark('started')
                self.moved=self.times['started']
                self.mark('restarted',self.removal is not None and t>self.removal)
        elif self.moved is not None:
            if self.still is None:
                self.still=t
            self.interval(self.stops)
            self.mark('first_confirmed_stop',t-self.still>=1000)
        if self.moved is not None and not cmd['accepted']:
            self.interval(self.rejections)
            self.mark('moving_control_rejected',abs(speed)>.05)
        if (q['dispatch_ms']!=f['task_start_ms'] or q['started_ms']!=self.moved or
                (q['dispatch_ms'] is not None and q['elapsed_ms']!=t-q['dispatch_ms'])):
            self.gap('派发或起步计时与实速不符',t)
        now = f['monotonic_ns']
        if self.last_wall is not None:
            duration = (now-self.last_wall)/1e6
            self.wall_gaps.append(dict(start_sdk_ms=self.prev['sdk_ms'],end_sdk_ms=t,wall_ms=duration,
                sdk_delta_ms=t-self.prev['sdk_ms'],start_elapsed_ms=self.prev['q18']['elapsed_ms'],
                end_elapsed_ms=q['elapsed_ms'],
                start_clearance_clock=self.prev['world'].get('clearances',{}).get('q18_clear'),
                clearance_clock=f['world'].get('clearances',{}).get('q18_clear')))
            self.wall_gaps.sort(key=lambda item:-item['wall_ms'])
            del self.wall_gaps[5:]
        self.last_wall=now

    def world(self,f):
        w,t=f['world'],self.t
        if (w['token']!=self.run.run_id or w['ms']!=t or w['observed_ms']!=t
                or self.prev and self.prev['world']['epoch']!=w['epoch']):
            raise ValueError('世界身份、代次或观测时刻不符')
        if f.get('manual_requests') or w['event_overrides'] or f.get('fixed_inputs'):
            raise ValueError('首测夹入干预、事件修改或固定许可')
        for result in w['results']:
            self.events.append(result)
            if result['error']:
                self.gap('动作被拒',t)
        for event in w['events']:
            if event['event']=='q18_clear':
                self.summary['clearance_event']=event
                self.mark('trigger')
                a = event['actions']['remove']
                if not a['error'] and a['effective_ms']==t==a['observed_ms'] and not w['entities']:
                    self.removal=t
                    self.mark('removed')
        if w['entities']!=f['objects']:
            raise ValueError('存在预设外交通或世界回读不符')
        objects=f['objects']
        if bool(objects)!=(self.barrier is not None and self.removal is None):
            raise ValueError('路障出现或消失缺少依据')
        if objects:
            if (len(objects)!=1 or objects[0]['id']!=self.ident or objects[0]['created_ms']!=0
                    or objects[0]['source']!='S' or any(objects[0][k]!=self.barrier[k]
                    for k in ('x','y','yaw','length','width','height'))):
                raise ValueError('路障身份、位置或尺寸不符')
        clock=w.get('clearances',{}).get('q18_clear')
        if clock:
            if self.removal is None or t==self.removal:
                # 独立使用首测场地坐标和实速重算，包含撤障本步动作前的世界。
                near=24<=self.sample['s']<=49 and -1.5<=self.sample['y']<=4.5
                if near and self.moved is not None and abs(f['speed'])<=.05:
                    if self.low is None:
                        self.low=t
                else:
                    self.low=None
                confirm=self.low+1000 if self.low is not None and t-self.low>=1000 else None
                trigger=confirm+5000 if confirm is not None and t-confirm>=5000 else None
                if (self.low,confirm,trigger)!=(clock['low_ms'],clock['confirmed_ms'],clock['trigger_ms']):
                    self.gap('实测连续低速计时与清障事件时钟不符',t)
            self.sample['clearance_clock']=clock
            self.mark('near',clock['near'])
            self.mark('low_speed',clock['low_ms']==t)
            self.mark('confirmed',clock['confirmed_ms']==t)
            if clock['trigger_ms']==t:
                self.summary['trigger_clock']=clock
                if clock['confirmed_ms']!=t-5000 or clock['low_ms']!=t-6000:
                    self.gap('触发计时与 1 秒确认及 5 秒等待不符',t)
        elif self.case=='C':
            self.gap('清障计时缺失',t)
        return box(objects[0]) if objects else None

    def response(self,f,path):
        model=self.vehicle
        cfg,cmd=model['kinematics'],f['control']
        if cmd['brake']>0:
            a=-cmd['brake']*cfg['brake_deceleration_mps2']
        elif cmd['throttle']>0:
            a=cmd['throttle']*cfg['drive_acceleration_mps2']
        else:
            a=-cfg['coasting_deceleration_mps2']
        v=self.prev['speed']
        limit=cfg['maximum_speed_mps']
        ramp=min(.05,(limit-v)/a if a>0 else -v/a if a<0 else .05)
        end=v+a*ramp
        distance=.05*end-.5*a*ramp*ramp
        steer=-cmd['steer']*math.radians(model['equivalent_front_steer_limit_deg'])
        turn=distance*math.tan(steer)/model['dimensions']['wheelbase_m']
        errors=dict(speed_error_mps=abs(end-f['speed']),
                    acceleration_error_mps2=abs((end-v)/.05-f['acceleration']),
                    step_error_m=abs(distance-path),
                    yaw_error_rad=abs(math.remainder(f['yaw']-self.prev['yaw']-turn,math.tau)))
        for key,value in errors.items():
            self.extreme(key,value,True)
        if max(errors.values())>1e-8:
            self.gap('控制复算运动与实录不符',self.t)

    def geometry(self,f,obstacle):
        pose=SimpleNamespace(x=f['x'],y=f['y'],yaw=f['yaw'])
        corners=ego_box(pose,self.shape)
        x0,y0=self.origin
        def limits(poly):
            x,y=zip(*poly)
            return dict(start=min(x)-x0,end=x0+100-max(x),right=min(y)-y0+1.5,left=y0+4.5-max(y))
        now=limits(corners)
        self.sample['margins_m']=now
        self.mark('cross_left',now['left']<3.)
        self.mark('entirely_left',now['right']>3.)
        self.mark('rear_passed',now['start']>51 and self.case=='B')
        self.mark('returned',now['left']>=3 and 'cross_left' in self.times and 'rear_passed' in self.times)
        self.mark('outside',min(now.values())<0)
        if self.prev is not None:
            path,error=sweep(self.prev['pose'],pose,self.radius)
            self.response(f,path)
            self.distance+=path
            shape=hull(self.prev['corners']+corners)
            self.extreme('arc_error_m',error,True)
            for side,margin in limits(shape).items():
                self.extreme(side+'_lower_m',margin-error)
            old=self.prev['obstacle']
            if old:
                self.extreme('obstacle_lower_m',max(0.,convex_polygons_distance(shape,old)-error))
                self.extreme('obstacle_sample_m',convex_polygons_distance(corners,old))
        for side,margin in now.items():
            self.extreme(side+'_sample_m',margin)
        if obstacle:
            clearance=convex_polygons_distance(corners,obstacle)
            self.extreme('obstacle_sample_m',clearance)
            if self.extrema['obstacle_sample_m']['sdk_ms']==self.t:
                self.marks['nearest']=self.sample
            if f['clearance'] is None or abs(f['clearance']-clearance)>1e-6:
                self.gap('实录与复算净距不符',self.t)
        f.update(corners=corners,pose=pose,obstacle=obstacle)

    def perception(self,f,obstacle):
        ids,counts,objects,cloud=sensor(f)
        self.seen+=1
        self.sample['published']=counts
        # 单障碍、无遮挡直道。以 25/-5/±10 m 感知矩形与真值轮廓相交独立复核入界。
        pose=f['pose']
        bounds=ego_box(pose,dict(front=25.,rear=5.,left=10.,right=10.))
        visible=bool(obstacle and convex_polygons_overlap(bounds,obstacle))
        self.mark('geometric_entry',visible)
        if not visible:
            self.mark('unexpected_signal',any(counts.values()))
            self.unexpected+=int(any(counts.values()))
            if 'geometric_entry' not in self.times:
                self.before+=1
        elif not ids:
            self.gap('真值已进入闭合感知矩形但无目标发布，请复核边界接触',self.t)
        if ids and ids!=[self.ident]:
            self.gap('发布对象编号与目标不符',self.t)
        if ids and obstacle:
            # 初次露出时只应发布感知框内的部分，不能要求检出框等于完整真值。
            self.sample['targets']=[{k:v for k,v in o.items() if k!='prediction'} for o in objects]
            c,s=math.cos(pose.yaw),math.sin(pose.yaw)
            def inside(x,y,u,v):
                return (-5.00001<=u<=25.00001 and -10.00001<=v<=10.00001
                        and abs(x-self.barrier['x'])<=self.barrier['length']/2+1e-5
                        and abs(y-self.barrier['y'])<=self.barrier['width']/2+1e-5)
            if not all(inside(pose.x+c*u-s*v,pose.y+s*u+c*v,u,v) for u,v in cloud):
                self.gap('点云超出障碍物或感知范围',self.t)
            if not all(inside(x,y,c*(x-pose.x)+s*(y-pose.y),c*(y-pose.y)-s*(x-pose.x))
                       for o in objects for x,y in box(o)):
                self.gap('检测框超出障碍物或感知范围',self.t)
            if not counts['grid'] or not counts['cloud']:
                self.gap('已有目标但点云或占用栅格为空',self.t)
        for channel,count in counts.items():
            self.mark('first_'+channel,count)
        rx=f['perception_rx']
        if rx and rx['sdk_ms']==self.t:
            self.mark('self_rx',rx['objects'])
            self.mark('self_rx_empty_after_removal',self.removal is not None and not rx['objects'])
        if self.removal is not None and not any(counts.values()):
            self.mark('empty_after_removal')

    def read(self):
        run=self.run
        with run.connect() as db:
            db.execute('BEGIN')
            for t,ref in db.execute('SELECT t,block FROM frames ORDER BY t'):
                f,gaps=run._sample(db,t,ref,CHANNELS)
                if not f or gaps:
                    self.gap('录制缺帧或块损坏 '+str(gaps),t)
                    self.prev=self.last_wall=self.still=self.low=None
                    continue
                self.frames+=1
                self.t=f['sdk_ms']
                if (t!=(self.frames-1)*50 or self.t!=t):
                    self.gap('SDK 与回放时钟不连续或未从零开始',self.t)
                if self.prev and self.t-self.prev['sdk_ms']!=50:
                    self.prev=self.last_wall=self.still=self.low=None
                self.sample=dict(sdk_ms=self.t,sim_ms=t,s=f['x']-self.origin[0],
                                 y=f['y']-self.origin[1],yaw=f['yaw'])
                try:
                    self.mark('initial')
                    self.motion(f)
                    obs=self.world(f)
                    self.geometry(f,obs)
                except (KeyError,TypeError,ValueError) as exc:
                    self.gap('帧证据缺失或不符 '+str(exc),t)
                    self.prev=self.last_wall=self.still=self.low=None
                    continue
                try:
                    self.perception(f,obs)
                except (KeyError,TypeError,ValueError) as exc:
                    self.gap('感知证据缺失或不符 '+str(exc),t)
                self.prev=f
                self.marks['last']=self.sample
        if self.frames!=run.manifest.get('frame_count') or (self.frames-1)*50!=run.expected_last:
            self.gap('录制数量或末帧与清单不一致')
        if run.sdk_error:
            self.gap(run.sdk_error)
        last=self.marks.get('last')
        if last:
            self.summary['last_goal_distance_m']=math.hypot(last['s']-90,last['y'])
        self.summary.update(frame_count=self.frames,decoded_sensor_frames=self.seen,
            frames_before_geometric_entry=self.before,signal_outside_geometry_frames=self.unexpected,
            last_low_speed_start_ms=self.still,observed_distance_m=self.distance,gate_reasons=self.reasons,
            plan_status_after_dispatch=self.plans,plan_status_in_motion=self.moving_plans,
            overspeed_intervals=self.overspeed,tracker_links=self.tracker_links,lease_after_dispatch=self.lease,
            rejections=self.rejections,stops=[stop for stop in self.stops if stop['last_ms']-stop['first_ms']>=1000],
            ld_behaviors=self.decisions,ld_road_limits_mps=self.roads)
        needed=['dispatch','started','plan','accepted_control','arrived','goal_stable']
        if self.barrier:
            needed.extend(['geometric_entry','first_objects','first_prediction','first_grid','first_cloud'])
        if self.case=='B':
            needed.extend(['cross_left','rear_passed','returned'])
        if self.case=='C':
            needed.extend(['low_speed','confirmed','trigger','removed','empty_after_removal','restarted'])
        self.summary['not_observed']=[name for name in needed if name not in self.times]
        return self.summary


def trace(path):
    require(digest_file(T100)==MODEL,'复算车型版本')
    run=read_run(path.parent,path.name)
    vehicle=yaml.safe_load(T100.read_text())
    report=Trace(run,vehicle)
    snapshot=run.manifest['snapshot']
    site=SiteMap.load(path.parent.parent,snapshot['bundle_id'])
    sdk_site(site,run.manifest)
    require(all(snapshot.get(k)==v for k,v in site.snapshot_fields.items()),'录制地图派生信息')
    ref=site.source.references['static']
    report.summary['road']={k:ref[k] for k in ('points','direction','width','permissions','maxspeed','markings')}
    if not run.sdk_error:
        sdk=json.loads((path/'sdk-execution.json').read_bytes())
        verify_reset(sdk['start'],sdk['goal'],snapshot)
        geometry=sdk['native_reset']['measured_geometry']
        require_equal(geometry,expected(vehicle),'SDK 实测')
        report.summary['sdk']=dict(start=sdk['start'],goal=sdk['goal'],geometry=geometry,steps=sdk['steps'])
    return report.read()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    print(json.dumps(trace(parser.parse_args().run),ensure_ascii=False,allow_nan=False,indent=2))
