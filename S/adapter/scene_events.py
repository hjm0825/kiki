"""Simulation-time event evaluation. A request is never an acknowledgement."""
from math import dist,isfinite
import re


def order(rows,parents):
    result,seen,stack=[],set(),set()
    def visit(key):
        if key in stack:
            raise ValueError(f'事件或动作依赖成环 {key}')
        if key not in rows:
            raise ValueError(f'前置事件或动作不存在 {key}')
        if key in seen:
            return
        seen.add(key)
        stack.add(key)
        for parent in parents(rows[key]):
            visit(parent)
        stack.remove(key)
        result.append(key)
    for k in rows:
        visit(k)
    return result


def inside(point,poly):
    x,y=point
    flag=False
    for (a,b),(c,d) in zip(poly,poly[1:]+poly[:1]):
        if (b>y)!=(d>y) and x<a+(y-b)*(c-a)/(d-b):
            flag=not flag
    return flag


def location_input(pilot_inputs, state):
    """定位真值连续。仅为明确配置的 GPS 试跑区切换模拟定位输入，不发定位放行。"""
    area = pilot_inputs.get('q27_gps')
    if not area or not area.get('enabled', True):
        return None
    if area['kind'] != 'location' or area.get('mode') != 'gps':
        raise ValueError('试跑定位区与指定的 GPS 模式不符')
    gps = inside((state.x, state.y), area['points'])
    # LP 以 2 识别 GPS。沿用 0 走非 GPS 分支，不能据此声称 LP 确认了室内定位。
    return dict(source='S', simulated='室外' if gps else '室内', area='q27_gps',
                inside=gps, topic='/locate_type', code=2 if gps else 0)


def crosses(p,q,a,b):
    def side(x,y,t):
        return (y[0]-x[0])*(t[1]-x[1])-(y[1]-x[1])*(t[0]-x[0])
    return side(a,b,p)!=0 and side(a,b,p)*side(a,b,q)<=0 and side(p,q,a)*side(p,q,b)<=0


def milliseconds(v):
    if type(v) is not int or v<0:
        raise ValueError('时刻与延迟须为非负整数毫秒')
    return v


def target(cond,elements):
    if 'target' in cond:
        e=elements.get(cond['target'])
        if not e or not e.get('enabled',True):
            raise ValueError('条件引用的业务元素不存在或已禁用')
        return e['points']
    return cond.get('points',[])


def validate_condition(c,elements):
    if not isinstance(c,dict):
        raise ValueError('缺少触发条件')
    milliseconds(c.get('hold_ms',0))
    op=c['type']
    if 'clearance' in c:
        from .q18_timing import validate_clearance
        validate_clearance(c)
    if op in ('all','any'):
        if not isinstance(c.get('items'),list) or not c['items']:
            raise ValueError('组合条件需要子项')
        return {k for item in c['items'] for k in validate_condition(item,elements)}
    if op=='time':
        milliseconds(c['ms'])
    elif op in ('line','distance','region'):
        pts=target(c,elements)
        if 'target' in c:
            kind=elements[c['target']].get('kind')
            if kind and ((op=='line' and kind not in ('trigger','stop_line','dock')) or
                         (op=='region' and kind not in ('traffic','obs_check','speed','no_bypass','location'))):
                raise ValueError('业务元素类型与触发条件不匹配')
        if len(pts)<{'line':2,'region':3,'distance':1}[op] or any(
                len(p)!=2 or not all(isfinite(v) for v in p) for p in pts):
            raise ValueError(f'{op} 目标几何不完整')
        if op=='region' and c.get('edge') not in ('enter','exit','inside'):
            raise ValueError('区域条件需指定进入、离开或在区内')
    elif op=='complete':
        return {c['event']}
    elif op not in ('speed','state','manual'):
        raise ValueError(f'未知触发条件 {op}')
    if op in ('speed','state','distance'):
        if type(c['value']) not in (int,float) or not isfinite(c['value']) or c['value']<0:
            raise ValueError('速度与距离阈值无效')
        if c.get('compare','le') not in ('ge','le'):
            raise ValueError('未知比较方式')
    return set()


def condition_refs(c):
    result=[c['target']] if c.get('target') else []
    for child in c.get('items',[]):
        result.extend(condition_refs(child))
    return result


def has_manual(condition):
    return condition['type']=='manual' or any(has_manual(c) for c in condition.get('items',[]))


