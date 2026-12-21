"""Read-only observations, scoped to one task. A gap never constitutes release."""
import math

from adapter.scene_events import inside
from adapter.tracker_core import Point, projection


def current_plan(frame):
    if 'outputs' not in frame:
        return True
    start = frame['outputs'].get('attempt_sdk_ms')
    return (start is not None and frame.get('plan_ms') is not None and
            frame['plan_ms'] >= start-frame['sdk_ms']+frame['sim_ms'])


def plan_sample(frame):
    """Before the legacy reader selects a publication from another delivery."""
    stamp = frame.get('plan_ms')
    if stamp is not None and not current_plan(frame):
        return dict(plan_ms=None,status='missing')
    data = dict(plan_ms=stamp, status=frame.get('plan_status'))
    if not (frame.get('plan_valid') and data['status']=='valid' and stamp is not None
            and 0 <= frame['sim_ms']-stamp <= 500):
        return data
    points = frame.get('trajectory') or []
    try:
        i, _, distance, *_ = projection([Point(x,y,0) for x,y in points], frame['x'], frame['y'])
    except (ValueError, TypeError):
        return data
    a,b = points[i:i+2]
    heading = math.atan2(b[1]-a[1], b[0]-a[0])
    return dict(data, lateral=distance, heading_error=math.remainder(frame['yaw']-heading, math.tau),
                target=frame.get('target_speed'))


def constraint(key, source, name, trigger, release, **extra):
    return dict(key=key, source=source, name=name, trigger=trigger, release=release, **extra)


def ld_constraints(ld, values):
    """Only take explicit stop flags. The consolidated cap remains a separate output."""
    if ld['stop']:
        yield constraint('stop:'+ld['object'],'LD','决策停车',ld['reason'],'有效决策撤销停车',
                         object=ld['object'])
    for item in ld.get('yields',[]):
        distance = item['safe_distance']
        why = '要求让行' if distance is None else f'要求让行 · 安全距离 {distance:g} m'
        yield constraint('yield:'+item['object'],'LD','对象让行',why,'有效决策不再要求让行',object=item['object'])
    ratio = ld['weather_ratio']
    base = values.get('local_decision_node/constraint_builder.default_max_speed')
    if ratio is not None and base is not None:
        # Frozen P1 DefaultConstraintBuilder, based on LD risk (never on S rainfall).
        setting = values.get('local_decision_node/constraint_builder.'+str(ld['weather'])+'_speed_ratio')
        if setting is not None or not ld['weather']:
            ratio = min(ratio,setting) if setting is not None else ratio
            yield constraint('weather','LD 天气','天气上限 · S 复算',f'{base:g} × {ratio:g}（启动配置）',
                             '环境风险解除',value=base*ratio)
    for road in ld['roads']:
        yield constraint('road:'+road['name'],'道路','道路限速',road['name'],'离开对应里程段',value=road['value'])


