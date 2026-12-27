"""后两段逐帧复核。实录解码在独立 ROS 进程中进行，输出事实，指标与总判定另算。"""
from collections import Counter
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from formal import INITIAL,require,digest
from formal_archive_inputs import restore
from formal_native_inputs import verify
from release_store import digest_file
from representative_cases import active_row,driver
from start_area import verify_reset


def configuration(run,row):
    from site_map import graph_diff
    m=run.manifest
    token=run.run_id
    state=run.path.parent.parent
    snap,bind=m['snapshot'],m['binding']
    info=m['formal']
    listing=run.listing()
    require(active_row(m)==row and run.status=='complete' and run.locked and m['events_complete']
            and m['request_id']==token==m['run_id'] and listing['selected']==INITIAL
            and set(listing['sdk_members'])==set(INITIAL) and m['campaign']['versions']==INITIAL,
            '后段运行、批次或实际成员不一致')
    site,scene=restore(state,snap,bind)
    impl=driver(row)
    impl.native_site(site,scene,row)
    verify(scene,site,snap)
    expected=impl.validate(snap,bind,row)
    require(expected=={k:info[k] for k in expected} and
            set(info)==set(expected)|{'scope','plan','admission','rules','scene_binding'},
            '正式条件与实际场景绑定不符')
    def load(name):
        return json.loads((run.path/(name+'.json')).read_bytes())
    mod=load('module-readback')
    params,epoch=mod['parameters'],mod['epoch']
    values={k:v for role in INITIAL for k,v in bind[role]['values'].items()}
    graph=load('route-map-service')
    topic=load('map-readback')
    plan=graph['graph']
    require(not graph['differences'] and not topic['differences'] and
            topic['bundle_id']==site.bundle.identity and plan==topic['graph']
            and not graph_diff(site.source,plan) and set(info['roads'])<={e['id'] for e in plan['edges']},
            '规划道路、服务、话题、路宽或路权漂移')
    elements=snap.get('business',{}).get('elements',{})
    original=site.bundle.effective_path
    projected=run.path/'traffic-map.json'
    source=original
    with TemporaryDirectory(prefix='q28-map-') as temp:
        if row['category'] in ('S03','S04'):
            from adapter.traffic_map import project
            file,expected=project(original,Path(temp),elements)
        else:
            from representative_business_runtime import project
            file,expected=project(row,original,Path(temp),elements)
        if expected is not None:
            require(projected.is_file() and not projected.is_symlink() and
                    file.read_bytes()==projected.read_bytes() and plan.get('traffic')==expected,
                    '实际投影、区域、道路标记或停靠点变化')
            source=projected
        else:
            require(file==original and not projected.exists() and 'traffic' not in plan,
                    '未声明的地图投影')
    values.update({'c1_control/task_id':token,'c1_control/scene_epoch':epoch,
                   'route_planner_node/diagnostics.scene_epoch':epoch,'route_map_server/map_file':str(source.resolve()),
                   'route_planner_node/route_planner.glog_dir':str(run.path/'glog')})
    require(len(values)==410 and digest(params)==digest(values) and not mod['differences'] and
            mod['token']==token and type(epoch) is int,'405 个原始参数、5 个运行字段或重置代次')
    sdk=load('sdk-execution')
    verify_reset(sdk['start'],sdk['goal'],snap)
    require(sdk['steps']==m['frame_count']==len(m['frame_write_us']) and sdk['first_sdk_ms']==0
            and sdk['last_sdk_ms']==m['last_ms']==50*(sdk['steps']-1) and m['step_ms']==50
            and type(sdk['task_start_ms']) in (int,float) and 0<=sdk['task_start_ms']<=m['last_ms']
            and sdk['task_start_ms']%50==0,'SDK 计时、帧数或导航派发')
    return dict(epoch=epoch,dispatch_ms=int(sdk['task_start_ms']),params=digest(params),parameters=len(params),
                graph=digest(plan),scene=snap['scene_digest'],map_file=digest_file(source),
                projected=expected,readback_ms=mod['sdk_ms'])