def validate_event(event,elements,validate_command=None):
    if 'condition' not in event or 'actions' not in event:
        raise ValueError('事件需要触发条件与动作')
    parents=validate_condition(event['condition'],elements)
    actions=event['actions']
    if not isinstance(actions,dict) or not actions:
        raise ValueError('事件没有动作')
    milliseconds(event.get('delay_ms',0))
    if type(event.get('limit',1)) is not int or event.get('limit',1)<1:
        raise ValueError('触发上限须为正整数')
    for key,action in actions.items():
        if not re.fullmatch(r'[\w.-]{1,64}',key):
            raise ValueError('动作编号无效')
        for field in ('delay_ms','timeout_ms'):
            milliseconds(action.get(field,0))
        for field in ('after','wait'):
            if not isinstance(action.get(field,[]),list):
                raise ValueError('动作依赖须为编号列表')
        if 'until' in action:
            parents.update(validate_condition(action['until'],elements))
        cmd=action.get('command')
        if isinstance(cmd,dict) and cmd.get('op')=='permit':
            from .traffic_permits import validate
            validate(cmd,elements)
            if 'until' in action and cmd.get('mode')!='periodic':
                raise ValueError('仅周期许可可设置额外停止条件')
        elif isinstance(cmd,dict) and cmd.get('op')=='weather' and 'until' in action:
            raise ValueError('天气动作按实际渐变结束确认，请另设后续条件')
        elif validate_command:
            validate_command(action['command'])
    sequence=order(actions,lambda a:a.get('after',[])+a.get('wait',[]))
    return parents|set(event.get('requires',[])),sequence


def point(actor):
    return [actor['x'],actor['y']]


