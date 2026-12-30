"""Q26 simulator-side stimuli and receipt journal. Only actual NAV can create a closure."""
from copy import deepcopy
from adapter.editable_world import object_id
from formal import digest,require
from formal_blockage import WALL


REACHABLE='Q26-reachable-v1'
COMPACT='Q26-reachable-v2-tail'
APPROVED_BAN='Q26-approved-v3-ban'
TAIL=(COMPACT,APPROVED_BAN)


def configure(case,supplement):
    """Separate engineering fixture for requests that cannot occur past the fork.

    Never replace the original Q28 condition, map, sensor, timeouts or frozen
    input document. The actual experiment and its source have distinct hashes.
    """
    from math import atan2,hypot
    # A rejected search on the original post-fork geometry does not exercise
    # a failed commit. Only this independent fixture may offer that challenge.
    commit_probe=(supplement in TAIL and case['clause']=='Q26.9' and
                  case['slot'] in (3814,3815,3816) and
                  case['condition']['params'].get('fault')=='候选提交失败')
    standard=(supplement in (REACHABLE,COMPACT) and case['clause'] in ('Q26.4','Q26.5','Q26.6','Q26.7'))
    require(case['category']=='S08' and (standard or commit_probe) and
            case['condition']['params']['block_location']=='分岔口之后',
            '未登记的独立改路专项')
    original=case['objects']
    require(len(original)==1 and original[0]['at_ms']==0 and original[0]['command']==WALL and
            case['inputs']['barriers']==original,'主通道原始障碍发生变化')
    roads={e['source_id']:e for e in case['graph']['edges']}
    main=roads['pilot_a_in']
    require([(v['x'],v['y']) for v in (main['center'][0],main['center'][-1])]==
            [(192.,510.),(201.,510.)] and main['left']==main['right']==3. and
            not main['borrow_left'] and not main['borrow_right'] and
            main['from']==roads['pilot_b0']['from']==roads['pilot_c0']['from'],
            '入口道路的有向拓扑、宽度或借道权限不匹配')
    # The slanted barrier lies wholly inside A after the split. It blocks A's
    # centreline. The legal B curve is independently checked by its swept body.
    # No ego pose, no local blockage, no candidate or authorization is injected.
    x0,y0,x1,y1=193.8,507.2,199.6,510.8
    fixture=deepcopy(original)
    fixture[0]['command'].update(x=(x0+x1)/2.,y=(y0+y1)/2.,
             yaw=atan2(y1-y0,x1-x0),length=hypot(x1-x0,y1-y0),width=.35)
    if supplement in TAIL:
        # Preserve the original full-width wall. A second post on A intrudes
        # into the straight T100 protective margin, not its physical body.
        # With the wall downstream the decision to stop is still LP's alone.
        x0,y0,x1,y1=194.72,507.05,195.32,509.13
        fixture[0]['command'].update(x=(x0+x1)/2.,y=(y0+y1)/2.,yaw=0.,
                                     length=x1-x0,width=y1-y0)
        fixture[0]['command']['id']=27
        fixture[0]['event']='q26_flank'
        fixture.insert(0,deepcopy(original[0]))
    profile=dict(stimulus='right_post_and_barrier' if supplement in TAIL else 'oblique_barrier',edge='pilot_a_in',fork_x_m=192.,
                 reference_sha256=digest(original),fixture_sha256=digest(fixture),
                 endpoints_m=[[x0,y0],[x1,y1]],original_slot=case['slot'])
    if supplement==APPROVED_BAN:
        profile.update(commit_rule='authorize_with_new_candidate_edge_ban',branch_edges=['pilot_b3','pilot_c3'],
                       request_after_registered_ms=50,decision_after_request_ms=50)
    case.update(objects=fixture,reroute_profile=profile,supplement=supplement,layer='新增',
                source='P2-'+supplement,display_id=case['display_id']+'-'+supplement,
                label=case['label']+' '+supplement)


def _stale(ticket,field):
    """Corrupt one selector only. Expiry and replay instead retain the exact issued ticket."""
    out=deepcopy(ticket)
    change={'任务阶段':'stage','基础地图':'map','业务配置':'scene'}
    if field in change:
        k=change[field]
        out['context'][k]+=1
    elif field=='原路线':
        out['from_route']+=1
    elif field=='请求编号':
        out['request']+='-stale'
    elif field=='候选摘要':
        s=out['digest']
        out['digest']=('0' if s[0]!='0' else '1')+s[1:]
    else:
        require(field in ('授权过期','重复授权'),'授权变化字段未知')
    return out


