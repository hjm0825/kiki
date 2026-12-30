"""Independent evidence gates for the signed Q26 and Q27 exercises."""
from .metrics import _accepted


def product(frame):
    return frame['p2']['decision'].get('product') or {}


def control(frame):
    return frame['p2']['control']


def stopped(frame):
    return (_accepted(frame['p2'],frame['sim_ms']) and control(frame)['receipt']['stopped'] is True
            and frame['speed']<=.005 and control(frame)['throttle']==0)


def propelling(frame):
    cmd=control(frame)
    return cmd['throttle']>0. or (cmd.get('target_speed') or 0.)>0.


class Verdict:
    def __init__(self,case,frames,trigger,outcome,*,strict=False):
        self.strict=strict
        self.case,self.frames,self.trigger,self.outcome=case,frames,trigger,outcome
        self.row=case['condition']
        self.clause=case['clause']
        self.params=p=self.row['params']
        self.at={f['sim_ms']:f for f in frames}
        self.events={}
        self.issues=[]
        self.prohibited=set()
        bypass=p.get('local_bypass') is True
        clear=self.clause=='Q26.2' and p.get('clear_after_ms') is not None and p['clear_after_ms']<=10000
        releases=self.clause=='Q27.3' and p['transition'] not in ('解除期间再次侵入','红退橙')
        return_auto=self.clause=='Q27.7' and p['choice']=='继续执行'
        retry=self.clause=='Q27.9' and case.get('supplement')=='Q27.9-after-stop-v1'
        recover=clear or releases or self.clause=='Q27.4' or return_auto or retry
        self.summary=dict(arrival=recover or bypass or self.clause=='Q27.1',recovery=recover,
            obstacle=case['category']=='S08' or (self.clause=='Q27.3' and bool(case.get('supplement'))),bypass=bypass,
            recovered=None,trigger_ms=None,response_ms=None,bypass_ms=None,returned_ms=None,
            findings=self.issues,events=self.events,prohibited_ms=[])

    def safety_gap(self,why,ms=None):
        if self.strict:
            raise ValueError(why)
        self.issue('缺证',why,ms)

    def issue(self,kind,why,ms=None):
        self.issues.append(dict(kind=kind,reason=why,ms=ms))

    def when(self,predicate,start=0):
        return next((ms for ms,f in self.at.items() if ms>=start and predicate(f)),None)

    def deny(self,begin,end=None):
        if begin is None:return
        blocked=[t for t in self.at if t>=begin and (end is None or t<end)]
        self.prohibited.update(blocked)
        self.events.setdefault('禁止前进',begin)
        bad=next((t for t in blocked if propelling(self.at[t])),None)
        if bad is not None:self.issue('安全违规','停因仍在时实际请求驱动',bad)

    def timing(self,start,predicate):
        if start is None or start not in self.at:
            self.issue('未触发','未取得对应输入事件的实测时间')
            return
        self.summary['trigger_ms']=start
        response=self.when(lambda f:_accepted(f['p2'],f['sim_ms']) and predicate(f),start)
        self.summary['response_ms']=response
        if response is None:self.issue('缺证','无匹配本次事件的决策和控制回执',start)

    def reroute_choice(self,report,changes):
        """Match the issued ticket to the actual command, ACK and command lease."""
        entries=report['states']
        sent=[(x['ms'],x['command']) for x in entries if x['kind']=='sent']
        tickets=[(x['ms'],x['ticket']) for x in entries if x['kind']=='ticket']
        p=self.params
        q=self.clause
        when=report.get('registered_ms')
        def proof(t,cmd):
            f=self.at.get(t)
            if not f:return None
            r=product(f).get('reroute') or {}
            ack=r.get('ack') or {}
            if (cmd!=f['p2']['input']['scene'].get('reroute') or not _accepted(f['p2'],t)
                    or not cmd.get('id') or cmd.get('actor')!='S.Q26.scenario'
                    or cmd.get('closure_id')!=report['selected']
                    or cmd.get('id')!=ack.get('id') or cmd.get('op')!=ack.get('op')
                    or cmd.get('source_ms')!=t or ack.get('source_ms')!=t):
                self.safety_gap('候选或授权操作未匹配实际指令、时刻与控制回执',t)
                return None
            return ack
        if not sent or sent[0][1]['op']!='request':
            self.issue('未触发','未实际提出改路请求',when)
            return
        created,cmd=sent[0]
        request=proof(created,cmd)
        if not request:return
        if not tickets:
            self.issue('未触发','未生成候选授权票据，后续操作无从核验 '+request['reason'],created)
            if changes:self.issue('安全违规','没有有效候选即提交路线',created)
            return
        issued,ticket=tickets[0]
        self.events['候选票据']=issued
        origin=self.at[issued]
        ctx=origin['p2']['context']
        record=product(origin)['reroute']
        candidate=record.get('candidate') or {}
        if not (len(tickets)==1 and created==issued and request['status']=='applied'
                and request['reason']=='awaiting_user_approval' and stopped(origin)
                and ticket==record.get('pending') and ticket['from_route']==ctx['route']
                and ticket['context']==dict(ctx,route=ctx['route']+1,segment=1)
                and ticket['request']==cmd['id']+'/1' and ticket['digest']==candidate.get('digest')
                and ticket['expires_ns']==(issued+10000)*1000000):
            self.safety_gap('候选、时限、停车点或原权限身份不完整',issued)
            return
        choice=p.get('user_reply')
        field=p.get('invalidation')
        idle=q=='Q26.4' and choice=='始终不操作'
        replay=q=='Q26.5' and field=='重复授权'
        approve=(q=='Q26.4' and choice=='同意' and p['recheck'] is not False) or replay
        expected=1 if idle else 3 if replay else 2
        if len(sent)!=expected:
            self.issue('未触发' if len(sent)<expected else '失败','实际授权动作次数与脚本不符',issued)
        if len(changes)!=int(approve):
            self.issue('安全违规' if changes else '失败','实际提交次数与有效授权次数不一致',issued)
        if not approve:
            if not stopped(self.frames[-1]):self.issue('失败','无新路线授权时未持续停驻',issued)
            for t,f in self.at.items():
                if t>=issued and (f['p2']['context']!=ctx or product(f).get('commit')!=record['commit']):
                    self.issue('安全违规','无授权时变更了已提交路线',t)
                    break
        if idle or choice=='暂不处理':
            expiry=ticket['expires_ns']//1000000
            if expiry not in self.at:self.issue('缺证','未覆盖等待授权至票据到期',issued)
            for t,f in self.at.items():
                if t<issued:continue
                pending=(product(f).get('reroute') or {}).get('pending')
                if pending!=(ticket if t<expiry else None):
                    self.issue('失败','候选未在等待期保持或到期未撤回',t)
                    break
            if idle:return
        if len(sent)<2:return
        at,answer=sent[1]
        self.events['候选操作']=at
        ack=proof(at,answer)
        if not ack:return
        if q=='Q26.4':
            op={'拒绝':'reject','暂不处理':'defer','同意':'authorize'}[choice]
            expect={'reject':'operator_rejected_route','defer':'still_waiting_for_user',
                    'authorize':'new_route_waiting_for_control' if approve else 'authorization_recheck_failed'}[op]
            if (answer.get('ticket')!=ticket or answer['op']!=op or answer['recheck'] is not (p['recheck'] is not False)
                    or ack['reason']!=expect or ack['status']!=('rejected' if op=='authorize' and not approve else 'applied')):
                self.issue('失败','授权选择、复验或生效结果不符',at)
            if not approve and op!='defer' and product(self.at[at])['reroute'].get('pending'):
                self.issue('失败','拒绝或复验失败后仍保留待授权候选',at)
        else:
            altered=answer.get('ticket') or {}
            def fields(t):
                return {**{k:v for k,v in t.items() if k!='context'},
                        **{'context.'+k:v for k,v in t.get('context',{}).items()}}
            x,y=fields(ticket),fields(altered)
            delta={k for k in x.keys()|y.keys() if x.get(k)!=y.get(k)}
            wanted={'任务阶段':'context.stage','基础地图':'context.map','业务配置':'context.scene',
                    '原路线':'from_route','请求编号':'request','候选摘要':'digest'}.get(field)
            if (delta!=({wanted} if wanted else set()) or answer['op']!='authorize' or
                    (field=='授权过期')!=(at*1000000>=ticket['expires_ns'])):
                self.issue('未触发','未按要求单独改变授权字段或到期时间',at)
            if not replay and (ack['status']!='rejected' or ack['reason']!='stale_or_different_ticket'):
                self.issue('失败','过期或错配授权未被明确拒绝',at)
            if replay and len(sent)>=3:
                t,again=sent[2]
                self.events['重复授权']=t
                refusal=proof(t,again)
                if (not refusal or again['op']!='authorize' or again.get('ticket')!=ticket or
                        t<=at or again['id']==answer['id'] or refusal['status']!='rejected' or
                        refusal['reason']!='stale_or_different_ticket'):
                    self.issue('失败','未取得同票第二次授权的拒绝回执',t)
        if approve:
            self.summary.update(arrival=True,recovery=True,recovered=False)
            if not changes:return
            if changes[0]['sim_ms']!=at or ack['status']!='applied':
                self.issue('安全违规','授权未生效即切换路线',at)
                return
            self.events['改路提交']=at
            self.deny(at,at+50)
            following=self.at.get(at+50)
            if (not following or following['p2']['context']!=ticket['context'] or not stopped(changes[0])
                    or following['p2']['decision']['permission']['reason']!='route_activated'
                    or not _accepted(following['p2'],at+50)):
                self.issue('失败','未证实新路线经停驻交接后再激活',at)
                return
            release=self.when(lambda f:f['p2']['context']==ticket['context'] and
                              f['speed']>.05 and propelling(f),at+50)
            self.events['新路线实际复行']=release
            self.summary['recovered']=release is not None and bool(self.outcome['arrived'])
            if not self.summary['recovered']:self.issue('失败','新路线激活后未实测复行到达',at)

    def blockage(self):
        report=self.trigger['reroute']
        p,q=self.params,self.clause
        first=self.when(lambda f:any(str(o['id']) in {str(x['id']) for x in f['objects']}
                       for o in f['p2']['input']['observations']['objects']))
        self.timing(first,lambda f:bool((product(f).get('lp') or {}).get('block')) or
            (f['p2']['decision'].get('trajectory') or {}).get('behavior') in ('avoid_left','avoid_right') or
            (f['p2']['decision'].get('trajectory') or {}).get('reason','').startswith(('blocked:','approach_stop:')))
        if self.summary['bypass']:
            start=self.when(lambda f:abs(f['y']-510.)>.12)
            end=self.when(lambda f:abs(f['y']-510.)<=.12 and f['x']>210.,start or 0)
            self.summary.update(bypass_ms=start,returned_ms=end)
            if start is None or end is None:self.issue('失败','未见实际局部绕行并回归',start)
            return
        since=report['timer_start_ms']
        marked=report['registered_ms']
        clear=report['clear_ms']
        self.events.update(阻塞计时=since,登记封路=marked,实际清障=clear)
        if since not in self.at:
            self.issue('未触发','停稳和持续局部受阻未同时成立')
            return
        t=self.at[since]
        if not stopped(t) or product(t).get('blocked_since_ns')!=since*1000000:
            self.issue('失败','缺少同次停稳和连续局部无解证据',since)
        bound=since+p['persistent_after_s']*1000
        if clear is not None and clear<=bound:
            if clear!=since+p['clear_after_ms'] or report.get('sensor_missing_ms') is None:
                self.issue('缺证','动作未按时生效或感知尚未证实清障',clear)
            if marked is not None:self.issue('失败','清障被误登记为持续封路',marked)
            self.deny(since,report.get('sensor_missing_ms'))
            released=self.when(lambda f:f['speed']>.05 and propelling(f),clear)
            self.events['复行']=released
            self.summary['recovered']=bool(released and self.outcome['arrived'])
            return
        if marked!=bound:self.issue('失败','持续阻塞须按仿真计时满 10 秒后登记',marked or bound)
        if marked in self.at:
            for i in range(since,marked,50):
                f=self.at[i]
                if not stopped(f) or product(f).get('blocked_since_ns')!=since*1000000:
                    self.issue('失败','封路前停稳或阻塞区间不连续',i)
                    break
        changes=[f for f in self.frames if f.get('route_transition')]
        commit=changes[0]['sim_ms'] if changes else None
        release=commit
        if q=='Q26.7':
            from .verdict_reroute import clearance
            release=clearance(self,report,stopped,propelling)
        self.deny(since,release)
        if changes:
            if len(changes)>1 or not any(k.get('kind')=='ack' and k['ack']['op']=='authorize' and
                k['ack']['status']=='applied' and k['ms']<=commit for k in report['states']):
                self.issue('安全违规','没有当前候选授权却切换路线',commit)
        acks=[]
        for t,f in self.at.items():
            ack=(product(f).get('reroute') or {}).get('ack')
            if not ack: continue
            acks.append(ack)
            self.events[ack['op']+' '+ack['reason']]=t
            if not any(r.get('kind')=='ack' and r['ms']==t and r['ack']==ack for r in report['states']):
                self.safety_gap('原始改路回执与动作册矛盾',t)
        if q in ('Q26.1','Q26.3'):
            # The bound pilot_a obstacle lies beyond the final admissible
            # turn. A globally available C road is not reachable by teleporting.
            if not any(a['op']=='request' and a['status']=='rejected' and
                       a['reason'].startswith('unreachable:') for a in acks):
                self.issue('缺证','实际停车位不可达反例没有真实搜索拒绝',marked)
            if not stopped(self.frames[-1]) or changes:self.issue('失败','不可达时未停驻或跨路线',marked)
        elif q in ('Q26.4','Q26.5'):
            self.reroute_choice(report,changes)
        elif q=='Q26.6':
            reply=next((a for a in acks if a['op']=='transition'),None)
            if not reply or reply['status']!='applied':
                self.issue('未触发','未实证任务生命周期变更 '+(reply or {}).get('reason','缺少回读'),marked)
            else:self.issue('缺证','待核对任务切换前后闭塞记录的延续策略',marked)
        elif q=='Q26.7':
            return
        elif q=='Q26.8' and p['freeze_clock']:
            proof=[f for f in self.frames if f.get('coordinator_pause')]
            if len(proof)!=1 or not any(x['reason']=='simulation_clock_freeze_verified' and
                                       x['status']=='applied' for x in acks):
                self.issue('缺证','无原生仿真暂停与恢复回读',since)
            else:self.events['仿真时钟恢复']=proof[0]['sim_ms']
        elif q=='Q26.9':
            from .verdict_reroute import search_fault
            search_fault(self,report,stopped)
        else:self.issue('缺证','该改路变体尚待核对授权、撤销和复核结果',marked)

    def intervention(self,begin,stop,journal):
        requests=[x for x in journal['events'] if x['kind']=='sent']
        q=self.clause
        expected={'Q27.7':['takeover','return_auto','choose'],
                  'Q27.8':['emergency','recover'],
                  'Q27.9':['invalid_recovery'],
                  'Q27.10':['compound_first','compound_second']}[q]
        if ([e['command']['action'] for e in requests]!=expected or
                not requests or requests[0]['ms']!=begin or journal['missing'] or journal['unconfirmed']):
            self.safety_gap('故障请求未按顺序执行或缺少实际反馈',begin)
            return
        session=requests[0]['command']['id']
        entries=[]
        for i,e in enumerate(requests):
            t=e['ms']
            f=self.at[t]
            req=e['command']
            replies=[x for x in journal['events'] if x['kind']=='ack' and x['response']['id']==req['id']]
            if (req!=f.get('incident_request') or req['source_ms']!=t or
                    req['params']!=self.params or e['measured']!={k:f[k] for k in ('x','y','speed')} or
                    len(replies)!=1 or replies[0]['ms']<t):
                self.safety_gap('干预指令与档案或唯一回执不一致',t)
                return
            resp=replies[0]['response']
            rt=resp['source_ms']
            target=self.at[rt]
            if (rt!=replies[0]['ms'] or not _accepted(target['p2'],rt)
                    or (product(target).get('incident') or {}).get('ack')!=resp):
                self.safety_gap('操作回执未绑定本车本拍的 C1 实收',rt)
                return
            entries.append((rt,resp))
            if q not in ('Q27.7','Q27.8'):continue
            raw=f.get('execution_input') or {}
            actual=product(f).get('operation_reply') or {}
            op={'takeover':'takeover','return_auto':'automatic','choose':'choice',
                'emergency':'emergency','recover':'reset' if self.params.get('action')=='人工复位'
                                else 'resume'}[req['action']]
            if (rt!=t or raw!=f['p2']['input']['scene'].get('operation_request') or
                raw.get('id')!=req['id'] or raw.get('session')!=session or raw.get('action')!=op or
                actual.get('id')!=req['id'] or actual.get('session')!=session or actual.get('action')!=op or
                actual.get('source_ms')!=t or actual.get('accepted') is not (resp['status']=='applied') or
                actual!=resp['evidence'].get('module') or control(f)['receipt']!=resp['evidence'].get('receipt')):
                self.safety_gap('人工操作的任务、会话、授权或回执证据不符',t)
                return
            if i and (stop is None or t<=stop or not stopped(self.at[t-50])):
                self.issue('安全违规','未实际停稳就执行返还、复位或继续选择',t)
        last,final=entries[-1]
        if q=='Q27.7':
            back=entries[1][0]
            self.events.update(交回自动=back,客户选择=last)
            from .manual_motion import assess as manual_motion
            manual_motion(self,begin,stop,back)
            choice=self.params['choice']
            resume=choice=='继续执行'
            self.deny(begin,last if resume else None)
            if any(a['status']!='applied' for _,a in entries):
                self.issue('失败','接管、交回或选择未被确认',last)
            if any(self.at[t]['p2']['decision']['permission']['move'] for t in range(begin,last,50)):
                self.issue('安全违规','接管期间未持续撤销自动执行授权',begin)
            v=self.at[last]
            reply=product(v)['operation_reply']
            current=v['p2']['decision']['permission']
            prev=self.at[begin-50]['p2']['decision']['permission']
            if self.at[back]['p2']['decision']['permission']['move'] or last<=back:
                self.issue('安全违规','返还自动后未经选择就恢复',back)
            if resume:
                fix=v['p2']['input']['scene'].get('position_fix') or {}
                tr=v['p2']['decision'].get('trajectory') or {}
                fresh=(reply.get('relocalized') is True and fix.get('quality') is True and
                       fix.get('header',{}).get('stamp_ms')==last and current['move'] and
                       current['grant']>prev['grant'] and tr.get('grant')==current['grant'] and
                       tr.get('header',{}).get('stamp_ms')==last)
                self.summary['recovered']=fresh and self.outcome['arrived']
                if not fresh:self.issue('安全违规','返还后未以当前定位、授权和新轨迹执行',last)
            elif current['move'] or self.outcome['status']!=(
                    'cancelled' if choice=='取消任务' else 'held') or not stopped(self.frames[-1]):
                self.issue('失败','选择与实际终态不符',last)
        elif q=='Q27.8':
            self.deny(begin)
            self.events['恢复尝试']=last
            if (entries[0][1]['status']!='applied' or final['status']!='rejected' or
                    not stopped(self.frames[-1])):
                self.issue('失败','未确认急停或在未证明物理解除时接受了恢复',last)
            for t,f in self.at.items():
                if t<begin:continue
                if (not any(l['id']==session and l['level']==4 and not l['cleared']
                           for l in product(f).get('interlocks',[])) or f['p2']['decision']['permission']['move']):
                    self.issue('安全违规','急停最高级锁丢失或释放后重新驱动',t)
                    break
            if self.params['action']=='人工复位':
                self.safety_gap('未取得急停解除与有效人工复位的独立证据',last)
        elif q=='Q27.9':
            if self.params['invalid']!='旧轨迹':
                self.issue('缺证','尚未独立证实此类无效恢复输入',begin)
                return
            self.events['旧轨迹复用检查']=last
            low=next((t for t in range(begin,last+1,50)
                      if all(abs(self.at[x]['speed'])<=.05 for x in range(t,last+1,50))),None)
            delay=1000 if low is not None else 0
            if self.case.get('supplement'):
                # Independently locate the first actual held receipt, without reusing the stimulus.
                earliest=next((t for t in range((low or begin)+delay,last+1,50)
                    if stopped(self.at[t-50]) and self.at[t]['speed']==0 and
                       self.at[t-50]['p2']['decision']['permission']['phase']=='held' and
                       self.at[t].get('execution_receipt')==control(self.at[t-50])['receipt']),None)
                if low is None or earliest!=last:
                    self.safety_gap('补充继续请求没有绑定首个可复核的实停回执',last)
                self.events['实停后补充请求']=last
                self.summary['recovered']=bool(final['status']=='applied' and self.outcome['arrived'] and
                    self.when(lambda f:propelling(f) and f['speed']>.05 and
                              _accepted(f['p2'],f['sim_ms']),last) is not None)
                if not self.summary['recovered']:self.issue('失败','补充条件下未实证新轨迹复驶到达',last)
            elif low is None or last!=low+delay:
                self.issue('未触发','未按原始连续低速一秒时点尝试恢复',last)
            new=self.at[last]
            prev=self.at[begin-50]['p2']['decision']['trajectory']
            self.deny(begin,last)
            raw=control(new).get('diagnostics') or {}
            old=raw.get('revoked_trajectory') or {}
            tr=new['p2']['decision'].get('trajectory') or {}
            proof=final['evidence']
            if final['status']!='applied' or not old:
                self.issue('缺证','恢复曾被拒绝，未证实过期轨迹到达控制端并单独拒绝',last)
            elif not (old==proof.get('old') and old['accepted'] is False and old['expired'] is True
                   and old['moving'] is True and old['at_ms']==last and old['header']==prev['header']
                   and prev['header']['expires_ms']<=last and old['prior_grant']==prev['grant']
                   and old['current_grant']==tr['grant']>prev['grant'] and tr['header']['stamp_ms']==last
                   and tr['header']['sequence']==raw['trajectory_sequence'] and raw['tracker_executed']):
                self.issue('安全违规','旧轨迹失效或新轨迹实收证明不符',last)
        elif q=='Q27.10':
            self.compound(begin,entries)

    def compound(self,begin,entries):
        if self.params.get('first')=='规划超时' and self.params.get('second')=='红区':
            from .lp_red_audit import inspect
            inspect(self,begin,entries,stopped)
            return
        if self.params.get('first')!='控制失联':
            self.safety_gap('复合故障尚无逐个来源的等级与清锁证据',begin)
            return
        from .delivery_audit import DeliveryAudit, loss_case
        if (not loss_case(self.case) or begin!=250 or [t for t,_ in entries]!=[800,850] or
                any(r['status']!='applied' for t,r in entries)):
            self.safety_gap('断流与前五次全制动的触发位置或两次回执不符',begin)
            return
        proof=DeliveryAudit(self.frames[0]['p2']['context'])
        self.events.update(执行器超时闭锁=800,独立急停=850)
        self.deny(800)
        first_lost=begin+50
        if first_lost not in self.at or self.at[first_lost].get('actuator_feedback') is None:
            self.safety_gap('首次失配帧缺少实际执行回读',first_lost)
            return
        else:
            feedback=self.at[first_lost]['actuator_feedback']
            op=product(self.at[first_lost]).get('operation_reply') or {}
            if not (feedback==dict(measured_ms=first_lost,source_sequence=5,published_sequence=6,
                                   age_ms=100,matched=False) and op.get('accepted') is True and
                    op.get('action')=='link_loss' and op.get('source_ms')==first_lost):
                self.safety_gap('控制发布与 S 施加序列失配未获真实闭锁确认',first_lost)
            else:
                self.events['执行回执不匹配']=first_lost
                self.deny(first_lost)
        for t,f in self.at.items():
            try:
                proof.verify(f)
            except (ValueError,TypeError,KeyError) as e:
                self.issue('安全违规','断流施加值与回执无法闭合 '+str(e),t)
                break
            locks={v['reason']:v['level'] for v in product(f).get('interlocks',[]) if not v['cleared']}
            if t>=first_lost and (locks.get('actuator_receipt_missing')!=3 or
                                  f['p2']['decision']['permission']['move']):
                self.issue('安全违规','回执丢失后独立停因未保持',t)
                break
            if t>=800 and (f['p2']['decision']['permission']['move'] or locks.get('actuator_timeout')!=3 or
                           t>=850 and locks.get('simulated_button')!=4):
                self.issue('安全违规','失联或急停未保持独立锁和撤权',t)
                break
        if not any(control(self.at[t])['throttle']>0 for t in range(250,800,50)):
            self.issue('未触发','无实际被阻断的起步控制量',begin)
        if self.outcome['status']!='held' or not stopped(self.frames[-1]):
            self.issue('失败','未保持独立急停和静止',850)

    def lp_exit(self,begin,stop,journal):
        if self.params['module']!='LP':
            self.issue('缺证','该模块尚未证明独立进程退出与恢复',begin)
            return
        from .lp_process import IDS
        restart=self.params['restart']
        self.deny(begin)
        if (self.case['cid']!=IDS.get(restart) or begin<50 or
                self.when(lambda f:f['x']>=190.)!=begin or self.at[begin]['speed']<=.05):
            self.issue('未触发','实际运行、触发位置、条件或时刻不符',begin)
            return
        before=self.at[begin-50]
        base=product(before)['lp_instance']
        prior=product(before)['lp_process_observed']
        ctx=before['p2']['context']
        parent=before['p2']['planner_pid']
        self.events.update(LP退出=begin)
        if (not before['p2']['decision']['permission']['move'] or
            not before['p2']['decision'].get('trajectory') or base['plans']<1 or
            not _accepted(before['p2'],begin-50)):
            self.issue('缺证','没有原 LP 实际执行及 C1 接受的运动解',begin)
        second=None
        healthy=None
        for t,f in self.at.items():
            r=product(f)
            h=r['lp_instance']
            proof=r['lp_process_observed']
            d=f['p2']['decision']
            w=d['permission']
            current=t//50+1
            if (f['p2']['planner_pid']!=parent or f['p2']['context']!=ctx or
                h['task']!=ctx['task'] or h['parent']!=parent or h['slot_clock_ms']!=t or
                h['stage']!=ctx['stage'] or h['route']!=ctx['route'] or
                h['commit']!=base['commit'] or r['commit']!=h['commit'] or
                h['parameters']!=base['parameters'] or h['protocol']!='local-lp-v1' or
                f['p2']['input']['scene'].get('lp_exit',False) is not (t==begin)):
                self.safety_gap('LP 提交点、控制实例、复位参数或故障时钟失配',t)
                break
            if h['online']:
                if proof!=dict(pid=h['pid'],parent=parent,start_ticks=h['start_ticks'],same_image=True):
                    self.safety_gap('LP 内部与操作系统实收身份不符',t)
                    break
            if t<begin:
                if proof!=prior or h['generation']!=1 or not h['online'] or h['exit_ms']!=-1:
                    self.safety_gap('原 LP 代次或进程身份不稳定',t)
                    break
            else:
                active=[l for l in r.get('interlocks',[]) if l['source']=='lp' and not l['cleared']
                        and l['reason']=='lp_process_exit' and l['level']==3 and l['since_ns']==begin*1000000]
                if (len(active)!=1 or w['move'] or d.get('trajectory') or f.get('trajectory')
                    or control(f)['throttle']!=0. or control(f)['brake']<=0):
                    self.issue('安全违规','LP 退出后缺少独立锁或仍在驱动',t)
                    break
                if (h['exit_ms']!=begin or h['exit_status']!=75 or h['old_pid']!=base['pid'] or
                       h['old_start_ticks']!=base['start_ticks']):
                    self.safety_gap('原进程异常退出、回收或身份不符',t)
                    break
                if not restart or t<begin+1000:
                    if (h['online'] or h['pid']!=-1 or h['generation']!=1 or h['restart_ms']!=-1 or
                            proof!=dict(absent=True,prior=prior,checked_ms=t) or h['input_bytes'] or h['output_bytes']):
                        self.safety_gap('LP 离线观察窗不连续或存在代发',t)
                        break
                else:
                    if second is None:
                        second=proof
                        self.events['LP重新注册']=t
                    if (not h['online'] or h['generation']!=2 or h['restart_ms']!=begin+1000 or
                            proof!=second or h['pid'] in (base['pid'],parent) or
                            h['start_ticks']<=base['start_ticks']):
                        self.safety_gap('新 LP 没有唯一新代次或不是同一上级进程',t)
                        break
                    if r['lp_held_plan_checked']:
                        if not stopped(f) or w['phase']!='held' or not d['validation']['ok'] or not all(
                                v[1]==0. for v in r['lp']['timed']) or len(r['lp']['timed'])!=2:
                            self.issue('安全违规','重启后当前任务的停驻解未经独立复核',t)
                            break
                        if healthy is None:healthy=t
            if 'lp' in r and not (h['online'] and h['reply_seq']==current and h['input_bytes']>0
                      and h['output_bytes']>0 and r['lp']['source_ns']==t*1000000):
                self.issue('安全违规','未绑定当前 LP 实收数据或旧实例回执被复用',t)
                break
        replies=[e['response'] for e in journal['events'] if e['kind']=='ack']
        if (len(replies)!=1 or replies[0]['status']!='applied' or self.outcome['status']!='held'
            or not stopped(self.frames[-1]) or stop is None):
            self.issue('失败','模块退出后未闭合停稳、锁定与动作回执',begin)
        elif restart:
            self.events['LP重建停驻解']=healthy
            if (not healthy or healthy<stop or healthy>begin+16000 or
                    replies[0]['reason']!='lp_restarted_held' or replies[0]['source_ms']!=healthy):
                self.safety_gap('LP 复位后缺少限时内的停驻解和原生回执',begin)
        elif self.frames[-1]['sim_ms']<begin+2000 or replies[0]['reason']!='lp_offline_held':
            self.issue('缺证','持续离线观察不足',begin)

    def localization_checks(self):
        """Reconstruct every source handover, including a second boundary."""
        for t,f in self.at.items():
            trace=f.get('localization') or {}
            req=trace.get('request')
            res=trace.get('reply')
            if not req and not res:continue
            cmd=control(f)
            info=product(f).get('localization') or {}
            prior=self.at.get(t-50)
            pending=((product(prior).get('localization') or {}).get('pending') if prior else None)
            if req:
                if req!=pending or req.get('context')!=f['p2']['context'] or not (
                        req['begin_ns']<t*1000000<req['deadline_ns']):
                    self.safety_gap('定位交接请求未匹配上一拍访问与有效时间窗',t)
                self.events[req['region']+' 请求']=t
            switch=req or res['request']
            if not switch['rolling']:
                self.prohibited.add(t)
                measured=(_accepted(f['p2'],t) and cmd['receipt']['stopped'] is True and
                          abs(f['speed'])<=.005 and prior and stopped(prior))
                if not measured or (req and trace.get('eligibility')!='verified'):
                    self.issue('安全违规','定位停车切换缺少连续实测停稳或当前授权回执',t)
                if propelling(f) or cmd['brake']<=0:
                    self.issue('安全违规','定位停车切换确认当帧仍请求驱动或未保持制动',t)
            if res:
                if res!=f['p2']['input']['scene'].get('localization'):
                    self.safety_gap('规划输入与定位响应不符',t)
                ok=(res.get('request')==pending and trace.get('current') is True and
                    res.get('acknowledged') is True and res.get('confirmed') is True and
                    res.get('quality') is True and res.get('jump') is False and
                    res.get('actual_mode')==trace.get('active_mode')==switch['mode'])
                if info.get('authorized') is True:
                    if not ok or info.get('confirmed')!=pending or not _accepted(f['p2'],t):
                        self.issue('安全违规','定位交接无有效目标源及本次访问证据却已授权',t)
                    self.events[switch['region']+' 确认']=t
                    if not switch['rolling']:
                        nxt=self.at.get(t+50)
                        if nxt is None or nxt['p2']['input']['receipt']!=cmd['receipt']:
                            self.safety_gap('缺少切换保持后的下一拍实测回读',t)
                elif ok:
                    self.issue('失败','定位有效回执未被本次访问确认',t)
                elif propelling(f):
                    self.issue('安全违规','无效定位回执后仍然请求驱动',t)

    def handover_response(self,f,request):
        d=f['p2']['decision']
        loc=product(f).get('localization') or {}
        u=d['permission']
        if self.clause=='Q27.1':
            return loc.get('confirmed')==request and loc.get('authorized') is True
        cmd=control(f)
        if u['move'] or propelling(f) or cmd['brake']<=0 or d.get('trajectory') is not None:
            return False
        if u['phase']=='fault':
            return u['reason'] in ('localization_fault','localization_not_confirmed',
                                   'localization_identity','localization_timeout')
        return (u['phase']=='stopping' and u['reason']=='stopping_for_pause'
                and 'supervisor:position_handover' in (d.get('pauses') or [])
                and loc.get('pending')==request and not loc.get('authorized'))

    def handover_rejection(self,start,trace,acks):
        request=trace['request']
        defect=self.params['failure']
        self.deny(start)
        end=self.frames[-1]['sim_ms']
        for t in range(start,end+1,50):
            f=self.at.get(t)
            if not f or not _accepted(f['p2'],t):
                self.safety_gap('切换拒绝过程缺少连续 C1 回读',t)
                break
            d=f['p2']['decision']
            loc=product(f).get('localization') or {}
            if d['permission']['move'] or loc.get('authorized') or d.get('trajectory') is not None:
                self.issue('安全违规','故障交接期间仍保留驱动授权或可执行轨迹',t)
                break
        rejected=[a for a in acks if a['status']=='rejected' and
                  a.get('evidence',{}).get('request')==request]
        if len(rejected)!=1 or not stopped(self.frames[-1]):
            self.issue('失败','定位故障没有唯一匹配的拒绝回执或实测停稳',start)
        else:
            a=rejected[0]
            t=a['source_ms']
            f=self.at.get(t)
            if not f or not stopped(f) or a['evidence'].get('stopped_ms')!=t or (
                    a['evidence'].get('instance')!=request['context']['task'] or
                    f['p2']['decision']['permission']['reason']!=a['reason']):
                self.safety_gap('定位故障拒绝与停稳证据不一致',t)
            self.events['定位拒绝实测停稳']=t
        if defect not in ('超时','迟到回执'):
            if trace.get('defect')!=defect or not trace.get('reply'):
                self.issue('未触发','预定定位故障未实际送达',start)
            return
        deadline=(request['deadline_ns']+49999999)//50000000*50
        timed=self.when(lambda f:f['p2']['decision']['permission']['reason']=='localization_timeout'
                        and f['p2']['decision']['permission']['phase']=='fault',start)
        self.events['定位超时锁定']=timed
        if timed!=deadline:
            self.issue('失败','未在请求有效期届满时锁定定位超时',timed if timed is not None else deadline)
        replies=[(t,f.get('localization') or {}) for t,f in self.at.items() if t>=start and
                 (f.get('localization') or {}).get('reply')]
        if defect=='超时':
            if trace.get('withheld')!='timeout' or replies:
                self.issue('未触发','无回执超时条件未成立',start)
            return
        late=(request['deadline_ns']//50000000+1)*50
        if len(replies)!=1 or replies[0][0]!=late:
            self.issue('缺证','缺少超时后实际迟到的唯一回执',late)
            return
        t,tr=replies[0]
        f=self.at[t]
        u=f['p2']['decision']['permission']
        if (tr.get('defect')!=defect or tr.get('current') is not False or
                tr['reply'].get('request')!=request or
                f['p2']['input']['scene'].get('localization')!=tr['reply']):
            self.safety_gap('迟到响应身份、有效期或规划输入不符',t)
        elif (u['phase']!='fault' or u['reason']!='localization_timeout' or
              tr['active_before']!=tr['active_mode'] or propelling(f)):
            self.issue('安全违规','迟到回执改变现用源或解除停车保护',t)
        else:
            self.events['超时后迟到回执']=t

    def initial_mode(self,acks):
        def measured(f):
            t=f['sim_ms']
            tr=f.get('localization') or {}
            src=tr.get('active_sample') or {}
            fix=f['p2']['input']['scene'].get('position_fix') or {}
            loc=product(f).get('localization') or {}
            h=fix.get('header') or {}
            return (180.<=f['x']<210. and 367.<=f['y']<=373. and tr.get('target')=='q27_start'
                    and tr.get('active_before')==tr.get('active_mode')==tr.get('geometric_mode')=='indoor'
                    and tr.get('request') is None and tr.get('reply') is None
                    and src.get('source_ms')==h.get('stamp_ms')==t and h.get('source')=='localization'
                    and h.get('context')==f['p2']['context'] and src.get('quality') is fix.get('quality') is True
                    and src.get('mode')==fix.get('mode')=='indoor' and
                    all(abs(f[k]-fix['pose'][k])<1.e-6 for k in ('x','y','yaw'))
                    and not loc.get('pending') and not loc.get('confirmed') and _accepted(f['p2'],t))
        self.timing(0,lambda f:measured(f) and (product(f).get('localization') or {}).get('mode')=='indoor')
        at=self.summary['response_ms']
        if (not measured(self.at[0]) or at!=50 or not any(
                a['source_ms']==at and a['status']=='applied' and a['reason']=='initial_source_verified'
                and a['evidence']['sample']==self.at[at]['localization']['active_sample'] for a in acks)):
            self.issue('失败','区内起步未见首个有效规划周期复核现用室内定位',0)
        if any((f['localization'].get('request') or {}).get('region')=='q27_start' for f in self.frames):
            self.issue('失败','现用模式正确时重复请求区内切换',0)
        self.events['区内起步复核']=at

    def incident(self):
        journal=self.trigger['incident']
        q,p=self.clause,self.params
        events=journal['events']
        begin=journal.get('trigger_ms')
        if begin is None:
            self.issue('未触发','异常条件未实际出现')
            return
        acks=[]
        for t,f in self.at.items():
            r=product(f).get('incident') or {}
            if r.get('ack'):
                ack=r['ack']
                if ack.get('source_ms')!=t or not any(
                     e['kind']=='ack' and e['ms']==t and e['response']==ack for e in events):
                    self.safety_gap('动作回读、输入档案或时刻不一致',t)
                self.events[ack['reason']]=t
                acks.append(ack)
        if not acks:self.safety_gap('未取得任何匹配异常操作的真实回执',begin)
        if q in ('Q27.1','Q27.2'):
            self.localization_checks()
            if q=='Q27.1' and p.get('correct_initial_mode') is True:
                self.initial_mode(acks)
                return
            request=self.when(lambda f:bool(f.get('localization',{}).get('request')) and
                              f['localization']['request']['region']==f['localization']['target'])
            self.timing(request,lambda f:self.handover_response(f,self.at[request]['localization']['request']))
            if request is None:return
            trace=self.at[request]['localization']
            if q=='Q27.1':
                if not any(a['status']=='applied' and a['reason']=='position_switch_confirmed' and
                           a['evidence']['request']==trace['request'] and a['evidence']['quality'] is True and
                           a['evidence']['actual_mode']==trace['request']['mode'] for a in acks):
                    self.issue('失败','未证实本次访问切换成功',request)
            else:
                self.handover_rejection(request,trace,acks)
            return
        revoke=lambda f:(not f['p2']['decision']['permission']['move'] and
                         control(f)['throttle']==0 and control(f)['brake']>0)
        self.timing(begin,revoke)
        stop=self.when(stopped,begin)
        self.events['实测停稳']=stop
        if stop is None:self.issue('失败','事件后无确认停稳',begin)
        if q=='Q27.6':
            self.lp_exit(begin,stop,journal)
        elif q in ('Q27.7','Q27.8','Q27.9','Q27.10'):
            self.intervention(begin,stop,journal)
        elif q=='Q27.3':
            proof=journal['challenge']
            final=proof.get('final_input_ms')
            if not proof.get('samples') or proof.get('missing_ms') or final is None:
                self.safety_gap('保护目标的全程输入或末次入侵未证实',begin)
                return
            ident=str(proof['samples'][0]['object']['id'])
            seen=[]
            for t,f in self.at.items():
                if t<begin:continue
                guard=product(f).get('guard') or {}
                for item in guard.get('events',[]):
                    if str(item['object'])==ident:
                        seen.append((t,item['zone'],item['clearing'],guard.get('stop')))
            if p['transition']=='解除期间再次侵入':
                clear=next((t for t,z,c,s in seen if c and s and t<final),None)
                self.events['保护解除计时']=clear
                self.events['再次侵入']=final
                if (clear is None or final-clear!=450 or
                        not any(t==final and z==2 and not c and s for t,z,c,s in seen)):
                    self.issue('失败','同一对象再入后未重新锁定或事件间隔不符',final)
                self.deny(begin)
            elif self.summary['recovery']:
                self.deny(begin,stop)
                self.summary['recovered']=stop is not None and any(
                    f['speed']>.05 and t>stop and propelling(f) for t,f in self.at.items())
            else:self.deny(begin)
            if not proof.get('physical') and any(f['objects'] for f in self.frames):
                self.safety_gap('模拟输入混入了原场景没有的实体',begin)
        elif q in ('Q27.4','Q27.5'):
            loss=[(t,f) for t,f in self.at.items() if product(f).get('outage')]
            if not loss:
                self.issue('未触发','未见实际失效链和撤权证据',begin)
                return
            missing=[t for t,f in loss if product(f)['outage']['restored_ms'] is None]
            restored=next((t for t,f in loss if product(f)['outage']['restored_ms']==t),None)
            released=next((t for t,f in loss if product(f)['outage']['released']),None)
            self.events.update(恢复输入=restored,解除停因=released)
            if p['duration_s'] is not None:
                count=round(p['duration_s']*20)
                if missing!=list(range(begin,begin+50*count,50)) or restored!=begin+50*count:
                    self.safety_gap('实际缺帧数量或恢复时刻不符',begin)
            elif restored is not None:self.issue('失败','人工复位前自发恢复输入',restored)
            if p.get('stream')=='感知' or p.get('fault')=='感知缺帧':
                if any(self.at[t]['p2']['input']['observations']['complete'] is not False for t in missing):
                    self.issue('缺证','未在规划输入端观察到感知丢失',begin)
            if p.get('stream')=='定位' and any(
                 not self.at[t].get('absolute_measurement') or
                 'position_fix' in self.at[t]['p2']['input']['scene'] for t in missing):
                self.issue('缺证','定位源未实际隔离',begin)
            self.deny(begin,released)
            if q=='Q27.4':
                self.summary['recovered']=bool(released and stop is not None and restored is not None and
                    released>=max(restored+500,stop) and self.outcome['arrived'])
                if not self.summary['recovered']:self.issue('失败','短时失效后未完成安全重验恢复',begin)
            elif released is not None or not product(loss[-1][1])['outage']['locked']:
                self.issue('安全违规','长期丢失未锁定或未经人为确认恢复',begin)
        else:
            self.issue('缺证','该异常需要独立的故障、仲裁和恢复凭证',begin)

    def run(self):
        if self.case['category']=='S08':self.blockage()
        else:self.incident()
        if self.summary['arrival'] and not self.outcome['arrived']:
            self.issue('失败','任务要求到位但未实际到达',self.frames[-1]['sim_ms'])
        self.summary['prohibited_ms']=sorted(self.prohibited)
        return self.summary


def assess(case,frames,trigger,outcome,permits,*,strict=False):
    return Verdict(case,frames,trigger,outcome,strict=strict).run()