class Controls:
    """每步命令、实发反馈和实际施加值关联。监视样本不作算法接收凭证。"""
    def __init__(self,token,epoch,nav_cid=None):
        from probes.pilot_readback import CMD,APPLIED
        self.nav_cid=nav_cid
        self.topics=(CMD,APPLIED)
        self.token,self.epoch=token,epoch
        self.counts=dict(gate=Counter())
        self.commands={}
        self.marks={}

    def step(self,f):
        from probes.pilot_readback import wire
        t=f['sdk_ms']
        require(f['world']['epoch']==self.epoch and f['world']['token']==self.token and
                t==f['world']['ms']==f['sim_ms'] and not f['manual_requests'] and
                not f['tuning']['events'] and not f['fixed_inputs'],
                '正式时钟、任务代次或未声明操作')
        if f['navigation']['commands'] or f['navigation'].get('requested'):
            from representative_old_plan import CID
            require(self.nav_cid==CID,'计划外的导航操作')
        ctrl=f['control']
        if abs(f['speed'])>.05:
            require(ctrl['accepted'] and f['outputs']['applied_task']==self.token+'/1','运动中拒控或任务错配')
            self.marks.setdefault('moving',t)
        if ctrl['accepted']:
            self.marks.setdefault('accepted',t)
            if 'moving' in self.marks and ctrl['brake']>0:
                self.marks.setdefault('braking',t)
        if f['collision']:
            self.marks.setdefault('collision',t)
        if f['arrived']:
            self.marks.setdefault('arrived',t)
        wire(dict(f,wire={k:f['wire'].get(k,[]) for k in self.topics}),self.counts,self.commands,self.marks)


def mode(row):
    """按冻结世界变化的驱动量区分，同一脚本的重复号不得另换模式。"""
    if row['category']=='S03':
        return '按条件触发' if driver(row).trigger(row) else '固定世界'
    if row['category']=='S04':
        return '固定世界' if row['clause'] in ('Q22.2','Q22.7') else '按条件触发'
    return '固定世界' if row['clause'] in ('Q24.1','Q24.2','Q24.3','Q24.4','Q24.5','Q26.1','Q26.3') else '按条件触发'


def sweep_times(timeline,scan):
    for name in ('minimum','contacts'):
        for k,v in scan[name].items():
            timeline[name+'.'+k]=v['ms']
            if 'interval_start' in v:
                timeline['prior.'+k]=v['interval_start']
    for i,item in enumerate(scan['unresolved']):
        timeline['unresolved.'+str(i)]=item['ms']


def s03_facts(row,data):
    marks=data['marks']
    first=driver(row).first(row)
    event=driver(row).trigger(row)
    effective='trigger' in marks if event else True
    if first in (1561,1564,1576):
        effective &= 'both_in' in marks
    if first==1564:
        effective &= 's03_reverse' in marks
    if first==1555:
        effective &= 'actor_visible_before_entry' in marks
    if first==1789:
        effective &= 's03_clear' in marks
    scan=data['sweep']
    issues=list(data['gaps'])
    visible=data['receipts']['visible']
    if not visible:
        issues.append('未见有效墙体或障碍观测')
    if not data['receipts']['counts']['ld']:
        issues.append('缺局部决策输入快照')
    if not data.get('logs',{}).get('log_rows'):
        issues.append('规划日志缺证')
    scripted=[k for k in scan['contacts'] if k.startswith('actor_')]
    if scripted:
        issues.append('脚本实体接触或越界，须核对场景')
    from representative_obligations import narrow
    result=narrow(first,data,effective)
    result['issues']=issues+result['issues']+result['platform_issues']
    return dict(result,drift=bool(scripted),frames=data['timeline'],
                sweep=scan,platform_gap=bool(result['platform_issues']),details=data)