class Reroute:
    """Selected S scenes retain their original geometry. The removal clock comes from NAV,
    not a position-only fallback and never from wall-clock time in the host."""
    def __init__(self,case,epoch):
        self.case=case
        self.c=case['clause']
        self.p=case['condition']['params']
        self.epoch=epoch
        manual=bool(case.get('operator_actions'))
        self.edge='pilot_a_in' if manual or case.get('supplement') in (REACHABLE,*TAIL) else 'pilot_a'
        self.flank=case['objects'][1]['command'] if manual or case.get('supplement') in TAIL else None
        self.primary=self.flank or WALL
        self.other_before={}
        self.other_retained=False
        self.other_lost=False
        self.operator_clear_ms=None
        self.sensor_clear=False
        self.trace=[]
        self.sent={}
        self.pending={}
        self.first_ticket=None
        self.request_confirmed=False
        self.since=self.removed=self.disappeared=self.registered=self.selected=None
        self.last=None
        self.changed=None
        self.status=None
        self.command=None
        self.source=None
        self.out=None
        self.frozen=None
        self.saw_before=False
        self.conflicts=[]
        self.first_hold=None
        self.blocked_action=None

    def physical(self,ms):
        """Return due actions for the S world and its independent receiver."""
        delay=self.p.get('clear_after_ms')
        if self.removed is not None or self.blocked_action is not None: return []
        if self.c=='Q26.2':
            if self.since is None or delay is None or self.since+delay!=ms: return []
        elif self.c=='Q26.7':
            if self.registered is None or self.p['situation']=='障碍仍在': return []
            # Removing the sole obstacle would turn this challenge into 3784.
            if self.p['situation']=='其他封路仍有效' and not self.other_before: return []
            if self.p['situation']=='原路恢复后旧授权到达' and not self.request_confirmed: return []
        else:
            return []
        self.blocked_action=ms
        commands=[dict(op='remove',id=WALL['id'])]
        if self.flank:
            commands.append(dict(op='remove',id=self.flank['id']))
        if self.p.get('situation')=='出现行人':
            commands.append(dict(op='add',id=29,kind='pedestrian',length=.5,width=.5,height=1.7,
                                 x=WALL['x'],y=WALL['y'],yaw=0.,speed=0.,route=[[WALL['x'],WALL['y']]]))
        return [dict(command=cmd,at_ms=ms,scene_epoch=self.epoch,target_created_ms=0,
                     event=('q26_clear' if i==0 else
                            'q26_flank_clear' if cmd['op']=='remove' else 'q26_after_clear'))
                for i,cmd in enumerate(commands)]

    def world(self,ms,packet):
        cleared=set()
        for reply in packet['results']:
            if reply['event'] not in ('q26_clear','q26_flank_clear','q26_after_clear'): continue
            self.trace.append(dict(ms=ms,kind='physical',reply=deepcopy(reply)))
            if reply['event']!='q26_after_clear' and reply['effective_ms']==ms and not reply['error']:
                if self.c=='Q26.7':
                    target=WALL if reply['event']=='q26_clear' else self.flank
                    require(target and self.blocked_action==ms and reply.get('scene_epoch')==self.epoch and
                            reply.get('command')==dict(op='remove',id=target['id']) and
                            reply['event'] not in cleared,'清障回执与本次动作、目标或场景不符')
                cleared.add(reply['event'])
        required={'q26_clear','q26_flank_clear'} if self.flank else {'q26_clear'}
        if required<=cleared:
            removed={object_id(WALL),object_id(self.primary)}
            require(all(o['id'] not in removed for o in packet['entities']),'清障动作和实体不一致')
            self.removed=ms
        packet['s08']=dict(timer_start_ms=self.since,removed_ms=self.removed,registered_ms=self.registered,
                           prior_nav_state_ms=self.last)

    def _event(self,ms,name,op,*,value='',ticket=None,recheck=True,forbidden=None,actor='S.Q26.scenario'):
        if name in self.sent: return {}
        uid=f"{self.case['display_id']}/{name}"
        cmd=dict(source_ms=ms,id=uid,op=op,actor=actor,
                 closure_id=self.selected or '',value=value,recheck=recheck,
                 forbidden=[f'pilot_{side}3' for side in ('b','c') if self.p.get('route_'+side)=='禁止'])
        if forbidden is not None: cmd['forbidden']=list(forbidden)
        if ticket is not None: cmd['ticket']=deepcopy(ticket)
        self.sent[name]=cmd
        self.pending[uid]=cmd
        self.trace.append(dict(ms=ms,kind='sent',command=deepcopy(cmd)))
        return deepcopy(cmd)

    def _late_blockers(self):
        # An absent NAV readback is not an explicit empty set of active closures.
        reasons=[]
        if self.operator_clear_ms is None:
            reasons.append('late_authorization_clear_ack')
        if self.disappeared is None or not self.sensor_clear:
            reasons.append('late_authorization_sensor')
        state=self.out or {}
        active=state.get('active')
        if (not isinstance(active,list) or any(not x.get('id') or x['id']==self.selected for x in active)
                or 'pending' not in state or state['pending'] is not None
                or state.get('route')!=self.first_ticket['from_route'] or state.get('locked') is not False):
            reasons.append('late_authorization_route')
        return reasons

    def _approved_ban(self,ms,observed,frame):
        """Offer authorization only for the actual, still-live alternative on the next tick."""
        if 'decision' in self.sent or self.registered is None: return {}
        if 'request' not in self.sent:
            if ms==self.registered+50:
                return self._event(ms,'request','request')
            return {}
        cmd=self.sent['request']
        ticket=self.first_ticket
        state=self.out or {}
        ack=state.get('ack') or {}
        proof=ack.get('evidence') or {}
        candidate=state.get('candidate') or {}
        header=observed.get('header') or {}
        context=header.get('context') or {}
        receipt=frame.get('execution_receipt') or {}
        prior=receipt.get('header') or {}
        current=context.get('route')
        active=state.get('active')
        if not (ms==cmd['source_ms']+50 and self.last==ms-50 and ticket and not self.pending and
                cmd['closure_id']==self.selected and cmd['forbidden']==[] and
                ack.get('id')==cmd['id'] and ack.get('op')=='request' and
                ack.get('source_ms')==ms-50 and ack.get('status')=='applied' and
                ack.get('reason')=='awaiting_user_approval' and state.get('status')=='awaiting_approval' and
                state.get('pending')==ticket and state.get('changed') is False and state.get('locked') is False and
                state.get('commit') and proof.get('commit')==state['commit'] and
                type(current) is int and current==proof.get('route')==state.get('route')==ticket.get('from_route') and
                ticket.get('context')==dict(context,route=current+1,segment=1) and
                ticket.get('request')==cmd['id']+'/1' and
                type(ticket.get('expires_ns')) is int and ticket['expires_ns']==(ms-50+10000)*1000000 and
                ticket.get('digest') and ticket['digest']==candidate.get('digest') and
                active and proof.get('active')==active and any(
                    x.get('id')==self.selected and x.get('edge')==self.edge and
                    str(x.get('evidence'))==str(object_id(self.primary)) for x in active) and
                receipt.get('accepted') is True and receipt.get('stopped') is True and
                prior.get('source')=='c1' and prior.get('stamp_ms')==ms-50 and
                prior.get('context')==context and prior.get('expires_ms',0)>ms and abs(frame['speed'])<=.005 and
                observed.get('complete') is True and header.get('source')=='perception' and
                header.get('stamp_ms')==ms and header.get('expires_ms',0)>ms and
                any(str(x.get('id'))==str(object_id(self.primary)) for x in observed.get('objects',()))):
            return {}
        # The command adds a new legal constraint on the proposed branch only.
        # It cannot select the route, claim an approval or supply the commit result.
        for branch in ('b','c'):
            via=[f'pilot_{branch}{i}' for i in range(7)]
            if candidate.get('edges')==['pilot_in',*via,'pilot_out']:
                return self._event(ms,'decision','authorize',value=self.p['fault'],
                                   ticket=ticket,forbidden=[via[3]])
        return {}

    def _next(self,ms,observed,frame):
        c,p=self.c,self.p
        if c=='Q26.8':
            if p['freeze_clock']:
                if self.since is None or ms<self.since+500: return {}
            elif ms<1000: return {}
            return self._event(ms,'wait','wait',value=p['wait_reason'])
        if not self.selected: return {}
        if c=='Q26.6': return self._event(ms,'transition','transition',value=p['transition'])
        if self.case.get('supplement')==APPROVED_BAN: return self._approved_ban(ms,observed,frame)
        if c=='Q26.9': return self._event(ms,'fault','fault',value=p['fault'])
        if c=='Q26.7' and (p['situation']!='原路恢复后旧授权到达' or self.first_ticket):
            if p['situation']!='障碍仍在' and self.removed is None: return {}
            if 'clear' not in self.sent:
                return self._event(ms,'clear','clear',value=p['situation'])
            if p['situation']=='原路恢复后旧授权到达' and not self._late_blockers():
                return self._event(ms,'late','authorize',value='迟到授权',ticket=self.first_ticket)
            return {}
        if 'request' not in self.sent:
            return self._event(ms,'request','request')
        if not self.first_ticket or self.case.get('operator_actions'): return {}
        if c=='Q26.4':
            action=p['user_reply']
            if action=='始终不操作': return {}
            op={'暂不处理':'defer','拒绝':'reject','同意':'authorize'}[action]
            return self._event(ms,'decision',op,ticket=self.first_ticket,recheck=p['recheck'] is not False)
        if c=='Q26.5':
            field=p['invalidation']
            if field=='授权过期' and ms*1000000<self.first_ticket['expires_ns']: return {}
            if field=='重复授权' and 'decision' in self.sent:
                return self._event(ms,'replay','authorize',value=field,ticket=self.first_ticket)
            return self._event(ms,'decision','authorize',value=field,ticket=_stale(self.first_ticket,field))
        return {}

    def next(self,ms,context,observed,frame):
        require(self.source is None or self.source<ms,'重复调度改路动作')
        require(self.last is None or self.last==ms-50,'改路回读断帧')
        self.source=ms
        if (self.case.get('supplement')==APPROVED_BAN and
                (observed.get('header') or {}).get('context')!=context):
            self.command={}
        else:
            self.command=self._next(ms,observed,frame)
        return deepcopy(self.command)

    def _external(self,ms,label,reason,evidence,status='applied'):
        return dict(id=f"{self.case['display_id']}/receipt/{label}",source_ms=ms,
                    op=self.case['external_ops'][0],status=status,reason=reason,evidence=evidence)

    def _ack(self,ms,record):
        ack=record.get('ack')
        if not ack: return []
        cmd=self.pending.get(ack.get('id'))
        require(cmd and ack['op']==cmd['op'] and type(ack['source_ms']) is int and
                cmd['source_ms']<=ack['source_ms']==ms,'申请、操作或回执时刻不匹配')
        require(ack['status'] in ('applied','rejected','unconfirmed') and
                type(ack['evidence']) is dict and (ack['status']=='unconfirmed' or ack['evidence'])
                and type(ack['reason']) is str and ack['reason'].strip(),'缺少操作事实及独立原因')
        if ack['status']!='unconfirmed': del self.pending[ack['id']]
        self.trace.append(dict(ms=ms,kind='ack',ack=deepcopy(ack)))
        if (self.c=='Q26.7' and cmd['op']=='clear' and cmd['closure_id']==self.selected
                and ack['status']=='applied' and ack['reason']=='cleared_by_operator_recheck_path'):
            active=record.get('active')
            if (isinstance(active,list) and active==ack['evidence'].get('active')
                    and all(x.get('id') and x['id']!=self.selected for x in active)):
                self.operator_clear_ms=ms
        if cmd['op']=='request' and self.c!='Q26.3':
            if (self.p.get('situation')=='原路恢复后旧授权到达' and self.first_ticket
                    and record.get('pending')==self.first_ticket):
                self.request_confirmed=(
                    ack['status']=='applied' and ack['reason']=='awaiting_user_approval'
                    and record.get('status')=='awaiting_approval' and cmd['closure_id']==self.selected
                    and self.first_ticket['request']==cmd['id']+'/1'
                    and self.first_ticket['from_route']==record.get('route')==ack['evidence'].get('route'))
            # Silence is an input condition, never an operator authorization.
            # Only record NAV's actual request receipt with the live ticket.
            if not (self.c=='Q26.4' and self.p['user_reply']=='始终不操作' and
                    ack['status']=='applied' and ack['reason']=='awaiting_user_approval' and
                    record.get('status')=='awaiting_approval' and self.first_ticket and
                    record.get('pending')==self.first_ticket):
                return []
        if self.c=='Q26.7' and self.p['situation']=='原路恢复后旧授权到达' and cmd['op']!='authorize':
            return []
        if self.c=='Q26.5' and self.p['invalidation']=='重复授权' and cmd['id']==self.sent['decision']['id']:
            return []
        return [self._external(ms,ack['id']+'/'+str(ms),ack['reason'],
                    dict(command=deepcopy(cmd),response=deepcopy(ack),state=deepcopy(record)),ack['status'])]

    def _track_other(self,ms,context,active):
        """Use NAV's complete closure records. Physical objects are not closures."""
        current={}
        for item in active:
            key=item.get('id')
            at=item.get('detected_ns')
            if (not isinstance(key,str) or not key or key in current or item.get('map')!=context['map'] or
                    not item.get('edge') or not item.get('reason') or not item.get('evidence') or
                    type(at) is not int or not 0<=at<=ms*1000000 or
                    any(type(item.get(k)) not in (int,float) for k in ('begin','end')) or
                    not 0.<=item['begin']<item['end']<=1.):
                current={}
                break
            current[key]=item
        if 'clear' not in self.sent:
            target=current.pop(self.selected,None)
            self.other_before={}
            if target and all(any(x[k]!=target[k] for k in ('edge','begin','end','evidence'))
                              for x in current.values()):
                self.other_before=deepcopy(current)
        else:
            # An ID that was dropped, changed in place, or later recreated
            # is not continuous evidence of the previous live closure.
            confirmed=self.operator_clear_ms is not None
            if (not self.other_before or (confirmed and self.selected in current) or
                    any(current.get(k)!=item for k,item in self.other_before.items())):
                self.other_lost=True
            self.other_retained=confirmed and not self.other_lost

    def observe(self,ms,context,observed,frame,decision):
        require(self.source==ms and self.last!=ms,'未调度的改路回执或回读重复')
        self.last=ms
        product=decision.get('product') or {}
        record=deepcopy(product.get('reroute') or {})
        self.out=record
        event=[]
        header=observed.get('header') or {}
        fresh=(observed.get('complete') is True and header.get('source')=='perception' and
               header.get('context')==context and 0<=header.get('stamp_ms',-1)<=ms<header.get('expires_ms',-1))
        actual=observed.get('objects',[])
        primary=str(object_id(self.primary))
        visible=any(str(x['id'])==primary for x in actual)
        if fresh and visible and self.removed is None: self.saw_before=True
        self.sensor_clear=(self.removed is not None and self.saw_before and fresh and
                           header['stamp_ms']>=self.removed and not visible)
        if self.c=='Q26.7' and self.sensor_clear:
            self.sensor_clear=(isinstance(observed.get('objects'),list) and
                               not any(str(o['id'])==str(object_id(WALL)) for o in actual))
        if self.sensor_clear and self.disappeared is None:
            self.disappeared=ms
            self.trace.append(dict(ms=ms,kind='observed_missing',stamp_ms=header['stamp_ms']))
        since=product.get('blocked_since_ns')
        if since is not None:
            require(type(since) is int and 0<=since<=ms*1000000 and since%50000000==0,
                    '封路计时非实际仿真步')
            since//=1000000
        if self.removed is None and self.registered is None and self.since!=since:
            self.trace.append(dict(ms=ms,kind='timer_changed',before=self.since,after=since))
            self.since=since
        active=record.get('active',[])
        if self.registered is None:
            for item in active:
                if item.get('edge')!=self.edge: continue
                if ((self.case.get('supplement') or self.p.get('situation')=='其他封路仍有效')
                        and str(item.get('evidence'))!=primary): continue
                require(item.get('id') and item.get('map',context['map'])==context['map'] and
                        0.<=item['begin']<item['end']<=1.,'生效封路缺少可追溯范围或地图不符')
                self.registered,self.selected=ms,item['id']
                if self.since is None or ms-self.since<10000:
                    self.conflicts.append(dict(ms=ms,reason='未观察满 10 s 持续阻塞便登记'))
                self.trace.append(dict(ms=ms,kind='registered',record=deepcopy(item),
                                       pose=[frame[k] for k in ('x','y','yaw','speed')]))
                break
        pending=record.get('pending')
        if pending and self.first_ticket is None:
            require({'request','digest','from_route','expires_ns','context'}<=pending.keys() and
                    pending['request'] and pending['digest'],'改路票据身份不全')
            self.first_ticket=deepcopy(pending)
            self.trace.append(dict(ms=ms,kind='ticket',ticket=self.first_ticket))
        state={k:v for k,v in record.items() if k!='ack'}
        if digest(state)!=self.changed and state:
            self.trace.append(dict(ms=ms,kind='state',state=state))
            self.changed=digest(state)
        event.extend(self._ack(ms,record))
        if self.selected and self.p.get('situation')=='其他封路仍有效':
            self._track_other(ms,context,active)
        if self.c in ('Q26.1','Q26.2') and self.status is None:
            local=product.get('lp') or {}
            bypass=self.p.get('local_bypass') and frame['x']>=210 and abs(frame['y']-510.)<=.25
            clear=self.removed is not None and self.disappeared is not None
            if self.registered is not None or clear or (
                    bypass and fresh and local.get('accepted') and self.saw_before):
                self.status=ms
                event.append(self._external(ms,'measured','实际阻塞、绕行或清障回读',
                              dict(lp=local,registered_ms=self.registered,removed_ms=self.removed,
                                   visible_until_clear=self.saw_before,observed_missing_ms=self.disappeared,
                                   source_ms=header.get('stamp_ms'),pose=[frame['x'],frame['y'],frame['yaw']])))
        return event

    def summary(self):
        missing=[]
        if self.c=='Q26.2' and self.p['clear_after_ms'] is not None and self.removed is None:
            missing.append('q26_clear')
        if (self.c in ('Q26.4','Q26.5') or self.p.get('situation')=='原路恢复后旧授权到达') and not self.first_ticket:
            missing.append('pending_authorization')
        if self.p.get('situation')=='其他封路仍有效' and not self.other_retained:
            missing.append('other_active_closure')
        if self.case.get('supplement')==APPROVED_BAN and 'decision' not in self.sent:
            missing.append('live_candidate_for_authorized_recheck')
        if self.c=='Q26.9':
            fault=next((e['ack'] for e in self.trace if e['kind']=='ack' and
                        e['ack']['op']=='fault' and e['ack']['status']!='unconfirmed'),None)
            if (self.p['fault']=='候选提交失败' and fault and
                    fault['reason'] in ('no_candidate_for_commit','candidate_not_proposed')):
                missing.append('candidate_for_commit')
            if self.p['fault']=='多模块重复上报' and fault and fault['reason']=='duplicate_merged':
                # The current RouteReply supplies attempts, not two independent
                # module identities, source stamps, and matching road evidence.
                # Keep that real acknowledgement, without inventing reporters.
                missing.append('independent_blockage_reporters')
        if self.c=='Q26.6' and any(e['kind']=='ack' and e['ack']['op']=='transition' and
                                  e['ack']['reason']=='unsupported_operation' for e in self.trace):
            missing.append('transition_not_applied')
        if self.flank and self.blocked_action is not None and self.removed is None:
            missing.append('q26_partial_clear')
        if (self.p.get('situation')=='原路恢复后旧授权到达' and self.first_ticket
                and 'late' not in self.sent):
            if not self.request_confirmed:
                missing.append('late_authorization_request')
            else:
                missing.extend(self._late_blockers() or ['late_authorization_not_sent'])
        return dict(registered_ms=self.registered,clear_ms=self.removed,sensor_missing_ms=self.disappeared,
                    timer_start_ms=self.since,selected=self.selected,missing=missing,
                    conflicts=deepcopy(self.conflicts),unconfirmed=sorted(self.pending),
                    states=deepcopy(self.trace),
                    **(dict(operator_clear_ms=self.operator_clear_ms) if self.c=='Q26.7' else {}))
