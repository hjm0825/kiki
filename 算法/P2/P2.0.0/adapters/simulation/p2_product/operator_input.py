"""Explicit engineering-only commands. No scripted approval or direct actuation."""
from collections import deque
from copy import deepcopy
import re
import time
from .scenarios import header, STEP

PROFILE='S-operator-v1'
ROUTE=('reroute_accept','reroute_reject')
HUMAN=(*ROUTE,'confirm','reset')


def configure(case):
    """Preserve the Q28 source and reserve a separate non-acceptance identity."""
    q=case['clause']
    params=case['condition']['params']
    label, display=case['label'],case['display_id']
    if q=='Q26.4' and params['user_reply']=='同意' and params['recheck'] is True:
        from .cases.reroute import configure as reachable, COMPACT
        reachable(case,COMPACT)
        actions=ROUTE
    elif q=='Q27.5' and params['stream'] in ('定位','感知') and params['duration_s']==5 and not params['until_manual']:
        actions=('confirm',)
    elif q=='Q27.8' and params['simulated_event']=='实体急停' and params['action']=='人工复位':
        actions=('reset',)
    else:
        raise ValueError('人工处置仅开放可达改路、五秒定位或感知中断、模拟实体急停复位')
    case.update(operator_actions=list(actions),supplement=PROFILE,layer='新增',source='P2-engineering',
                label='人工处置演练 · '+label,display_id=display+'-'+PROFILE)


def check_action(action, payload):
    if not isinstance(payload,dict):return False
    if action in ROUTE:
        return (set(payload)=={'candidate_id','revision'} and isinstance(payload['candidate_id'],str)
                and re.fullmatch('[0-9a-f]{32}',payload['candidate_id']) is not None
                and type(payload['revision']) is int and payload['revision']>0)
    if action in ('confirm','reset'):
        return (set(payload)=={'fault_id'} and isinstance(payload['fault_id'],str)
                and re.fullmatch('[A-Za-z0-9_.:/-]{1,160}',payload['fault_id']) is not None)
    return payload=={}


def _route(request,ms,context,recovery,scene):
    # Bind to the last actual NAV output, never to an operator-supplied ticket.
    prior=recovery.out or {}
    ticket=prior.get('pending') or {}
    active=prior.get('active') or []
    payload=request['payload']
    if (scene.get('reroute') or not recovery.selected or
            not any(b['id']==recovery.selected for b in active) or
            recovery.last!=ms-STEP or recovery.source!=ms or
            prior.get('status')!='awaiting_approval' or prior.get('locked') is not False or
            not ticket or ticket!=recovery.first_ticket or
            ticket.get('digest')!=payload['candidate_id'] or
            (prior.get('candidate') or {}).get('digest')!=ticket['digest'] or
            ticket.get('context')!=dict(context,route=context['route']+1,segment=1) or
            payload['revision']!=ticket['context']['route'] or
            ticket['from_route']!=context['route'] or ticket['expires_ns']<=ms*1_000_000):
        return '当前候选已变化、过期或仍有独立停因'
    op='authorize' if request['action']=='reroute_accept' else 'reject'
    cmd=recovery._event(ms,'operator/'+request['request_id'],op,ticket=ticket,actor='S.operator')
    if not cmd:return '本次授权请求已处理'
    recovery.command=deepcopy(cmd)
    scene['reroute']=cmd
    return ''


def outage_key(task, row):
    return f"{task}/input/{row['channel']}/{row['since_ms']}"


def eligibility(ms,context,decision,control,speed):
    """Presentation eligibility. The C++ execution layer rechecks the next tick."""
    p=decision['permission']
    product=decision.get('product') or {}
    ack=control.get('receipt') or {}
    h=ack.get('header') or {}
    guard=product.get('guard') or {}
    rules=product.get('ld') or {}
    held=(p['phase']=='held' and p['move'] is False and p['context']==context
          and ack.get('accepted') is True and ack.get('stopped') is True and ack.get('grant')==p['grant']
          and h.get('instance')==context['task'] and h.get('context')==context and h.get('stamp_ms')==ms
          and h.get('source')=='c1' and h.get('expires_ms',-1)>ms and abs(speed)<=.005
          and control.get('throttle')==0 and control.get('brake',0)>0
          and guard.get('valid') is True and guard.get('stop') is False
          and rules.get('valid') is True and rules.get('stop') is False)
    locks=product.get('interlocks') or []
    if locks:
        x=max(locks,key=lambda item:item['level'])
        ready=(held and len(locks)==1 and x['level']==4 and x.get('cleared') is True
               and x.get('source')=='execution_monitor' and x.get('section')==context['ego']
               and not product.get('outage') and decision.get('pauses')==['execution_monitor:emergency'])
        return dict(x,source_ms=ms,clearable=ready,state='cleared_held' if x['cleared'] else 'latched')
    row=product.get('outage') or {}
    if row.get('locked') is True and not row.get('released'):
        restored=row.get('restored_ms')
        ready=(held and type(restored) is int and ms-restored>=500 and
               decision.get('pauses')==['supervisor:input_loss'])
        return dict(id=outage_key(context['task'],row),level=3,source=row['channel'],source_ms=ms,
                    since_ns=row['since_ms']*1_000_000,restored_ms=restored,
                    reason='source_restored_locked' if restored is not None else 'input_lost',
                    impact='运动授权已撤销，任务保持暂停',remedy='核实来源恢复、停稳及独立停因，再确认恢复',
                    clear_when='当前来源连续恢复 0.5 s，任务和 C1 已确认停稳',
                    clearable=ready,state='latched')
    return None