class Engine:
    def __init__(self,events,elements=None,baseline=None,fixed=False,validate_command=None):
        self.events={k:v for k,v in events.items() if v.get('enabled',True)}
        self.elements=elements or {}
        self.baseline=baseline or {}
        self.fixed=fixed
        self.parents={}
        self.sequence={}
        for key,event in self.events.items():
            if not re.fullmatch(r'[\w.-]{1,64}',key):
                raise ValueError('事件编号无效')
            self.parents[key],self.sequence[key]=validate_event(event,self.elements,validate_command)
            if fixed:
                if key not in self.baseline:
                    raise ValueError('固定世界缺少事件原始记录')
                for item in self.baseline[key]:
                    milliseconds(item['trigger_ms'])
                    if item['trigger_ms']%50:
                        raise ValueError('原始触发时刻与仿真步不符')
                    for action in self.sequence[key]:
                        saved=item['actions'][action]
                        cmd=event['actions'][action]['command']
                        if isinstance(cmd,dict) and cmd.get('op')=='permit':
                            raise ValueError('固定世界许可重放需要逐次发送记录，禁止仅按首次下发重跑')
                        if saved['sent_ms'] is not None and (milliseconds(saved['sent_ms'])%50 or
                                saved['sent_ms']<item['trigger_ms'] or saved['command']!=event['actions'][action]['command']):
                            raise ValueError('固定世界动作或时刻与原记录不符')
        self.order=order(self.parents,lambda deps:sorted(deps))
        self.weather_event=None
        self.active=[]
        self.done={}
        self.completed_count={}
        self.count={k:0 for k in self.events}
        self.latched=set()
        self.since={}
        self.history={}
        self.clearances={}
        self.last=None

    def evaluate(self,c,key,occurrence):
        op=c['type']
        flag=False
        if 'clearance' in c:
            from .q18_timing import clearance_tick
            clock=clearance_tick(self.clearances.get(key),self.ms,self.dispatch_ms,self.actors,c)
            self.clearances[key]=clock
            return clock['trigger_ms']==self.ms
        if op in ('all','any'):
            # Advance all clocks even when a sibling short-circuits the logical result.
            values=[self.evaluate(child,key+(i,),occurrence) for i,child in enumerate(c['items'])]
            flag=(all if op=='all' else any)(values)
        elif op=='time':
            flag=self.ms>=c['ms']
        elif op=='manual':
            flag=key[0] in self.manual
        elif op=='complete':
            # Consume one confirmed completion per downstream occurrence.
            flag=self.completed_count.get(c['event'],0)>=occurrence
        else:
            ident=c.get('actor','ego')
            actor,old=self.actors.get(ident),self.history.get(ident)
            if actor is not None:
                p=point(actor)
                prev=point(old) if old else None
                pts=target(c,self.elements)
                if op=='line' and prev is not None:
                    flag=any(crosses(prev,p,a,b) for a,b in zip(pts,pts[1:]))
                elif op=='region':
                    now=inside(p,pts)
                    flag=now if c['edge']=='inside' else (prev is not None and inside(prev,pts)!=now
                                                       and now==(c['edge']=='enter'))
                elif op in ('speed','state','distance'):
                    value=dist(p,pts[0]) if op=='distance' else abs(actor['speed'])
                    flag=value>=c['value'] if c.get('compare','le')=='ge' else value<=c['value']
                    if op=='distance' and c.get('approaching'):
                        flag=flag and prev is not None and value<dist(prev,pts[0])
        if not flag:
            self.since.pop(key,None)
            return False
        return self.ms-self.since.setdefault(key,self.ms)>=c.get('hold_ms',0)

    def trigger(self,key,event,original):
        self.count[key]+=1
        xy=point(self.actors['ego'])
        record=dict(event=key,occurrence=self.count[key],trigger_ms=self.ms,xy=xy,
                    time_drift_ms=None,position_drift_m=None,actions={})
        if original:
            record.update(time_drift_ms=self.ms-original['trigger_ms'],position_drift_m=dist(xy,original['xy']))
        for k in self.sequence[key]:
            record['actions'][k]=dict(command=event['actions'][k]['command'],status='waiting',
                requested_ms=None,sent_ms=None,effective_ms=None,observed_ms=None,completed_ms=None,error=None,
                waiting_for=None)
        self.active.append(record)
        return record

    def advance(self,record,dispatch,feedback,permit):
        name,n=record['event'],record['occurrence']
        event=self.events[name]
        states=record['actions']
        for key,r in states.items():
            if r['status'] in ('done','blocked','failed'):
                continue
            uid=(name,n,key)
            action=event['actions'][key]
            permission=isinstance(r['command'],dict) and r['command'].get('op')=='permit'
            if r['status']=='waiting':
                after=action.get('after',[])
                wait=action.get('wait',[])
                if self.fixed:
                    saved=self.baseline[name][n-1]['actions'][key]
                    due=saved['sent_ms']
                    if due is None:
                        r.update(status='blocked',error='原记录未下发')
                        continue
                else:
                    if any(states[p]['status'] in ('failed','blocked') for p in after+wait):
                        r.update(status='blocked',error='前置动作失败或未确认完成')
                        continue
                    if any(states[p]['status']=='done' and states[p]['sent_ms'] is None for p in after):
                        r.update(status='blocked',error='前置动作未发送')
                        continue
                    pending=[p for p in after if states[p]['sent_ms'] is None]+[
                        p for p in wait if states[p]['completed_ms'] is None]
                    if pending:
                        r['waiting_for']='尚未确认前置动作 '+', '.join(pending)
                        continue
                    due=max([record['trigger_ms']+event.get('delay_ms',0)]+
                            [states[p]['sent_ms'] for p in after]+
                            [states[p]['completed_ms'] for p in wait])+action.get('delay_ms',0)
                r.update(requested_ms=due,waiting_for=None)
                if self.ms<due:
                    continue
                r.update(sent_ms=self.ms,status='sent')
            if permission:
                stop='until' in action and self.evaluate(action['until'],uid,n)
                if stop and not r.get('send_count'):
                    r['sent_ms']=None
                    reply=dict(completed_ms=self.ms)
                else:
                    timeout='timeout_ms' in action and self.ms-r['sent_ms']>=action['timeout_ms']
                    reply=permit(uid,r['command'],r,stop,timeout)
            elif r['sent_ms']==self.ms:
                reply=dispatch(uid,r['command'])
            else:
                reply=feedback.get(uid,{})
            if reply.get('error'):
                r.update(status='failed',error=reply['error'],waiting_for=None)
                continue
            for field in ('effective_ms','observed_ms','completed_ms'):
                v=reply.get(field)
                if v is not None and r[field] is None:
                    if type(v) is not int or not (r['sent_ms'] if r['sent_ms'] is not None else self.ms)<=v<=self.ms:
                        raise ValueError('动作回执时刻超出有效范围')
                    if permission or field!='completed_ms' or 'until' not in action:
                        r[field]=v
            if not permission and 'until' in action and self.evaluate(action['until'],uid,n):
                r['completed_ms']=self.ms
            if r['completed_ms'] is not None:
                r.update(status='done',waiting_for=None)
            elif 'timeout_ms' in action and self.ms-r['sent_ms']>=action['timeout_ms']:
                r.update(status='failed',error='等待结果超时，未确认完成',waiting_for=None)
            else:
                r['waiting_for']='未确认指定结果' if 'until' in action else '缺少完成反馈'
        if all(r['status']=='done' for r in states.values()):
            self.done[name]=max(r['completed_ms'] for r in states.values())
            self.completed_count[name]=self.completed_count.get(name,0)+1
        return all(r['status'] in ('blocked','failed','done') for r in states.values())

    def step(self,ms,actors,dispatch,manual=(),feedback=None,permit=None,dispatch_ms=None):
        if type(ms) is not int or ms!=(self.last+50 if self.last is not None else 0):
            raise ValueError('事件仿真时钟必须从零开始连续步进')
        self.ms=self.last=ms
        self.dispatch_ms=dispatch_ms
        self.actors,self.manual=actors,set(manual)
        changes=[]
        for key in self.order:
            event=self.events[key]
            idx=self.count[key]
            records=self.baseline.get(key,[])
            orig=records[idx] if idx<len(records) else None
            flag=self.evaluate(event['condition'],(key,),idx+1)
            if not flag or (key in self.manual and has_manual(event['condition'])) or event['condition']['type']=='complete':
                self.latched.discard(key)
            if self.fixed:
                fire=orig and ms==orig['trigger_ms']
            else:
                fire=(flag and key not in self.latched and idx<event.get('limit',1) and
                      all(k in self.done for k in event.get('requires',[])))
            if fire:
                self.latched.add(key)
                self.trigger(key,event,orig)
            for record in list(self.active):
                if record['event']!=key:
                    continue
                terminal=self.advance(record,dispatch,feedback or {},permit)
                changes.append(record)
                if terminal:
                    self.active.remove(record)
        self.history={k:dict(v) for k,v in actors.items()}
        from copy import deepcopy
        return deepcopy(changes)
