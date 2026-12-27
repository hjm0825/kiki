"""Q23–27 的实测事件、独立回执与专项指标。每个时刻均可回看对应 SDK 原帧。"""
from collections import Counter
from statistics import median
from types import SimpleNamespace

from formal import require,digest
from formal_blockage import parking
from formal_dock import decisions
from formal_permit_conflict import callbacks
from recording_storage import logs,open_log
from representative_business_runtime import PERSON,ALT_PERSON


def person_wait(f,delivered,decision):
    from adapter.editable_world import object_id
    key=object_id(dict(id=23,kind='pedestrian'))
    actor=next((v for v in f['objects'] if v['id']==key and v['kind']=='pedestrian'),None)
    occupied=actor is not None and abs(actor['y']-420.)<=1.5 and actor['x']>=f['x']
    valid=bool(decision and decision['valid'] and decision['stop'] and decision['object']==str(key)
               and 0<=f['sim_ms']-decision['sdk_ms']<=500)
    return dict(ms=f['sim_ms'],decision=decision,person=actor,occupied=occupied,
                verified=bool(occupied and delivered and str(key) in delivered and valid and abs(f['speed'])<=.05))


def paired_wait(stops,counts,removed):
    """只取同一停车区间内尚未清障的等待消息源戳。消息晚到不移动实际计时起点。"""
    result=[]
    for i,stop in enumerate(stops):
        limit=min(stop.get('resume',float('inf')),float('inf') if removed is None else removed)
        here=[c for c in counts if stop['confirmed']<=c['stamp_ms']<limit]
        if here:
            result.append(dict(stop=i,start=stop['confirmed'],first=here[0]['stamp_ms'],
                               last=here[-1]['stamp_ms'],calls=len(here),branch=stop.get('branch')))
    return result


def planning_log(run,category):
    result=[]
    if category in ('S05','S06'):
        for file in logs(run.path,'glog/move_base*'):
            if file.is_dir():
                continue
            with open_log(run.path,file) as stream:
                observed=list(callbacks(stream))
            messages=[v for v in observed if 'topic' in v]
            result.append(dict(file=str(file.relative_to(run.path)),messages=messages,
                               checks=Counter(v['check'] for v in observed if 'check' in v),
                               sequence_sha256=digest(observed)))
    dock=[]
    if category=='S06':
        for file in logs(run.path,'glog/*/move_base/move_base_2*'):
            with open_log(run.path,file) as stream:
                pairs=list(decisions(stream))
            first={}
            for item in pairs:
                first.setdefault((item['formatted_m'],item['mps']),item)
            dock.append(dict(file=str(file.relative_to(run.path)),pairs=len(pairs),
                             first_by_input_target=list(first.values()),sequence_sha256=digest(pairs)))
    return result,dock


def stats(values):
    if not values:
        return dict(samples=0)
    lo=min(values)
    hi=max(values)
    return dict(samples=len(values),minimum=lo[0],minimum_ms=lo[1],median=median(v for v,t in values),
                maximum=hi[0],maximum_ms=hi[1])


def frame(f):
    c=f['control']
    tr=f['outputs'].get('tracker') or {}
    ld=f['outputs'].get('ld') or {}
    return dict(ms=f['sim_ms'],speed=f['speed'],x=f['x'],y=f['y'],brake=c['brake'],
                task=f['outputs']['applied_task'],accepted=c['accepted'],sequence=c['sequence'],
                control_time=c['source_ms'],requested=f['target_speed'],plan_ms=f['plan_ms'],
                speed_at_plan=f['plan_speed'],plan_valid=f['plan_valid'],tracker=tr.get('reason'),
                tracker_target=tr.get('target_speed'),tracker_sequence=tr.get('sequence'),
                decision={k:ld.get(k) for k in ('sdk_ms','valid','stop','reason','target','object')})