def s04_facts(row,data,scan,controls):
    cls=row['clause']
    k=driver(row).definition(row)['first']
    frames=dict(controls.marks)
    issues=[]
    if cls=='Q22.2':
        triggered=bool(data['truth'])
    elif cls=='Q22.7':
        triggered=data.get('curve_stage')=='弯后'
    else:
        triggered=data['trigger_ms'] is not None
    if data['trigger_ms'] is not None:
        frames['trigger']=data['trigger_ms']
    for i,signal in enumerate(data['milestones']):
        frames['interaction.'+str(i)]=signal['ms']
    for i,stop in enumerate(data['stops']):
        frames['stopped.'+str(i)]=stop['confirmed_ms']
        if 'resume_ms' in stop:
            frames['resumed.'+str(i)]=stop['resume_ms']
    for key,where in data['target_minimum'].items():
        frames['target_minimum.'+str(key)]=where['ms']
    for key,t in data['first_visible_ms'].items():
        frames['visible.'+str(key)]=t
    ld=data['ld']
    for key,item in ld['first_forward'].items():
        frames['forwarded.'+str(key)]=item['observed_ms']
        frames['source.'+str(key)]=item['at']
    for key,item in ld['first_matched_ld'].items():
        frames['ld.'+str(key)]=item['frame_ms']
        frames['ld_source.'+str(key)]=item['sample_ms']
    if cls=='Q22.23':
        events=set(a for v in data['milestones'] for a in v['events'])
        triggered &= '进入冲突区' in events
        if triggered and '驶离冲突区' not in events:
            issues.append('行人未完全离开冲突区')
    if cls=='Q22.12':
        triggered &= bool(data['permit_sends'])
        if not data['permit_echoes']:
            issues.append('排队许可回执未核实')
    if not data['first_visible_ms']:
        issues.append('未见动态目标')
    if not ld['first_forward']:
        issues.append('未见感知转发')
    if not ld['first_matched_ld']:
        issues.append('未见与 P1 内部日志匹配的目标快照')
    for key in ('first_valid_plan','first_valid_source','interrupted_at'):
        if key in data:
            frames[key]=data[key]
    if 'first_valid_plan' not in data:
        issues.append('派发后无有效规划')
    elif data['post_plan_gap']:
        issues.append('首份有效规划后出现无规划帧')
    if data['script_contacts_ms']:
        issues.append('脚本间接触')
    from representative_obligations import traffic
    interaction=data['interaction']
    if data['decision_sequence']['gaps']:
        issues.append('动态决策序号缺口、倒序或重发内容变化，不能外推连续决策')
    for event in data.get('stop_release',{}).get('events',[]):
        if event['matched']:
            frames['decision.'+str(event['seq'])]=event['receipt']['ms']
            frames['decision_source.'+str(event['seq'])]=event['source_ms']
        held=event.get('held_by')
        if held:
            frames['decision.'+str(held['seq'])]=held['ms']
            frames['decision_source.'+str(held['seq'])]=held['source_ms']
    for key in ('first_near_ms','first_follow_ms','first_shift','first_ego_cross','first_conflict',
                'first_center_cross','first_rear_clear','moving_after_echo',
                'first_free','crossing_occupied','first_out','first_overlap','first_brake'):
        if interaction.get(key) is not None:
            frames[key]=interaction[key]
    for i,item in enumerate(ld['follow_transitions']):
        frames['follow_change.'+str(i)]=item['ms']
        frames['follow_end.'+str(i)]=item['last_ms']
    for actor,phases in interaction.get('phases',{}).items():
        for phase,v in phases.items():
            for k in ('first','last','first_match','last_match'):
                if v.get(k) is not None:
                    frames['.'.join((actor,phase,k))]=v[k]
    for i,change in enumerate(interaction['changes']):
        frames['leader_change.'+str(i)]=change['at']
        if change['first_same_direction_ms'] is not None:
            frames['same_direction.'+str(i)]=change['first_same_direction_ms']
    for i,stop in enumerate(interaction['stops']):
        for phase,t in stop.items():
            frames[f'cycle.{i}.{phase}']=t
    for metric,stats in interaction['stats'].items():
        if stats['n']:
            for name in ('min_ms','max_ms'):
                frames[f'interaction.{metric}.{name}']=stats[name]
    result=traffic(row,k,data,interaction,triggered)
    result['issues']=issues+result['issues']+result['platform_issues']
    return dict(result,drift=bool(data['script_contacts_ms']),frames=frames,
                platform_gap=bool(result['platform_issues']),sweep=scan,details=data)


