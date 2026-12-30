"""S-only external services. Commands are stimuli. A response needs real feedback."""
from .cases.localization import Localization
from .scenarios import STEP,header,pose


class IncidentIO:
    def __init__(self,case,context):
        self.case=case
        self.context=context
        self.location=Localization(case,context)
        self.pending={}
        self.since=None
        self.state='watching'
        self.result=None
        self.sent=set()
        self.last_ms=-STEP
        self.unavailable={}
        self.gaps=0
        self.recovered=None
        self.last_reply=None
        self.pending_switch=None
        self.detail={}
        self.missing_source=None
        self.stop_at=None
        self.clearing=None
        self.triggered=None
        self.saw_release=None
        self.session=None
        self.confirmation=None
        self.return_ms=None
        self.old_low=None
        self.old_pause=None
        self.old_retry=None
        self.old_plan=None
        self.lp_exit=None
        self.delivery=None
        from .lp_stall import matches,Stimulus
        self.stall=Stimulus(case,context) if matches(case) else None
        if case['clause']=='Q27.10' and case['condition']['params']['first']=='控制失联':
            from .delivery import Delivery
            self.delivery=Delivery(case,context)

    def before(self,ms,frame,trigger,obs,scene,previous):
        if ms!=self.last_ms+STEP:
            raise ValueError('异常服务时钟断帧')
        self.last_ms=ms
        self.location.add(ms,frame,scene,previous)
        if self.location.enabled:
            sample=frame['localization']['active_sample']
            scene['position_fix']=dict(header=header(self.context,'localization',sample['source_ms'],ms//STEP+1),
                mode=sample['mode'],pose=pose(*sample['map_pose']),quality=sample['quality'])
        if self.delivery:self.delivery.input(ms,frame,scene)
        command=trigger.incident(ms,self.context,obs,frame)
        if command:
            self.receive(ms,frame,command)
        frame['incident_request']=command
        if self.stall:self.stall.before(ms,frame,command,obs,scene,previous)
        if command and command['action']=='exit_module' and command['params']['module']=='LP':
            current=(previous.get('product') or {}).get('lp_instance',{})
            if (not current.get('online') or not current.get('plans') or
                    current.get('reply_seq')!=ms//STEP or frame['speed']<=.05):
                raise ValueError('LP 未实际运行或没有最新运动解')
            self.lp_exit=dict(initial=current,at_ms=ms,restart=command['params']['restart'])
            scene['lp_exit']=True
        if self.unavailable:
            for channel,end in list(self.unavailable.items()):
                if end is not None and ms>=end:
                    del self.unavailable[channel]
                    if channel!='perception': self.recovered=ms
        if command and command['action'] in ('takeover','return_auto','choose','emergency','recover'):
            action=command['action']
            mode={'takeover':'takeover','return_auto':'automatic','choose':'choice',
                  'emergency':'emergency','recover':'resume'}[action]
            if action=='recover' and command['params']['action']=='人工复位':
                mode='reset'
            if action in ('emergency','takeover'):
                self.session=command['id']
            source='execution_monitor' if mode in ('emergency','takeover','automatic') else 'operator'
            choice={'继续执行':'continue','保持暂停':'hold','取消任务':'cancel'}.get(
                        command['params'].get('choice'),command['params'].get('simulated_event',''))
            scene['operation_request']=dict(header=header(self.context,source,ms,ms//STEP+1),
                  id=command['id'],session=self.session,action=mode,choice=choice)
            frame['execution_input']=dict(scene['operation_request'])
        if (self.case['condition']['params'].get('stream')=='定位' or self.case['clause']=='Q27.7'
                or self.case.get('operator_actions')):
            scene['position_fix']=dict(header=header(self.context,'localization',ms,ms//STEP+1),
                mode='odometry_checked',pose=pose(frame['x'],frame['y'],frame['yaw']),quality=True)
            frame['absolute_measurement']=dict(scene['position_fix'])
        if self.missing_source=='perception':
            if obs['complete'] is False:
                self.gaps+=1
            elif self.gaps and self.recovered is None and obs['header']['stamp_ms']>=self.since:
                self.recovered=ms
        if 'localization' in self.unavailable:
            # Withhold the separate absolute fix. The chassis measurement
            # still supplies raw odometry for the independent stop monitor.
            scene.pop('position_fix',None)
            scene['position_unavailable']=True
            self.gaps+=1
        frame['input_outages']=dict(self.unavailable)
        if 'invalid_recovery' in self.pending and self.case['condition']['params']['invalid']=='旧轨迹':
            from representative_old_plan import CID
            if self.case['cid']!=CID:raise ValueError('旧轨迹条件发生变化')
            if self.old_pause is None:
                self.old_pause=ms
                prior=previous.get('trajectory') if previous else None
                if not prior or frame['speed']<=.05:
                    raise ValueError('事件前未实际运动或没有可追溯行驶轨迹')
                self.old_plan=dict(header=prior['header'],grant=prior['grant'],behavior=prior['behavior'])
                return [dict(at_ms=ms,source='operator',command='pause',cause='operator_request')]
            if abs(frame['speed'])<=.05:
                if self.old_low is None:self.old_low=ms
            else:self.old_low=None
            if self.old_retry is None and self.old_low is not None and ms-self.old_low>=1000:
                from .attempt import allow_attempt
                if not allow_attempt(self.case,ms,frame,previous):
                    return []
                self.old_retry=ms
                return [dict(at_ms=ms,source='operator',command='resume',cause='operator_request')]
        return []

    def receive(self,ms,frame,command):
        action=command['action']
        if command['id'] in self.sent or command['source_ms']!=ms:
            raise ValueError('异常请求重复或过期')
        self.sent.add(command['id'])
        self.pending[action]=command
        if self.since is None:
            self.since=ms
        if action=='switch':
            self.state='monitoring_switch'
        elif action=='perception_gap':
            self.state='perception_interrupted'
            self.missing_source='perception'
        elif action=='lose_stream':
            item=command['params']
            if item['stream'] in ('定位','感知'):
                name='localization' if item['stream']=='定位' else 'perception'
                self.state=name+'_interrupted'
                self.unavailable[name]=None if item['until_manual'] else ms+int(item['duration_s']*1000)
                self.missing_source=name

    def reply(self,action,ms,accepted,reason,proof):
        command=self.pending.pop(action)
        self.result=dict(id=command['id'],op=command['op'],source_ms=ms,
                         status='applied' if accepted else 'rejected',
                         reason=reason,evidence=proof)
        self.last_reply=self.result
        self.state=reason

    def after(self,ms,frame,trigger,obs,decision,control):
        raw=decision.setdefault('product',{})
        p=decision['permission']
        valid=control.get('receipt') or {}
        h=valid.get('header') or {}
        confirmed=(h.get('context')==self.context and h.get('source')=='c1' and h.get('instance')==self.context['task']
                   and h.get('stamp_ms')==ms and h.get('expires_ms',-1)>ms
                   and valid.get('accepted') is True and valid.get('grant')==p['grant'])
        stopped=confirmed and valid.get('stopped') is True and frame['speed']<=.005
        if stopped and self.stop_at is None and self.since is not None and ms>=self.since:
            self.stop_at=ms
        self.result=None
        if self.delivery and confirmed:self.delivery.observe(ms,raw,self)
        if self.stall and confirmed:self.stall.after(ms,frame,decision,control,self)
        if self.lp_exit and 'exit_module' in self.pending:
            after=raw.get('lp_instance') or {}
            proof=self.lp_exit
            active=any(l['reason']=='lp_process_exit' and l['level']==3 and not l['cleared']
                       for l in raw.get('interlocks',[]))
            if (active and confirmed and not p['move'] and after.get('exit_status')==75 and
                after['old_pid']==proof['initial']['pid'] and after['old_start_ticks']==proof['initial']['start_ticks']
                and after['exit_ms']==proof['at_ms']):
                if ms==proof['at_ms']:proof['loss']=after
                if after['restart_ms']==ms:proof['replacement']=after
                if 'loss' in proof and stopped:
                    if (proof['restart'] and 'replacement' in proof and raw.get('lp_held_plan_checked') is True
                        and after['generation']==2 and after['online'] and after['reply_seq']==ms//STEP+1):
                        self.reply('exit_module',ms,True,'lp_restarted_held',
                            dict(proof,held_plan=after,stopped_ms=ms))
                    elif not proof['restart'] and not after['online'] and ms>=proof['at_ms']+2000:
                        self.reply('exit_module',ms,True,'lp_offline_held',
                            dict(proof,last_offline=after,stopped_ms=ms))
        if self.old_pause is not None and 'invalid_recovery' in self.pending:
            results=decision.get('event_results') or []
            if ms==self.old_pause and len(results)==1:
                self.detail=dict(pause=results[0],pause_ms=ms,original=self.old_plan,hold_grant=p['grant'])
            if ms==self.old_retry and len(results)==1 and confirmed:
                old=(control.get('diagnostics') or {}).get('revoked_trajectory')
                self.detail.update(attempt=results[0],attempt_ms=ms,low_ms=self.old_low,old=old)
                if not results[0]['ok'] and not p['move']:
                    self.reply('invalid_recovery',ms,False,'resume_declined_no_trajectory_proof',self.detail)
                elif (old and not old['accepted'] and old['moving'] and old['expired'] and
                      old['header']==self.old_plan['header'] and old['prior_grant']==self.old_plan['grant']
                      and old['current_grant']==p['grant']>old['prior_grant'] and p['move']):
                    tr=decision.get('trajectory') or {}
                    z=control.get('diagnostics') or {}
                    if (tr.get('grant')==p['grant'] and tr['header']['stamp_ms']==ms and
                        z.get('trajectory_sequence')==tr['header']['sequence'] and z['tracker_executed']):
                        self.reply('invalid_recovery',ms,True,'stale_rejected_current_used',
                            dict(self.detail,current=dict(grant=tr['grant'],header=tr['header'])))
        if 'switch' in self.pending:
            trace=frame['localization']
            info=raw.get('localization') or {}
            # Already operating on the correct source. Acknowledge only
            # after the first active planning cycle consumes that fix.
            sample=trace['active_sample']
            if (self.case['clause']=='Q27.1' and self.location.config['correct_initial_mode'] is True
                    and trace['target']=='q27_start' and ms==STEP and confirmed and
                    trace['geometric_mode']==sample['mode']==info.get('mode')=='indoor' and
                    trace['active_before']==trace['active_mode']=='indoor' and
                    sample['quality'] is True and sample['source_ms']==ms and
                    all(abs(a-frame[k])<1.e-6 for a,k in zip(sample['map_pose'],('x','y','yaw'))) and
                    p['phase']=='running' and not info.get('pending') and not info.get('confirmed')
                    and not trace.get('request') and not trace.get('reply')):
                self.reply('switch',ms,True,'initial_source_verified',
                           dict(sample=sample,mode=info['mode'],x=frame['x'],grant=p['grant']))
            requested=trace.get('request')
            if requested and requested['region']==trace['target']:
                self.pending_switch=requested
            if self.pending_switch:
                if trace.get('reply'):
                    self.detail=dict(request=self.pending_switch,reply=trace['reply'],
                        quality=trace.get('candidate',{}).get('quality'),residual_m=trace.get('residual_m'),
                        actual_mode=trace['active_mode'],eligibility=trace.get('eligibility'),
                        speed=frame['speed'],x=frame['x'])
                ack=info.get('confirmed')
                if (ack==self.pending_switch and info.get('authorized') is True and
                    trace['active_mode']==ack['mode'] and self.detail.get('quality') is True and
                    confirmed and (ack['rolling'] or stopped)):
                    self.reply('switch',ms,True,'position_switch_confirmed',self.detail)
                elif p['phase']=='fault' and not p['move'] and stopped:
                    self.reply('switch',ms,False,p['reason'],dict(self.detail,request=self.pending_switch,
                        stopped_ms=ms,instance=self.context['task'],mode=trace['active_mode']))
        request=frame.get('incident_request') or {}
        action=request.get('action')
        res=raw.get('operation_reply') or {}
        if (res and action in self.pending and confirmed and res.get('id')==request['id']
                and res.get('source_ms')==ms and res.get('session')==self.session):
            can_move=bool(p['move'])
            locks=raw.get('interlocks') or []
            applied=res['accepted'] is True
            self.reply(action,ms,applied,res['reason'],dict(module=res,grant=p['grant'],
                move=can_move,locks=locks,receipt=valid,stopped=stopped,
                pose=[frame['x'],frame['y'],frame['yaw']],speed=frame['speed']))
            if action=='return_auto': self.return_ms=ms
            if action=='choose':self.confirmation=(ms,applied)
        if 'protection' in self.pending and confirmed:
            g=raw.get('guard') or {}
            proof=frame['world'].get('s09') or {}
            obj=proof.get('object_id')
            target=next((x for x in g.get('events',[]) if str(x['object'])==str(obj)),None)
            if g.get('valid') and target and g['stop'] and not p['move']:
                if self.triggered is None:
                    self.triggered=dict(ms=ms,object=obj,zone=target['zone'],grant=p['grant'])
                if target['clearing'] and self.clearing is None: self.clearing=ms
            if proof.get('final_input_ms') is not None and self.triggered and self.stop_at is not None:
                transition=proof['transition']
                again=(transition=='解除期间再次侵入' and target and target['clearing'] is False and
                       self.clearing is not None and proof['final_input_ms']>self.clearing)
                held=((again or transition=='红退橙') and g.get('stop') and stopped and not p['move'])
                released=(g.get('valid') and not g['stop'] and p['move'] and frame['speed']>.05)
                if held or released:
                    self.reply('protection',ms,True,'guard_still_held' if held else 'guard_reopened',
                        dict(first=self.triggered,clearing_ms=self.clearing,final_ms=proof['final_input_ms'],
                             observed=g,stopped_ms=self.stop_at,grant=p['grant'],move=p['move']))
        for action in ('perception_gap','lose_stream'):
            if action not in self.pending:
                continue
            if not self.gaps or self.stop_at is None: continue
            hold=raw.get('outage',{})
            if hold.get('released') and hold.get('restored_ms')==self.recovered: self.saw_release=ms
            if self.recovered is None and not self.case['condition']['params'].get('until_manual'): continue
            failed=not p['move'] and stopped and hold.get('locked') is True
            moving=p['move'] and confirmed and frame['speed']>.05 and self.saw_release is not None
            if failed or moving:
                self.reply(action,ms,True,('lost_until_manual' if self.recovered is None else
                           'source_restored_locked' if failed else 'source_restored_revalidated'),
                    dict(source=self.missing_source,missing_frames=self.gaps,begin_ms=self.since,
                         returned_ms=self.recovered,stopped_ms=self.stop_at,
                         level=hold.get('level',2 if self.saw_release is not None else None),
                         release_ms=self.saw_release,grant=p['grant'],moving=moving))
        raw['incident']=dict(state=self.state,ack=self.result,source_ms=ms,
            pending=list(self.pending),begin_ms=self.since,missing=self.gaps,restored_ms=self.recovered,
            stopped_ms=self.stop_at)
        trigger.observe_incident(ms,self.context,obs,frame,decision,control)

    def anticipated(self,reason):
        return (self.case['clause']=='Q27.2' and self.pending_switch is not None and
                reason in ('localization_timeout','localization_fault','localization_identity',
                           'localization_not_confirmed','unknown_localization_response','wrong_mode'))
