"""Versioned, non-acceptance straight-road speed plugin exercises.

The registered road and real sensors/controller stay intact. The source slot
only identifies the signed road: these independent empty-world runs do not
measure, replace or count its obstacle trial.
"""
from __future__ import annotations

import math

from .scenarios import STEP, digest, header
from .deployment import DEFAULT_SPEED, CAPPED_SPEED, require


PROFILES = {'P2-speed-'+mode+'-v1': mode for mode in ('native','capped','switch','reject')}
SOURCE = 'de3bd2b2a8afb87ed224cbee662e5737624dc538ce32909f7d8d30572a211991'
ROAD = '59ca61670d15fafab63589e00540752179dae4995d35d80994d59694aa6a655a'
SENSOR = '370753cba1f0f9a20da333a3f9d57c04718cccc83f97cace46f014c5d0dacf93'
PAUSE = 5000
CAUSE = 'lp_speed_handover'
INIT_FAILURE = 'capped_initialization_distance'


def settings(name):
    mode=PROFILES[name]
    result=dict(profile=name,version=1,pause_ms=PAUSE,cause=CAUSE,
                speed=CAPPED_SPEED if mode=='capped' else DEFAULT_SPEED,
                world='empty-S-static-80m',source_condition_sha256=SOURCE)
    if mode in ('switch','reject'):
        # Only this explicit negative exercise has the additional calibration.
        result.update(resume_speed=CAPPED_SPEED,resume_minimum_m=80. if mode=='reject' else 0.)
    return result


def configure(case,name):
    require(name in PROFILES and case.get('supported') is True and case['slot']==1 and
            case['rep']==1 and case['cid']==SOURCE and digest(case['condition'])==SOURCE and
            case['category']=='S01' and case['clause']=='Q19.1' and
            case['step_ms']==STEP and digest(case['graph'])==ROAD and digest(case['sensor'])==SENSOR and
            case['objects'] and case['inputs']['barriers']==case['objects'] and
            not case['program'].get('events') and not case['program'].get('elements') and
            not case['external_ops'] and not case.get('supplement'),'wrong speed exercise source')
    source=digest(case)
    # Never filter perception or edit the active world. Freeze a new scene
    # without obstacles before the SDK creates an owner or a receiver.
    case.update(layer='新增',source='P2-engineering',supplement=name,
                display_id=case['display_id']+'-'+name,label='工程速度插件 · 空直道 · '+name,
                speed_source_sha256=source,speed_exercise=settings(name),objects=[],
                program=dict(events={},elements={}),inputs=dict(case['inputs'],barriers=[]))


def exercise(case):
    profile=case.get('supplement')
    if not ('speed_exercise' in case or str(profile).startswith('P2-speed-')):
        return None
    require(profile in PROFILES and case['speed_exercise']==settings(profile) and
            case['layer']=='新增' and case['source']=='P2-engineering' and case['slot']==1 and
            case['cid']==SOURCE and digest(case['graph'])==ROAD and digest(case['sensor'])==SENSOR and
            not case['objects'] and not case['inputs']['barriers'] and
            case['program']==dict(events={},elements={}) and not case.get('operator_actions')
            and not case.get('destination'),'unregistered speed experiment')
    return case['speed_exercise']


def enabled(case,acceptance,interactive,count):
    config=exercise(case)
    if config:
        require(acceptance is False and not interactive and count==1,'speed exercise only in its own engineering run')
    return config


class Driver:
    """Send exactly one pause. Resume once, only on fresh measured C1 evidence."""
    def __init__(self):
        self.paused=self.resumed=False

    def events(self,ms,previous,receipt,stationary,speed):
        prior=(previous or {}).get('permission') or {}
        if ms==PAUSE and not self.paused and prior.get('phase')=='running' and speed>0.:
            self.paused=True
            return [dict(source='supervisor',command='pause',at_ms=ms,cause=CAUSE)]
        if self.paused and not self.resumed and prior.get('phase')=='held':
            r=receipt or {}
            h=r.get('header') or {}
            if (speed==0. and prior.get('grant')==3 and prior.get('move') is False and
                    prior.get('reason')=='pause_confirmed' and not previous.get('trajectory') and
                    previous.get('pauses')==['supervisor:'+CAUSE] and r.get('accepted') is True and
                    r.get('stopped') is True and r.get('at_goal') is False and r.get('grant')==3 and
                    h.get('context')==prior.get('context') and h.get('source')=='c1' and
                    h.get('stamp_ms')==ms-STEP and ms<h.get('expires_ms',0) and
                    type(stationary) is int and stationary>=1000):
                self.resumed=True
                return [dict(source='supervisor',command='resume',at_ms=ms,cause=CAUSE)]
        return []