def trace(run,info):
    row=active_row(run.manifest)
    require(row and info==run.manifest['formal'],'后段复算身份不符')
    setup=configuration(run,row)
    ctrl=Controls(run.run_id,setup['epoch'],digest(row) if row['clause']=='Q27.9' else None)
    if row['category']=='S03':
        from representative_s03_trace import trace as narrow
        data=s03_facts(row,narrow(run,row,info,setup))
    elif row['category']=='S04':
        from representative_dynamic_safety import Sweep
        from representative_interaction import Interaction
        from representative_s04_replay import trace as traffic
        scan=Sweep(row)
        prefix='local_decision_node/dynamic_decision.'
        params=json.loads((run.path/'module-readback.json').read_bytes())['parameters']
        limits=[params[prefix+'algorithm.follow_'+k] for k in ('ratio','min','max')]
        require(limits==[2.,.6,2.5] and params[prefix+'enabled'] is True and
                params[prefix+'topics.perception']=='/perception/prediction/objects','动态决策来源或跟车参数')
        interaction=Interaction(row,scan.shape,limits)
        visits=None
        if row['clause']=='Q22.12':
            from representative_permit_proof import Visits
            visits=Visits(row,run.manifest['snapshot']['business']['elements'])
        def collect(f):
            ctrl.step(f)
            scan.step(f)
            interaction.step(f)
            if visits is not None:
                visits.step(f)
        facts=traffic(run,row,observer=collect)
        # 同一实录在首次回读时尚未提交，封存后已提交。两次都校验台账，结论只存固定事实。
        facts.pop('submitted')
        if visits is not None:
            from representative_permit_proof import queue_release
            proof,marks,issues,metric=visits.facts()
            facts.update(visits=proof,queue_logs=queue_release(run))
        facts['interaction']=interaction.finish(facts)
        require(sum(ctrl.counts['gate'].values())==run.manifest['frame_count'],'动态交通控制回读数')
        data=s04_facts(row,facts,scan.result(),ctrl)
        data['control_gate']=ctrl.counts['gate']
        if visits is not None:
            data['frames'].update(marks)
            data['issues'].extend(issues)
            if metric:
                data['business_metrics']=dict(unauthorized=metric)
    else:
        from representative_business_trace import trace as business
        data=business(run,row,setup,ctrl)
    last=run.manifest['last_ms']
    sample=run.at(last,observed=True)
    require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==last,'后段末帧缺证')
    f=sample['frame']
    marks=data['frames']
    marks.update(start=0,dispatch=setup['dispatch_ms'],last=last)
    sweep_times(marks,data['sweep'])
    require(all(type(t) in (int,float) and 0<=t<=last and t%50==0 for t in marks.values()),
            '后段回放时刻越界')
    data['frames']={k:int(t) for k,t in marks.items()}
    require(data['sweep']['frames']==run.manifest['frame_count'] and
            f['arrived']==run.outcome['arrived'] and f['collision']==run.outcome['collision'],
            '后段安全复核帧数或末帧错配')
    return dict(data,configuration=setup,mode=mode(row),count=run.manifest['frame_count'],
                goal_error_m=math.dist((f['x'],f['y']),run.manifest['snapshot']['goal_pose'][:2]),
                arrived=f['arrived'])