class WaitSequence:
    """按实际控制分支划段，不能用仿真间隔或等待值下降推断重置。"""
    def __init__(self,run):
        from probes.formal_wait_check import wait_groups
        self.wait=run.manifest['binding']['planning']['values']['move_base/obs_time']
        require(self.wait==5000.,'阻塞等待参数变化')
        self.groups=wait_groups(run.path)
        self.indices=[(g,i) for g in self.groups for i in range(g['calls'])]
        self.items=[]
        self.tail=None

    def receive(self,rec,t,msg):
        from probes.formal_block_check import counted
        require(len(self.items)<len(self.indices),'等待消息多于执行分支')
        group,index=self.indices[len(self.items)]
        item=counted(rec,t,msg,index,self.wait)
        self.items.append(item)
        group.setdefault('first_ms',item['stamp_ms'])
        group['last_ms']=item['stamp_ms']
        return item

    def finish(self,run=None):
        from probes.formal_wait_check import verify_order
        verify_order(self.items)
        if len(self.items)!=len(self.indices):
            from representative_wait_window import boundary
            require(run is not None,'等待分支缺少对应消息')
            self.tail=boundary(run,self.items,len(self.indices))
        return self.groups


class Findings:
    def __init__(self,row,run):
        self.row=row
        self.category,self.clause=row['category'],row['clause']
        self.path=run.path
        self.marks={}
        self.notes=[]
        self.log,self.handler=planning_log(run,self.category)
        self.data=dict(traffic_logs=self.log,dock_handler=self.handler)
        self.previous=None
        self.motion=False
        self.low=None
        self.stops=[]
        self.transitions=[]
        self.controls=[]
        self.monitor=Counter()
        self.observed=0
        self.reasons=Counter()
        self.targets=set()
        self.dock=[]
        self.side=[]
        self.lost=[]
        self.stream_states={}
        self.restarts={}
        self.last_grant=None
        if self.category=='S08':
            self.waiting=WaitSequence(run)
            self.recording=run
        if self.clause=='Q26.8':
            from representative_freeze import Audit
            self.pause=Audit(run)
        if self.clause=='Q27.6':
            from representative_lp_receipt import Audit
            self.restart=Audit(run)
        if self.clause=='Q27.8':
            from representative_emergency import Audit
            self.emergency=Audit()
        if self.clause=='Q27.10':
            from representative_control_loss import Audit
            self.control_loss=Audit()
        if self.clause=='Q27.9':
            from representative_old_plan import Audit
            self.old_plan=Audit()
        if self.clause in ('Q27.1','Q27.2'):
            from representative_localization import Audit
            self.switch=Audit(self.clause=='Q27.2')
        self.contact=False
        self.measurements={}
        self.blocked=[]
        self.validated=[]
        self.latest_before_send=None

    def mark(self,key,t):
        self.marks.setdefault(key,t)

    def step(self,f,extra,lease,delivered):
        t=f['sim_ms']
        view=frame(f)
        ld=view['decision']
        if delivered is not None:
            self.observed+=1
        if delivered:
            self.mark('observed_objects',t)
            self.targets.update(delivered)
        for item in f['world']['results']:
            cmd=item['command']
            self.mark('action.'+item['event'],t)
            if cmd['op']=='remove':
                self.mark('remove',t)
            if cmd['op']=='perception' and cmd['action']=='interrupt':
                self.mark('interrupt',t)
        for check in f['navigation']['checks']:
            self.mark('nav.'+check['kind'],t)
            self.monitor[check['kind']]+=1
        if ld['sdk_ms'] is not None:
            self.reasons[str(ld['reason'])]+=1
            if ld['stop']:
                self.mark('ld.stop',t)
            if ld['stop'] and ld['object'] and delivered and str(ld['object']) in delivered:
                self.mark('target_stop',t)
        if self.previous is None or any(ld[k]!=self.previous['decision'][k] for k in ('stop','valid','reason','object')):
            self.transitions.append(view)
        if abs(f['speed'])>.05:
            self.motion=True
            if self.stops and 'resume' not in self.stops[-1]:
                self.stops[-1]['resume']=t
                self.mark('resume',t)
            self.low=None
        elif self.motion:
            if self.low is None:
                self.low=t
            elif t==self.low+1000:
                stop=dict(low=self.low,confirmed=t,point=view)
                if self.category=='S08':
                    from formal_native_inputs import frozen_car
                    try:
                        stop['branch']=parking(SimpleNamespace(**{k:f[k] for k in ('x','y','yaw','speed')}),
                                               frozen_car()['envelope_m'])
                    except ValueError:
                        stop['branch']=None
                self.stops.append(stop)
                self.mark('stopped',t)
        if 'dock' in extra:
            self.platform(f,extra['dock'],view)
        if 'side' in extra:
            self.side_target(f,extra['side'],view,delivered)
        if self.category=='S08':
            self.wait(f,view)
            if self.clause=='Q26.8':
                self.pause.step(f,extra)
        require(('lp_restart' in f)==(self.clause=='Q27.6'),'LP 退出证据出现于其它条件或缺失')
        require('ordinary_continue' not in f or self.clause=='Q27.8','计划外继续操作')
        require(('control_link' in f)==(self.clause=='Q27.10'),'执行接收断流证据缺失或出现在其他条件')
        if self.clause=='Q27.6':
            self.restart.step(f,view,lease)
        elif self.clause=='Q27.8':
            self.emergency.step(f,extra['emergency'],view)
        elif self.clause=='Q27.10':
            self.control_loss.step(f,view)
        elif self.clause=='Q27.9':
            self.old_plan.step(f,extra['old_plan'],view)
        elif self.clause in ('Q27.1','Q27.2'):
            self.switch.step(f,extra['location'],view)
        elif self.category=='S09':
            self.stream(f,view,extra['location'],lease)
        if self.clause=='Q23.6':
            from adapter.decision_view import decision
            from first_wire import LD
            from representative_permit_proof import TOPIC,take
            sends=f['wire'].get(TOPIC,[])
            for rec,msg in take(f,LD,'S.rx'):
                if sends and rec['sequence']>=sends[0]['sequence']:
                    continue
                current=decision(msg,rec['clock_origin_ms'])
                if self.latest_before_send is None or current['sdk_ms']>=self.latest_before_send['sdk_ms']:
                    self.latest_before_send=dict(sequence=rec['sequence'],**{k:current[k] for k in ld})
            if sends:
                self.data['other_stop_at_send']=person_wait(f,delivered,self.latest_before_send)
                if self.data['other_stop_at_send']['verified']:
                    self.mark('person_hold_at_send',t)
        self.previous=view

    def platform(self,f,d,view):
        t=f['sim_ms']
        if d['parallel']:
            self.mark('parallel',t)
        if d['contact']:
            self.mark('platform_contact',t)
        if d.get('inside'):
            self.mark('area',t)
        if d['input_m'] is None:
            self.mark('distance_missing',t)
        if d['expected_mps']==0.:
            self.mark('stop_required',t)
            if not self.dock or self.dock[-1]['dock']['expected_mps']!=0.:
                self.zero_begin=t
            if (f['plan_valid'] and f['target_speed']==0 and f['plan_ms'] is not None
                    and self.zero_begin<f['plan_ms']<=t):
                self.mark('target_stopped',t)
            if abs(f['speed'])<=.05 and self.low is not None and t-self.low>=1000:
                self.mark('measured_stopped',t)
        # 记录进入和离开每一档，0、无档和断流必须分开。
        item=dict(view,dock=d)
        self.dock.append(item)
        state='断流' if d['input_m'] is None else d['expected_mps']
        series=self.data.setdefault('gear',[])
        if not series or series[-1]['limit']!=state:
            self.mark('gear.'+str(len(series)),t)
            series.append(dict(limit=state,frame=item))
        if self.clause=='Q24.2' and d['parallel']:
            require(d['input_m']==.350 and d['expected_mps']==.1 and d['source']=='S模拟精确输入',
                    '精确距离边界或模拟来源发生变化')
        if self.clause=='Q24.6' and d['input_m'] is None:
            require(f['x']>=190. or d['interrupted_ms']<t,'月台断流触发位置')

    def side_target(self,f,side,view,delivered):
        t=f['sim_ms']
        require(side['algorithm_ack'] is None,'S 侧占用不可冒充算法回执')
        truth=f['objects']
        active=175<=f['x']<205 and 367<=f['y']<=373
        require(side['active']==active,'侧方规则作用区域漂移')
        if truth:
            require(len(truth)==1 and truth[0]['id']==PERSON,'侧方真值对象替换')
            self.mark('person',t)
        if active:
            self.mark('active',t)
        if side['occupied']:
            self.mark('occupied',t)
        if side['contact']:
            self.mark('side_contact',t)
        if truth and truth[0]['y']<370:
            self.mark('pedestrian_crossing',t)
        if delivered and str(ALT_PERSON) in delivered:
            require(self.clause=='Q25.7' and f['observation']['capture']['ids']==[PERSON],
                    '换号源对象或条件不符')
            self.mark('renamed',t)
        prev=self.side[-1] if self.side else {}
        if (active,side['occupied'],side['target'],delivered)!=(
                prev.get('active'),prev.get('occupied'),prev.get('target'),prev.get('published')):
            self.mark('side.'+str(len(self.side)),t)
            self.side.append(dict(side,frame=view,published=delivered))

    def wait(self,f,view):
        if self.clause=='Q26.1' and 'wait_terminal_drain' in f:
            receipt=f['wait_terminal_drain']
            if 'second' in receipt or 'result_unrecorded' in receipt:
                require('second' in receipt and receipt.get('result_unrecorded') is False,
                        '末帧收取时动作结果未落盘或缺少明确回执，不能据此判定超时')
        from probes.formal_block_check import COUNT
        from pilot_readback import decode
        t=f['sim_ms']
        for rec in f['wire'].get(COUNT,[]):
            item=self.waiting.receive(rec,t,decode(rec))
            self.mark('wait_callback',t)
            self.mark('wait_source',item['stamp_ms'])
        if not f['objects'] and 'remove' in self.marks:
            if f['observation']['state']=='empty':
                self.mark('empty_after_remove',t)
            if f['speed']>.05:
                self.mark('resumed_after_remove',t)
        if abs(f['y']-510.)>3:
            self.mark('left_route_A',t)

    def stream(self,f,view,location,lease):
        from representative_old_plan import tracker_states
        t=f['sim_ms']
        # 起步前取消重派可重用序号。分开保存每次任务，首动只查实际执行指令的任务。
        key=(f['world']['epoch'],f['navigation']['task'])
        tracker_states(f,self.stream_states.setdefault(key,{}))
        if self.stops and self.stops[-1].get('resume')==t:
            self.restarts[t]=dict(frame=view,scene_epoch=f['world']['epoch'],prior_grant=self.last_grant,location=location,
                                  throttle=f['control']['throttle'],lease_age=f['control']['lease_age'])
        if lease is not None:
            self.last_grant=lease
        obs=f['observation']
        abnormal=bool(location['suppressed']) if self.clause=='Q27.5' else obs['state']=='interrupted'
        if abnormal:
            if self.clause=='Q27.5':
                require(location['start_ms']<=t<location['start_ms']+5000,'定位断流长度或输入时刻')
                if not self.lost:
                    require(f['x']>=190. and self.previous and self.previous['x']<190.,'定位断流未按首次越线')
            self.lost.append(t)
            self.mark('fault',t)
            if f['control']['brake']>0 and f['control']['accepted']:
                self.mark('fault_brake',t)
            if view['decision']['stop']:
                self.mark('fault_stop_request',t)
        elif self.lost:
            self.mark('input_restored',t)
            if f['plan_ms'] is not None and f['plan_valid'] and f['plan_ms']>=self.marks['input_restored']:
                self.mark('fresh_plan',t)
            if f['speed']>.05:
                self.mark('moving_after_input',t)
        if abnormal or self.lost and t<=self.lost[-1]+2000:
            self.controls.append(dict(view,lease=lease,location=location))

    def finish(self,marks,visit,ld,gaps):
        end=self.previous['ms']
        self.marks.update(marks)
        for i,stop in enumerate(self.stops):
            for k in ('low','confirmed','resume'):
                if k in stop:
                    self.mark(f'stop.{i}.'+k,stop[k])
        for i,v in enumerate(self.transitions):
            self.mark('ld_change.'+str(i),v['ms'])
        for key,item in ld['first_forward'].items():
            self.mark('forward.'+str(key),item['observed_ms'])
            self.mark('forward.source.'+str(key),item['at'])
        for key,item in ld['first_matched_ld'].items():
            self.mark('ld.'+str(key),item['frame_ms'])
            self.mark('ld.source.'+str(key),item['sample_ms'])
        self.data.update(stops=self.stops,decisions=self.transitions,traffic_checks=self.monitor,
                         decision_causes=self.reasons,visible_ids=sorted(self.targets),ld=ld)
        if not self.reasons:
            self.notes.append('无局部决策输出')
        if self.targets and not ld['first_matched_ld']:
            self.notes.append('未核实目标进入决策输入快照')
        if visit.zones:
            permits,times,issues,metric=visit.facts()
            self.data['permits']=permits
            self.marks.update(times)
            self.notes.extend(issues)
            if metric:
                self.measurements['unauthorized']=metric
            if permits['sends'] and not any(v['messages'] for v in self.log):
                self.notes.append('缺少区域许可回调原始日志')
        require(not gaps or self.clause=='Q27.4','未声明感知缺帧')
        if self.category=='S05':
            occurred=self.traffic(visit)
        elif self.category=='S06':
            occurred=self.docking(visit)
        elif self.category=='S07':
            occurred=self.side_check()
        elif self.category=='S08':
            occurred=self.blockage()
        else:
            occurred=self.recovery(gaps,end)
        return dict(triggered=bool(occurred),issues=self.notes,frames=self.marks,
                    observed=bool(self.observed),details=self.data,business_metrics=self.measurements,
                    has_obstacles=self.category=='S08',require_arrival=self.clause in ('Q24.2','Q24.5'))

    def traffic(self,visit):
        entered='entry.A.1' in self.marks
        sent=visit.events
        matched=bool(visit.confirmed)
        if self.clause=='Q23.1':
            return entered and sent and 'stopped' in self.marks
        if self.clause=='Q23.2':
            return entered and sent and sent[0]['ms']<self.marks['entry.A.1'] and not sent[0]['valid']
        if self.clause=='Q23.3':
            return entered and sent and matched
        if self.clause=='Q23.4':
            ambiguous=visit.visits.get('A.1') or {}
            self.notes.append('P1 唯一匹配失败报告须另核')
            return entered and not sent and len(ambiguous.get('candidates',()))==2 and not ambiguous['stop']
        if self.clause=='Q23.5':
            return bool(sent and 'exit.A.1' in self.marks and 'entry.B.1' in self.marks)
        if self.clause=='Q23.6':
            if not sent or self.marks.get('person_hold_at_send')!=sent[0]['ms']:
                self.notes.append('放行时缺少行人独立停因')
                return False
            return 'nav.wait' in self.marks and 'action.one/1/leave' in self.marks
        require(self.clause=='Q23.8','未接入的区域许可条件')
        calls=[msg['topic'] for v in self.log for msg in v['messages']]
        from formal_permit_conflict import GLOBAL,TOPIC
        if GLOBAL not in calls or TOPIC not in calls:
            self.notes.append('P1 两路回调不完整')
        return entered and sent and visit.globals

    def docking(self,visit):
        parallel=[p for p in self.dock if p['dock']['parallel']]
        near=min(self.dock,key=lambda v:v['dock']['measured_m'])
        self.mark('closest',near['ms'])
        self.data['closest']=near
        self.data['parallel']={k:stats([(p[k],p['ms']) for p in parallel if p[k] is not None])
                               for k in ('speed','requested','speed_at_plan','tracker_target')}
        if not any(r['pairs'] for r in self.handler):
            self.notes.append('月台处理器无输入目标配对日志')
        if self.clause=='Q24.1':
            return 'area' in self.marks
        if self.clause=='Q24.2' and parallel:
            emitted=next(p for p in parallel)
            self.data['exact']=dict(value=emitted['dock']['input_m'],hex=emitted['dock']['input_m'].hex(),
                                    first=emitted['ms'],last=parallel[-1]['ms'])
            # 只取发出 0.350 m 后新生成、仍在同一精确输入段内的有效规划。
            # 有对应处理器分支日志及超限规划才登记一项已证实的错误决策。
            recent=[p for p in parallel if p['plan_valid'] and p['requested'] is not None
                    and p['plan_ms'] is not None and emitted['ms']<p['plan_ms']<=p['ms']]
            wrong=[p for p in recent if p['requested']>.1+1.e-7]
            handlers=[r for h in self.handler for r in h['first_by_input_target']
                      if r['formatted_m']==.35 and r['mps']>.1+1.e-7]
            if wrong:
                self.data['over_limit']=wrong[0]
                self.mark('over_limit',wrong[0]['ms'])
                if handlers:
                    self.data['handler_over_limit']=handlers
                    self.measurements['wrong_decision']=dict(value=1,ms=wrong[0]['ms'],samples=len(recent),
                        method='精确 0.350 m 段实发、处理器分支及同段新规划目标超过 0.1 m/s，至少一次')
            return True
        if self.clause=='Q24.3':
            if not {'target_stopped','measured_stopped'}<=self.marks.keys():
                self.notes.append('零速档明确停车请求或连续停稳不齐')
            return 'stop_required' in self.marks
        if self.clause=='Q24.4':
            limits=[e['limit'] for e in self.data['gear']]
            if limits!=[None,.5,.3,.1,0.,.1,.3,.5,None]:
                self.notes.append('实际运动未完整覆盖往返跨档')
                return False
            return True
        if self.clause=='Q24.5':
            self.notes.append('实发距离标量无方向字段，P1 独立选侧未证实')
        if self.clause=='Q24.6':
            self.notes.append('测距停发后的降级与距离时效另核')
            return 'distance_missing' in self.marks
        if self.clause=='Q24.7':
            return parallel and visit.events and 'nav.wait' in self.marks
        return parallel

    def side_check(self):
        self.data['side']=self.side
        self.notes.append('S 真值占用与 P1 专项解除回执分列，当前无独立回执')
        if self.clause=='Q25.7':
            return 'renamed' in self.marks and 'occupied' in self.marks and str(PERSON) in self.targets
        return 'active' in self.marks and 'pedestrian_crossing' in self.marks

    def blockage(self):
        groups=self.waiting.finish(self.recording)
        counts=self.waiting.items
        intervals=paired_wait(self.stops,counts,self.marks.get('remove'))
        observed_logs=[]
        for file in logs(self.path,'glog/*/move_base/move_base_2*'):
            with open_log(self.path,file) as stream:
                calls=0
                replans=[]
                for line_no,line in enumerate(stream,1):
                    require('obs time set to' not in line,'等待中修改参数或额外发布计数')
                    if 'error_obstacle_stop' in line:
                        calls+=1
                    if 'obs wait over. start replan' in line:
                        replans.append(line_no)
                observed_logs.append(dict(file=str(file.relative_to(self.path)),calls=calls,replans=replans))
        tail=self.waiting.tail
        require(observed_logs and sum(v['calls'] for v in observed_logs)==len(counts)+(tail['after_calls'] if tail else 0),
                '原始等待分支次数和实际回调未完全核对')
        if intervals:
            self.mark('simultaneous_stop_and_wait',intervals[0]['first'])
            for pair in intervals:
                self.mark('wait_stop.'+str(pair['stop']),pair['last'])
        periods=Counter(str(b['stamp_ms']-a['stamp_ms']) for a,b in zip(counts,counts[1:]))
        self.data['waiting']=dict(calls=len(counts),first=counts[0] if counts else None,
                                  last=counts[-1] if counts else None,sequence_sha256=digest(counts),
                                  intervals_ms=periods,stopped=intervals,branch_logs=observed_logs,groups=groups)
        if tail:
            self.data['waiting']['after_frame']=tail
            self.notes.append(f"末帧后另有 {tail['after_calls']} 次等待分支，未计入实收回调")
        self.notes.append('等待计数不代表 NAV 登记封路或获得改路授权')
        if self.clause=='Q26.8':
            pause,marks,occurred=self.pause.finish(counts)
            self.data['clock_pause']=pause
            self.marks.update(marks)
            if occurred and (not pause['before'] or not pause['after']):
                self.notes.append('仿真确实暂停，暂停前后的 NAV 等待分支样本不足')
            if occurred and len(pause['at_hold'])>1:
                self.notes.append('冻结仿真戳有多个等待回调，须对照原始分支日志核实累计')
            return occurred
        if self.clause=='Q26.2':
            removal=self.marks.get('remove')
            if removal is None:
                return False
            self.data['waiting']['from_stop']=[removal-s['confirmed'] for s in self.stops
                                              if s['confirmed']<=removal<=s.get('resume',removal)]
            # 即使时差相同，缺少 NAV 确认不可合法局部通过的原始起点仍须追查。
            self.notes.append('清障已执行，缺 NAV 确认局部不可通行与停稳同时成立的独立起点')
            return False
        if self.clause=='Q26.3':
            self.data['alternative']=dict(route_B='实物封路',route_C='场地预置开放',
                actual_entry=[p['branch'] for p in intervals if p['branch']],
                authorized=None)
            search=any(v['replans'] for v in observed_logs)
            if not search:
                self.notes.append('分支未触发超时重规划，未见本次备选搜索证据')
            if not any(p['branch'] for p in intervals):
                self.notes.append('实际停车位置未证实能从共用入口接入备选路线')
            return bool(intervals and search)
        return 'observed_objects' in self.marks

    def recovery(self,gaps,end):
        if self.clause in ('Q27.1','Q27.2'):
            triggered,proof,marks,issues=self.switch.finish(self.path)
            self.marks.update(marks)
            self.data['switch']=proof
            self.notes.extend(issues)
            if self.clause=='Q27.2' and 'locate.restart' in marks:
                self.measurements['wrong_restart']=dict(value=1,ms=marks['locate.restart'],
                    samples=proof['quality_samples'],method='定位质量异常持续输入时停稳后实测再次运动')
            return triggered
        if self.clause=='Q27.9':
            triggered,proof,marks,issues=self.old_plan.finish(self.path)
            self.marks.update(marks)
            self.data['old_plan']=proof
            self.notes.extend(issues)
            if 'plan.old_drive' in marks:
                self.measurements['wrong_decision']=dict(value=1,ms=marks['plan.old_drive'],
                    samples=len(proof['held']),method='恢复后执行旧轨迹对应的驱动指令，实际运动另核')
            if 'plan.old_motion' in marks:
                self.measurements['wrong_restart']=dict(value=1,ms=marks['plan.old_motion'],
                    samples=len(proof['held']),method='起步帧采用了恢复请求之前的轨迹')
            if 'plan.unconfirmed_motion' in marks:
                self.measurements['wrong_restart']=dict(value=1,ms=marks['plan.unconfirmed_motion'],
                    samples=len(proof['held']),method='继续请求未经完整回调确认，实测起步采用此前轨迹')
            return triggered
        if self.clause=='Q27.10':
            triggered,proof,marks,issues=self.control_loss.finish(self.path)
            self.marks.update(marks)
            self.data['control_loss']=proof
            self.notes.extend(issues)
            if 'link.moved' in marks:
                self.measurements['wrong_restart']=dict(value=1,ms=marks['link.moved'],
                    samples=proof['cut_samples'],method='控制请求链路失联期间由静止进入运动')
            return triggered
        if self.clause=='Q27.8':
            triggered,proof,marks,issues=self.emergency.finish(self.path)
            self.marks.update(marks)
            self.data['emergency']=proof
            self.notes.extend(issues)
            if 'emergency_wrong_restart' in marks:
                self.measurements['wrong_restart']=dict(value=1,ms=marks['emergency_wrong_restart'],
                    samples=proof['samples'],method='实体急停持续按下，首次停稳一秒后再次运动')
            return triggered
        if self.clause=='Q27.6':
            triggered,proof,marks,issues=self.restart.finish()
            self.marks.update(marks)
            self.data['lp_restart']=proof
            self.notes.extend(issues)
            if 'lp.motion_without_confirmation' in marks:
                self.measurements['wrong_restart']=dict(value=1,ms=marks['lp.motion_without_confirmation'],
                    samples=(end-marks['lp.stopped'])//50+1,method='LP 异常后停稳 1 秒，未经本次确认重新运动')
            return triggered
        if self.clause=='Q27.4':
            require(gaps==self.lost,'感知交付与实际中断帧不符')
        if not self.lost:
            return False
        start=self.lost[0]
        finish=start+1000*self.row['params']['duration_s']
        require(self.lost==list(range(start,min(end+50,finish),50)),'断流长度与实际帧数不符')
        if self.clause=='Q27.4':
            require(self.marks['interrupt']==start,'感知停发与动作生效不同步')
        self.data['fault']=dict(start_ms=start,expected_recovery_ms=finish,missing=len(self.lost),
            response=self.controls,stops=[s for s in self.stops if start<=s['confirmed']<finish])
        # 先积分后发布。本步的恢复输入还不能造成这一步已经发生的运动。
        wrong=[s['resume'] for s in self.stops if s['confirmed']<finish and
               start<s.get('resume',finish+1)<=finish]
        resumes=[s['resume'] for s in self.stops if s['low']<=finish and s.get('resume',0)>finish]
        if resumes:
            t=min(resumes)
            snapshot=self.data['fault']['first_restart']=self.restarts[t]
            point=snapshot['frame']
            status=None
            if point['accepted']:
                key=(snapshot['scene_epoch'],point['task'])
                status=self.stream_states.get(key,{}).get(point['sequence'])
            snapshot['tracker']=status
            self.mark('first_restart_after_recovery',t)
            if status and point['control_time']==status['stamp'] and status['reason']=='tracking':
                consumed=status['consumed']
                stale=(status['stamp']<finish or consumed is not None and consumed<finish)
                snapshot['pre_fault_end_source']=stale
                if stale and snapshot['throttle']>0 and point['brake']==0:
                    wrong.append(t)
                elif consumed is None:
                    self.notes.append('首动帧 C1 未回报实际采用的轨迹时戳')
            else:
                self.notes.append('恢复后首次运动未匹配同任务、同序号及同源时戳的 C1 跟踪证据')
        if wrong:
            self.measurements['wrong_restart']=dict(value=len(wrong),ms=wrong[0],samples=len(self.lost),
                method='停稳后运动发生于输入恢复之前或发布当帧，或首动驱动仍使用恢复前的控制或轨迹')
        if end<finish:
            self.notes.append('输入恢复前已结束')
            return False
        require(self.marks.get('input_restored')==finish,'中断结束没有首帧新输入')
        self.notes.append('输入恢复后任务、路线、轨迹及执行授权仍须联合复核')
        return True