class Constraints:
    def __init__(self, manifest):
        self.elements = manifest['snapshot'].get('business',{}).get('elements',{})
        planning = manifest['binding']['planning']
        self.values = planning.get('values',{}) if planning.get('identity',{}).get('frozen') else {}
        self.step = manifest['step_ms']
        self.active, self.released = {}, {}
        self.last = self.task = None

    def update(self, frame):
        now = frame['sim_ms']
        nav, out = frame['navigation'], frame['outputs']
        if self.task!=nav['task'] or self.last is None or now-self.last!=self.step:
            self.active.clear()
            self.released.clear()
        self.last, self.task = now, nav['task']
        gaps = []

        def observe(source, items):
            current = {item['key']:item for item in items}
            for key,prev in list(self.active.items()):
                if prev['source']==source and key not in current:
                    self.released[key] = dict(self.active.pop(key),end=now)
            for key,item in current.items():
                prev = self.active.get(key)
                self.active[key] = dict(item,start=prev['start'] if prev else now)
                self.released.pop(key,None)

        def missing(source, reason):
            gaps.append(reason)
            for key in [k for k,v in self.active.items() if v['source']==source]:
                del self.active[key]

        # These messages come from move_base::check_wait, never from the permit echo.
        visits = frame['world']['permits']['visits']
        zones = [k for k,v in visits.items() if v['inside']]
        area = zones[0] if len(zones)==1 else None
        visit = visits.get(area,{})
        previous = self.active.get('traffic')
        matched = area and visit.get('stop') and visit.get('visit')
        if previous and (not matched or previous['element']!=area or previous['point']!=visit['stop']
                         or previous['visit']!=visit['visit']):
            missing('NAV','Traffic 区域、访问或停车点变化，原等待解除未核实')
        for check in nav['checks'] if out['applied_task']==nav['task'] else ():
            if check['kind']=='timed_wait':
                observe('NAV 计时',[constraint('timer','NAV 计时','等待点停车',
                        'move_base 日志 · 从读取帧复算','计时后重新进入控制规划',
                        until=now+check['duration_ms'])])
            elif check['kind']=='control_plan' and now>=self.active.get('timer',{}).get('until',math.inf):
                observe('NAV 计时',[])
            elif check['kind']=='allow' and not matched:
                missing('NAV','Traffic 放行缺少唯一访问与停车点，未关联')
                continue
            if check['kind']=='allow':
                observe('NAV',[])
            elif check['kind']=='wait':
                if not matched:
                    gaps.append('Traffic 等待缺少唯一访问与停车点')
                observe('NAV',[constraint('traffic','NAV','Traffic 等待','停车点未放行 · 日志 '+str(check['offset']),
                                          'check_wait 报告放行',element=area,point=visit.get('stop'),
                                          visit=visit.get('visit'))])
        if now>=self.active.get('timer',{}).get('until',math.inf):
            gaps.append('等待计时已满，解除未核实')
        observe('S 区域',[constraint('zone:'+k,'S 区域',v.get('name') or k,'后轴进入 · 按配置复算，算法采用未核实',
                                     '后轴离开区域',value=v['speed'],element=k)
                          for k,v in self.elements.items() if v.get('enabled',True) and v['kind']=='speed'
                          and inside((frame['x'],frame['y']),v['points'])])
        ld = out.get('ld')
        if ld and ld['valid'] and 0 <= frame['sdk_ms']-ld['sdk_ms'] <= 500:
            rows = list(ld_constraints(ld,self.values))
            observe('LD',[r for r in rows if r['source']=='LD'])
            weather = [r for r in rows if r['source']=='LD 天气']
            if ld['weather_valid'] and (weather or not ld['weather_risk']):
                observe('LD 天气',weather)
            else:
                missing('LD 天气','天气输入或限速依据不足')
            if ld['road_valid']:
                observe('道路',[r for r in rows if r['source']=='道路'])
            else:
                missing('道路','道路限速缺少有效匹配')
        else:
            why = 'LD 未输出、无效或超过 500 ms'
            if ld and not ld['valid'] and ld['stop']:
                why += ' · 无效帧请求停车 '+ld['reason']
            missing('LD',why)
            missing('LD 天气','天气限速未核实')
            missing('道路','道路限速未核实')
        if current_plan(frame) and frame['plan_status'] in ('valid','protective'):
            observe('LP',[] if frame['plan_valid'] else [
                constraint('lp','LP','保护状态 · S 判读','轨迹保护标志或计算失败','有效轨迹恢复')])
        else:
            missing('LP','LP 轨迹不可用')
        cmd = frame['control']
        if out['applied_task']==nav['task']:
            observe('S 门控',[] if cmd['accepted'] else [
                constraint('gate','S 门控','门控拒绝',cmd['reason'],'门控接纳指令')])
        else:
            missing('S 门控','切换任务，已应用上段指令')
        tracker = out.get('tracker')
        if tracker:
            reason = tracker['reason']
            observe('C1',[] if reason=='tracking' else [
                constraint('c:'+reason,'C1','控制停车',reason,'控制器不再报告该停因')])
        elif cmd['accepted']:
            missing('C1','C1 状态与指令序号未匹配')
        else:
            missing('C1','门控未应用 C1 请求')
        objects = {str(o['id']):o for o in frame.get('objects',[])}
        for key,item in list(self.active.items()):
            obj = objects.get(item.get('object'))
            if obj:
                self.active[key] = dict(item,location=[obj['x'],obj['y']])
        return dict(active=list(self.active.values()), released=list(self.released.values()), gaps=gaps)
