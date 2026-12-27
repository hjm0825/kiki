"""只读核对 Q22.2 纵向分离、直道路界及适用的单项门限。"""
import math
from types import SimpleNamespace

from adapter.editable_world import ego_box,object_id
from campaign_results import judge
from first_trace import sweep
from formal import require
from formal_follow import inputs
from formal_follow_window import FollowWindow
from formal_native_inputs import frozen_car


def separation(frames,row):
    require(row['clause']=='Q22.2','仅限匀速直道')
    shape = frozen_car()['envelope_m']
    command = inputs(row)['draft']['events']['q22_follow']['actions']['spawn']['command']
    ident = object_id(command)
    radius = math.hypot(max(shape['front'],shape['rear']),max(shape['left'],shape['right']))
    clock = FollowWindow(row)
    previous = None
    minimum,boundary = (math.inf,None),(math.inf,None)
    for frame in frames:
        outcome = clock.step(frame)
        t = frame['sim_ms']
        actor, = frame['objects']
        require(actor['id']==ident and actor['created_ms']==0 and actor['source_ms']==t and
                actor['source']=='S' and not frame['collision'] and
                all(actor[k]==command[k] for k in ('kind','yaw','y','speed','width','length','height')) and
                abs(actor['x']-command['x']-command['speed']*t/1000)<1e-7,'匀速前车或接触状态')
        pose = SimpleNamespace(**{k:frame[k] for k in ('x','y','yaw')})
        require(all(math.isfinite(v) for v in vars(pose).values()),'位姿非有限值')
        poly = ego_box(pose,shape)
        margin = min(min(x-150,350-x,y-398.5,401.5-y) for x,y in poly)
        front = max(x for x,y in poly)
        if previous:
            prev,left,edge,last_margin = previous
            _,error = sweep(prev,pose,radius)
            # 主车扫掠在端点凸包加弓高内。前车只向前，区间起点的车尾为全段下界。
            gap = left-actor['length']/2-max(edge,front)-error
            minimum = min(minimum,(gap,t))
            boundary = min(boundary,(min(last_margin,margin)-error,t))
        previous = pose,actor['x'],front,margin
    require(previous and outcome and outcome['status']=='observed','无完整观察窗')
    return dict(end_ms=t,intervals=t//50,front_lower_m=minimum[0],front_end_ms=minimum[1],
                road_lower_m=boundary[0],road_end_ms=boundary[1])


def compare(raw,bounds,rules):
    require(len(raw)==33 and raw.keys()==rules['metrics'].keys(),'指标缺项')
    require(bounds['front_lower_m']>0 and bounds['road_lower_m']>=0 and raw['collision']['value']==0,
            '扫掠无法排除接触或越界，须逐段复查')
    measured = {k:dict(v) for k,v in raw.items()}
    item = measured['boundary']
    require(item['value'] in (None,0),'路界记录矛盾')
    item.update(raw_value=item['value'],value=0,ms=bounds['end_ms'],method='直道矩形边界全车定曲率扫掠')
    item.pop('reason',None)
    skip = dict(unauthorized='无区域许可',wrong_restart='无恢复事件',recovery='无恢复事件',
                completion='定时观察',arrival_error='无到达义务',switches='无绕障换侧任务',
                duration='非普通80米任务',mean_speed='非普通80米任务',wait='非普通80米任务',
                detour='非普通80米任务',clearance='动态交互单列实测净距、相对运动及制动')
    statuses = {}
    for k,v in measured.items():
        if k in skip:
            continue
        rule = rules['metrics'][k]
        if k=='accel' and v['value'] is not None and 3<v['value']<=3+1e-12 and rule['limit']==3:
            v = dict(v,value=3)
        statuses[k] = judge(v,rule)
    return dict(values=measured,excluded=skip,verdicts=statuses,
                missing=[k for k,s in statuses.items() if s=='证据不足'],
                failures={k:measured[k]['ms'] for k,s in statuses.items() if s=='失败'})


def timeline(trace,motion,speed,bounds,metrics):
    marks = dict(start=0,last=bounds['end_ms'],**trace['marks'],min_gap=trace['min_ms'],
                 closest_interval=bounds['front_end_ms'],road_interval=bounds['road_end_ms'],
                 peak_target=speed['maximum']['ms'],source_target=speed['maximum']['plan_ms'])
    for k in ('closest_interval','road_interval'):
        marks[k+'.previous'] = marks[k]-50
    for i,change in enumerate(trace['changes']):
        marks['visibility.'+str(i)] = change['ms']
    for i,stop in enumerate(motion['stops_after_start']):
        for k,t in stop.items():
            if t is not None:
                marks[f'stop.{i}.{k}'] = t
    for i,s in enumerate(motion['samples']):
        marks[f'motion.{i}'] = s['ms']
    for k,item in metrics['values'].items():
        if item.get('ms') is not None:
            marks['metric.'+k] = item['ms']
    require(all(type(v) in (int,float) and 0<=v<=90000 and v%50==0 for v in marks.values())
            and all(marks.get('metric.'+k)==v and v is not None for k,v in metrics['failures'].items()),
            '关键帧缺失或越界')
    return {k:int(v) for k,v in marks.items()}