class Operator:
    """A single current SDK execution. Only a matching C1 receipt closes the request."""
    def __init__(self,case,token):
        self.actions=tuple(case.get('operator_actions',()))
        if self.actions and case.get('supplement')!=PROFILE:
            raise ValueError('人工处置不属于本次工程任务')
        self.token=token
        self.last_fault=None
        # One entry per completed SDK tick, even when there is no eligible action.
        # A later clearance must never retroactively qualify a previous image.
        self.views=deque(maxlen=500//STEP)
        self.release=None
        self.reset_done=False

    def stage(self,commands,ms,context,frame,trigger,scene,stationary):
        if 'reset' in self.actions and not self.reset_done:
            self._button(ms,context,frame,trigger,scene,stationary)
        req=commands.current
        if not req or req['action'] not in HUMAN:return
        action=req['action']
        checked=time.monotonic_ns()
        arrival=getattr(commands,'arrival',None) or {}
        if (action not in self.actions or req['run_id']!=context['task'] or self.token!=req['run_id']
                or req['ego']!=context['ego'] or not check_action(action,req['payload'])):
            problem='此工程条件未开放相应操作或运行身份不符'
        elif (not self._eligible_view(req,ms,context,checked) or
              not self._arrived(req,arrival,checked)):
            problem='操作画面已过期、上下文变化或当时未获处置资格'
        elif action in ROUTE:
            problem=_route(req,ms,context,trigger.recovery,scene)
        else:
            fault=self.last_fault or {}
            if (scene.get('operation_request') or fault.get('source_ms')!=ms-STEP or
                    fault.get('clearable') is not True or fault.get('id')!=req['payload']['fault_id'] or
                    fault.get('level')!=(3 if action=='confirm' else 4)):
                problem='停稳、解除条件、故障等级或本次编号不符'
            else:
                item=dict(id=req['request_id'],session=fault['id'],action=action,choice='',
                          header=header(context,'operator',ms,ms//STEP+1))
                scene['operation_request']=item
                frame['execution_input']=deepcopy(item)
                problem=''
        if problem:
            commands.answer(req,ms,'rejected',problem)
            commands.current=None
        else:
            frame['operator_clock']=dict(arrival,at_ms=req['at_ms'],sdk_ms=ms,checked_ns=checked,
                                         frame_ns=next(w for tick,w,_,_ in self.views if tick==req['at_ms']))

    def _arrived(self,req,arrival,checked):
        submitted,received=arrival.get('submitted_ns'),arrival.get('received_ns')
        return (arrival.get('request_id')==req['request_id'] and
                type(submitted) is int and type(received) is int and
                any(t==req['at_ms'] and wall<=submitted<=received<=checked<=wall+500_000_000
                    for t,wall,_,_ in self.views))

    def remember(self,frame):
        if not self.actions:return
        ms=frame['sim_ms']
        p=frame['p2']
        product=p['product']
        choices={}
        f=product.get('fault') or {}
        r=product.get('reroute') or {}
        for action in self.actions:
            if action in ROUTE:
                ticket=r.get('pending') or {}
                if (r.get('state')=='pending' and r.get('source_ms')==ms and
                        ticket.get('digest')==r.get('candidate_id') and
                        ticket.get('context')==dict(p['context'],route=p['context']['route']+1,segment=1)
                        and ticket.get('expires_ns',0)>ms*1_000_000):
                    choices[action]=dict(candidate_id=r['candidate_id'],revision=r['revision'])
            elif (f==self.last_fault and f.get('source_ms')==ms and f.get('clearable') is True
                  and f.get('level')==(3 if action=='confirm' else 4)):
                choices[action]=dict(fault_id=f['id'])
        self.views.append((ms,frame['resources']['wall_ns'],dict(p['context']),choices))

    def _eligible_view(self,req,ms,context,now):
        at=req.get('at_ms')
        if type(at) is not int or not STEP<=ms-at<=500 or (ms-at)%STEP:return False
        # Require uninterrupted eligibility through the last completed sample.
        expected=ms-STEP
        for tick,wall,ctx,choices in reversed(self.views):
            if (tick!=expected or ctx!=context or not 0<=now-wall<=500_000_000 or
                    choices.get(req['action'])!=req['payload']):return False
            if tick==at:return True
            expected-=STEP
        return False

    def _button(self,ms,context,frame,trigger,scene,stationary):
        # A momentary simulated input, separate from the manual reset. No
        # statement about a real device. Press and release stay in the trace.
        incident=trigger.incidents
        source=incident.sent.get('emergency')
        if not source:return
        if (self.release is None and 'emergency' in incident.completed and
                type(stationary) is int and stationary>=2000 and frame['speed']==0.
                and not scene.get('operation_request')):
            self.release=ms
        item=dict(header=header(context,'simulated_button',ms,ms//STEP+1),
                  session=source['id'],pressed=self.release is None)
        scene['simulated_button']=item
        frame['simulated_button']=dict(item,source_ms=ms,pressed_ms=source['source_ms'],released_ms=self.release)

    def expose(self,frame,decision,control):
        if not self.actions:return
        ms=frame['sim_ms']
        reply=(decision.get('product') or {}).get('operation_reply') or {}
        if reply.get('action')=='reset' and reply.get('accepted') is True:self.reset_done=True
        out=frame['p2']['product']
        out['operator_actions']=list(self.actions)
        fault=eligibility(ms,frame['p2']['context'],decision,control,frame['speed'])
        if fault and fault['level']>=(out.get('fault') or {}).get('level',0):out['fault']=fault
        self.last_fault=fault


def response(body,ms,decision,control,confirmed):
    action=body['action'];p=decision['permission']; raw=decision.get('product') or {}
    receipt=control.get('receipt') or {}
    h=receipt.get('header') or {}
    if (not confirmed or receipt.get('accepted') is not True or receipt.get('grant')!=p['grant']
            or h.get('stamp_ms')!=ms or h.get('context')!=p['context'] or h.get('source')!='c1' or h.get('instance')!=body['run_id'] or
            h.get('sequence')!=ms//STEP+1 or h.get('expires_ms',-1)<=ms or
            p['context']['task']!=body['run_id'] or p['context']['ego']!=body['ego']):
        return 'rejected','未取得同一次任务的有效 C1 回执'
    if action in ROUTE:
        rr=raw.get('reroute') or {};ack=rr.get('ack') or {}
        expected='authorize' if action=='reroute_accept' else 'reject'
        valid=(ack.get('id','').endswith('/operator/'+body['request_id']) and
               ack.get('op')==expected and ack.get('source_ms')==ms)
        if not valid:return 'rejected','请求与 NAV 改路回执不匹配'
        if ack.get('status')!='applied':return 'rejected',ack.get('reason') or 'NAV 未批准本次操作'
        if expected=='authorize':
            if not (rr.get('changed') is True and p['phase']=='preparing' and not p['move'] and
                    p['context']['route']==body['payload']['revision'] and
                    (decision.get('summary') or {}).get('digest')==body['payload']['candidate_id']
                    and receipt.get('stopped') is True):
                return 'rejected','新路线或停稳交接回执不完整'
            return 'applied','已提交本次路线，C1 停稳交接，待新授权'
        if rr.get('pending') or rr.get('changed') or ack.get('reason')!='operator_rejected_route':
            return 'rejected','未证实保留原路线并撤销候选'
        return 'applied','候选已撤销，保留原路线'
    reply=raw.get('operation_reply') or {}
    if not (reply.get('id')==body['request_id'] and reply.get('session')==body['payload']['fault_id']
            and reply.get('action')==action and reply.get('source_ms')==ms):
        return 'rejected','未取得相同故障的执行回执'
    if reply.get('accepted') is not True:
        return 'rejected',reply.get('reason') or '任务重新评估未通过'
    traj=decision.get('trajectory') or {}
    if not (p.get('move') is True and p['phase']=='running' and traj.get('grant')==p['grant']
            and traj.get('points') and (traj.get('header') or {}).get('stamp_ms')==ms
            and (traj.get('header') or {}).get('context')==p['context']
            and decision.get('validation',{}).get('ok') is True and reply.get('relocalized') is True
            and not raw.get('interlocks') and not decision.get('pauses')):
        return 'rejected','没有通过轨迹及执行权核验'
    return 'applied','已复核任务、当前轨迹和 C1 授权'