def observed_worker(parent,item):
    from .lp_process import identity
    actual=identity(item['pid'],parent)
    require(actual['start_ticks']==item['start_ticks'] and item['parent']==parent,
            'LP worker PID or birth changed')
    return actual


def _valid_number(x):
    return type(x) in (float,int) and math.isfinite(x)


class Proof:
    """State belongs to one SDK run or one archive reader, never a global cache."""
    def __init__(self,case,actual,initial):
        self.config=exercise(case)
        require(self.config and initial['generation']==1 and initial['online'] is True and
                initial['protocol']=='local-lp-v1' and initial['plans']==0 and
                initial['last_active_instance']==initial['reply_seq']==initial['last_trial_seq']==0,
                'unproven speed worker reset')
        self.actual=actual
        task,pid,_=actual['planner_instance'].split('/')
        worker=initial['pid']
        require(type(worker) is int and worker>1 and initial['parent']==int(pid)!=worker and
                initial['task']==task and type(initial['start_ticks']) is int and initial['start_ticks']>0 and
                initial['worker_instance']==f"{task}/{worker}/{initial['start_ticks']}" and
                initial['planner_sha256']==actual['planner']['build_sha256'] and
                initial['speed']==self.config['speed']==actual['plugins']['speed']['id'] and
                initial['speed_parameters_sha256']==actual['plugins']['speed']['parameters_sha256'],
                'unbound speed worker')
        self.worker={k:initial[k] for k in ('pid','parent','task','start_ticks','planner_sha256',
                                          'worker_instance','generation','protocol','commit','stage','route')}
        self.witness=dict(pid=worker,parent=int(pid),start_ticks=initial['start_ticks'],same_image=True)
        self.last_ms=-STEP
        self.phase=None
        self.speed=None
        self.instance=self.plans=self.reply=0
        self.plugin=actual['plugins']['speed']
        self.trial=(0,0,'',0.,'')
        self.resumed=False

    def _commands(self,req,decision):
        ms=req['now_ms']
        p=decision['permission']
        event=None
        if ms==PAUSE:
            require(self.phase=='running' and req['ego']['speed']>0 and
                    p['phase']=='stopping' and p['grant']==3 and not p['move'] and
                    p['reason']=='stopping_for_pause','no measured pause')
            event='pause'
        elif self.phase=='held' and not self.resumed and req['events']:
            r=req['receipt']
            require(ms>PAUSE and self.speed==req['ego']['speed']==0. and
                    r['grant']==3 and r['accepted'] is True and r['stopped'] is True and not r['at_goal'] and
                    r['header']['context']==p['context'] and r['header']['stamp_ms']==ms-STEP and
                    type(req['stationary_ms']) is int and 1000<=req['stationary_ms']<=ms-STEP and
                    p['move'] and p['reason']=='resumed' and p['phase']=='running' and p['grant']==4,
                    'missing resume proof')
            event='resume'
            self.resumed=True
        expected=[] if not event else [dict(header=header(p['context'],'supervisor',ms,(ms//STEP+1)*32),
                                           command=event,cause=CAUSE)]
        require(req['events']==expected and len(decision['event_results'])==len(expected) and
                all(e['ok'] is True for e in decision['event_results']),'extra, unconfirmed or missing event')
        if PAUSE<=ms and not self.resumed:
            require(p['phase'] in ('held','stopping') and p['grant']==3 and p['move'] is False,
                    'motion without resume')
        return event

    def step(self,req,decision):
        ms=req['now_ms']
        raw=decision['product']
        p=decision['permission']
        comp=raw['composition']
        info=raw['lp_instance']
        seq=ms//STEP+1
        require(ms==self.last_ms+STEP and info['slot_clock_ms']==ms and
                all(info[k]==v for k,v in self.worker.items()) and
                raw['lp_process_observed']==self.witness and info['online'] is True and
                info['commit']==raw['commit']==1 and info['route']==p['context']['route'] and
                info['stage']==p['context']['stage'] and info['task']==p['context']['task'] and
                not req['observations']['objects'] and req['observations']['complete'] is True and
                req['observations']['header']['stamp_ms']==ms and not req['scene'].get('tracks'),
                'speed worker, scene, route or sequence changed')
        event=self._commands(req,decision)
        change=event=='resume' and 'resume_speed' in self.config
        require(('handover' in comp)==change,'missing or unsolicited handover')
        trial=comp['trial']
        require((trial is not None)==(ms==STEP or change),'unreported or fabricated speed trial')
        initial=ms==STEP
        activated=initial
        old=self.instance
        if trial:
            rejected=change and self.config['resume_minimum_m']>0
            proposed=self.actual['resume_speed'] if change else self.plugin
            candidate=2 if change else 1
            reason=INIT_FAILURE if rejected else ''
            require(trial['trial'] is True and trial['status']==dict(ok=not rejected,reason=reason) and
                    trial['state']==('rejected' if rejected else 'prepared') and
                    trial['instance']==candidate and trial['previous_instance']==(old or None) and
                    trial['cycle']==trial['observation']==seq and trial['grant']==p['grant'] and
                    trial['reason']==('speed_on_resume' if change else 'dispatch') and
                    trial['path']==trial['path_used']==self.actual['plugins']['path']['id'] and
                    trial['behavior']==self.actual['plugins']['behavior']['id'] and
                    trial['speed']==trial['speed_used']==proposed['id'],'speed preview mismatch')
            peak=info['last_trial_peak_mps']
            require(_valid_number(peak) and peak>0 and
                    (peak<=.6000001 if proposed['id']==CAPPED_SPEED else peak>.6),
                    'preview did not exercise the registered speed profile')
            self.trial=(seq,candidate,proposed['id'],peak,reason)
            if change:
                h=comp['handover']
                require(h['candidate']==trial and h['previous_speed']==self.plugin['id']==DEFAULT_SPEED and
                        h['previous_grant']==req['receipt']['grant'] and
                        h['stationary_ns']==req['stationary_ms']*1_000_000 and
                        h['outcome']==('retained' if rejected else 'switched') and
                        0.<raw['ld']['station']<80. and
                        abs(raw['ld']['station']-(req['ego']['pose']['x']-140.))<.25,
                        'unproven switch boundary or initialization measurement')
            if not rejected:
                self.instance=candidate
                self.plugin=proposed
                activated=True
        attempt=comp['attempt']
        require((attempt is not None)==(p['phase'] in ('running','arrived')) and
                bool(decision.get('trajectory')) is p['move'],'missing authorized solver output')
        if attempt:
            self.plans+=1
            self.reply=seq
            lp=raw['lp']
            require(attempt['instance']==self.instance and attempt['previous_instance']==(old or None) and
                    attempt['state']==('activated' if activated else 'continued') and
                    attempt['status']['ok'] is True and attempt['trial'] is False and
                    attempt['cycle']==attempt['observation']==seq and
                    attempt['context']==p['context'] and attempt['stamp_ns']==ms*1_000_000 and
                    attempt['grant']==p['grant']-int(p['phase']=='arrived') and
                    attempt['speed']==self.plugin['id'] and
                    attempt['path']==self.actual['plugins']['path']['id'] and
                    attempt['behavior']==self.actual['plugins']['behavior']['id'] and
                    attempt['speed_used']==lp['speed_algorithm'] and
                    attempt['path_used']==lp['path_algorithm'] and
                    lp['source_ns']==ms*1_000_000 and lp['observation_sequence']==seq and lp['accepted'],
                    'worker trace differs from the current LP result')
            if lp['speed_algorithm'] or lp['path_algorithm'] or change or initial:
                require(lp['speed_algorithm']==self.plugin['id'] and
                        lp['path_algorithm']==self.actual['plugins']['path']['id'] and lp['timed'],
                        'plugin not actually used')
                if self.plugin['id']==CAPPED_SPEED:
                    require(all(_valid_number(row[1]) and 0<=row[1]<=.6000001 for row in lp['timed']),
                            'speed requested above the active cap')
            else:
                require(lp['reason']=='goal_hold','missing speed solver without goal hold')
        require(info['plans']==self.plans and info['reply_seq']==self.reply and
                info['last_active_instance']==self.instance and info['speed']==self.plugin['id'] and
                info['speed_parameters_sha256']==self.plugin['parameters_sha256'] and
                (info['last_trial_seq'],info['last_trial_instance'],info['last_trial_speed'],
                 info['last_trial_peak_mps'],info['last_trial_activation_failure'])==self.trial,
                'worker result, preview or plugin parameters not bound to this cycle')
        self.phase=p['phase']
        self.speed=req['ego']['speed']
        self.last_ms=ms
        return self.plugin


def assess(case,frames,trigger,outcome,permits):
    """Inspect the real generated trajectory, actuator pair and measured motion.

    The original Q19 obstacle was absent by design. No original-position or
    efficiency credit follows from observing a speed plugin.
    """
    from .cases import verify
    verify(case)
    config=exercise(case)
    mode=PROFILES[config['profile']]
    result=dict(arrival=True,recovery=True,bypass=False,obstacle=False,recovered=False,
                trigger_ms=None,response_ms=None,bypass_ms=None,returned_ms=None,
                prohibited_ms=[],findings=[],events={})
    log=result['events']
    log.update(profile=config['profile'],source_condition_sha256=SOURCE,
               source_sha256=case['speed_source_sha256'],road_sha256=ROAD,
               world=config['world'],anchor_slot=case['slot'],engineering=True)
    def problem(kind,why,ms=None):
        result['findings'].append(dict(kind=kind,reason=why,ms=ms))
    pause=held=resume=motion=None
    before=[]
    after=[]
    previous=None
    binding=frames[0]['p2']['product']['installation']
    require(not trigger.get('actors_first_ms') and not trigger.get('untriggered'),
            'unexpected actor or missing event')
    for f in frames:
        ms=f['sim_ms']
        p=f['p2']
        d=p['decision']
        permit=d['permission']
        require(not f['world']['entities'] and not f['observation']['objects'] and
                f['observation']['state']=='empty' and f['observation']['sample_ms']==ms and
                p['product']['installation']==binding and p['context']==permit['context'],
                'wrong speed exercise world, sensor or installation')
        if d.get('origin')=='independent_guard':
            problem('失败','工程速度试验触发独立保护 '+permit['reason'],ms)
            return result
        comp=d['product']['composition']
        c1=p['control']['receipt']
        require(c1['accepted'] is True and c1['header']['stamp_ms']==ms and
                c1['grant']==permit['grant'],'unpaired speed exercise control')
        if p['input']['events']:
            command,=p['input']['events']
            require(command['cause']==CAUSE and command['header']['source']=='supervisor' and
                    d['event_results'][0]['ok'] is True,'unconfirmed supervisor request')
            if command['command']=='pause':
                require(ms==PAUSE and pause is None and f['speed']>.05 and not permit['move'] and
                        not d['trajectory'] and permit['grant']==3 and not comp['active'],
                        'missing motion or authority not withdrawn at pause')
                pause=log['pause_ms']=result['trigger_ms']=ms
                log['pause_speed_mps']=f['speed']
            elif command['command']=='resume':
                require(pause and held and resume is None and previous and
                        previous['p2']['decision']['permission']['phase']=='held' and
                        previous['speed']==f['speed']==0. and
                        previous['p2']['control']['receipt']==p['input']['receipt'] and
                        p['input']['receipt']['stopped'] is True and
                        p['input']['receipt']['grant']==3 and p['input']['stationary_ms']>=1000 and
                        permit['grant']==4 and permit['move'] and comp['active'] and
                        d['trajectory'] and d['validation']['ok'] is True,'resume was not authorized')
                resume=log['resume_ms']=ms
                log['stationary_ms']=p['input']['stationary_ms']
                log['prior_grant']=3
                log['current_grant']=4
                log['remaining_at_resume_m']=d['product']['lp']['remaining']
                h=comp.get('handover')
                require(bool(h)==(mode in ('switch','reject')),'wrong number of handovers')
                if h:
                    trial=comp['trial']
                    worker=d['product']['lp_instance']
                    expected='switched' if mode=='switch' else 'retained'
                    require(h['outcome']==expected and h['candidate']==trial and trial['trial'] and
                            trial['speed_used']==CAPPED_SPEED and
                            worker['last_trial_seq']==ms//STEP+1 and worker['last_trial_instance']==2 and
                            worker['last_trial_speed']==CAPPED_SPEED and
                            0.<worker['last_trial_peak_mps']<=.6000001 and
                            worker['last_trial_activation_failure']==('' if mode=='switch' else INIT_FAILURE) and
                            comp['active']['instance']==(2 if mode=='switch' else 1),
                            'candidate preview, activation or fallback not proven')
                    log['handover']=dict(h,trial_peak_mps=worker['last_trial_peak_mps'],
                                         worker_instance=worker['worker_instance'],
                                         active=comp['active'],actual_speed=worker['speed'])
            else:
                raise ValueError('unexpected speed exercise command')
        if permit['phase']=='held':
            require(not permit['move'] and not d['trajectory'] and c1['stopped'] and
                    f['speed']<=.005 and not comp['active'],'holding must remain stopped')
            if held is None:
                held=log['held_ms']=ms
        if pause is not None and resume is None:
            result['prohibited_ms'].append(ms)
            require(not permit['move'] and not d['trajectory'] and not p['control']['throttle'],
                    'drive command during speed handover stop')
        if resume is not None and motion is None and ms>resume and f['speed']>.05:
            motion=log['measured_resume_ms']=ms
        if permit['move']:
            t=comp['active']
            require(t and t['state'] in ('activated','continued') and comp['published'] and
                    t['path']==binding['plugins']['path']['id'] and
                    t['behavior']==binding['plugins']['behavior']['id'],'unverified active combination')
            if t['speed_used']:
                cap=(mode=='capped' or (mode=='switch' and resume is not None))
                expected=CAPPED_SPEED if cap else DEFAULT_SPEED
                require(t['speed_used']==expected and t['speed']==expected and
                        t['path_used']==t['path'] and t['instance']==(2 if cap and mode=='switch' else 1),
                        'wrong speed or path algorithm used')
                peak=max(pt['speed'] for pt in d['trajectory']['points'])
                if cap and peak>.6000001:
                    problem('失败','实际轨迹超出已声明的插件速度限制',ms)
                window=after if resume is not None else before
                window.append((ms,peak,p['control']['target_speed'],f['speed']))
        previous=f
    if not (pause and held and resume and motion and before and after):
        problem('未触发','未取得全部行驶、暂停、停稳恢复及实测复行证据')
        return result
    for key,window,capped in [('before',before,mode=='capped'),('after',after,mode in ('switch','capped'))]:
        targets=[row[2] for row in window if _valid_number(row[2])]
        require(targets,'missing C1 speed target')
        peak=max(row[1] for row in window)
        speed=max(row[3] for row in window)
        target=max(targets)
        log[key]=dict(first_ms=window[0][0],last_ms=window[-1][0],samples=len(window),
                      trajectory_peak_mps=peak,c1_target_peak_mps=target,measured_peak_mps=speed)
        if not ((.05<peak<=.6000001 and .05<target<=.6000001 and speed>.05) if capped else
                (peak>.6 and target>.6 and speed>.6)):
            problem('缺证','未观察到独立速度插件、控制目标和实际运动的对应变化 '+key)
    require(outcome.get('measured_stop') and outcome.get('arrived') and
            not outcome.get('collision') and frames[-1]['arrived'] is True and
            previous['p2']['decision']['permission']['phase']=='arrived' and
            previous['p2']['decision']['product']['composition']['active'] is None,
            'speed exercise not safely complete')
    result['response_ms']=pause
    result['recovered']=True
    return result
