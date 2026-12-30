"""Two simulated positioning sources driven by current S measurements.

NAV requests a mode. This adapter can refuse, delay or supply a degraded sample;
neither site membership nor a T100 entering a polygon constitutes an ACK.
"""
from copy import deepcopy
import math
from formal import require
from ..scenarios import STEP, header


def configuration(case):
    p=case['condition']['params']
    edge=p.get('edge','入区')
    x=case['positions']['start']['pose'][0]
    return dict(boundary_x_m={'入区':180.,'离区':210.,'区内起步':x}[edge],edge=edge,
                mode=p.get('mode','停车切换'),target_source=p.get('target_source','室内'),
                correct_initial_mode=p.get('correct_initial_mode'),failure=p.get('failure'))


def _zone(key,here,last,target,rolling):
    # 'first' includes LD's existing 30 cm stop-point tolerance. The signed
    # physical boundary remains 'here'. Station zero is the measured start.
    return dict(kind='localization',id=key,first_s=here if rolling else max(0.,here-.30),
                last_s=last,target_mode=target,moving_switch=rolling,wait_ms=0,
                stops=[] if rolling else [dict(id=key+'_stop',s=here)])


def _source(mode,ms,frame,*,jump=False,quality=True):
    # Separate frames for the two *simulated* sources. The indoor pose uses
    # the 30 m test area's own origin. Neither is an external hardware fix.
    a,b=(180.,370.) if mode=='indoor' else (0.,0.)
    x=frame['x']-a+(2. if jump else 0.)
    y=frame['y']-b
    return dict(mode=mode,source_ms=ms,origin=[a,b],local_pose=[x,y,frame['yaw']],
                map_pose=[a+x,b+y,frame['yaw']],quality=quality,simulated=True)


class Localization:
    def __init__(self,case,context):
        self.enabled=case['clause'] in ('Q27.1','Q27.2')
        if not self.enabled: return
        self.context=deepcopy(context)
        self.config=cfg=configuration(case)
        self.start=case['positions']['start']['pose'][0]
        self.end=case['positions']['goal']['pose'][0]
        # Verify against actual S polygons, including the orientation of
        # the GPS complement. The central band has no GPS polygon.
        areas=case['program']['elements']
        for name,a,b in [('q27_west',150.,180.),('q27_east',210.,250.)]:
            item=areas[name]
            require(item['kind']=='location' and item['mode']=='gps' and
                    item['points']==[[a,367.],[b,367.],[b,373.],[a,373.]],'定位区地图不匹配')
        self.active='indoor' if cfg['correct_initial_mode'] is True else 'outdoor'
        self.target={'入区':'q27_enter','区内起步':'q27_start','离区':'q27_exit'}[cfg['edge']]
        rolling=cfg['mode']=='行驶中切换'
        self.zones=[]
        if self.start<180.:
            self.zones.append(_zone('q27_enter',180.-self.start,210.-self.start-.31,'indoor',rolling))
        elif self.active!='indoor':
            self.zones.append(_zone('q27_start',0.,210.-self.start-.31,'indoor',False))
        self.zones.append(_zone('q27_exit',210.-self.start,self.end-self.start,'outdoor',rolling))
        self.lookup={z['id']:z for z in self.zones}
        self.sent={}
        self.switch_region=None
        self.held=[]
        self.previous=-STEP
        self.still=None

    def _receive(self,request,ms,frame,previous,trace):
        uid=request['request']
        if uid in self.sent:
            require(request==self.sent[uid],'重复请求改变身份或截止时刻')
            return
        self.sent[uid]=deepcopy(request)
        region=request['region']
        zone=self.lookup.get(region)
        require(zone and request['context']==self.context and uid and type(request['visit']) is int and
                request['visit']>0 and request['direction'] in (-1,1) and
                request['rolling'] is zone['moving_switch'] and request['mode']==zone['target_mode'] and
                0<=request['begin_ns']<ms*1000000 and request['deadline_ns']>request['begin_ns'],
                '定位请求、切换区或时钟不匹配')
        self.switch_region=region
        trace['request']=deepcopy(request)
        allowed=True
        if not request['rolling']:
            receipt=frame.get('execution_receipt') or {}
            h=receipt.get('header') or {}
            permission=previous.get('permission') or {}
            allowed=(self.still is not None and ms-STEP-self.still>=1000 and
                     abs(frame['x']-self.start-zone['stops'][0]['s'])<=.30 and
                     receipt.get('accepted') is True and receipt.get('stopped') is True and
                     receipt.get('grant')==permission.get('grant') and
                     h.get('context')==self.context and h.get('instance')==self.context['task'] and
                     h.get('source')=='c1' and h.get('stamp_ms')==ms-STEP and h.get('expires_ms',-1)>ms)
        kind=self.config['failure'] if region==self.target else None
        trace['eligibility']='verified' if allowed else 'physical_stop_or_receipt_missing'
        if kind=='超时':
            trace['withheld']='timeout'
            return
        at=(request['deadline_ns']//(STEP*1000000)+1)*STEP if kind=='迟到回执' else ms
        self.held.append((at,deepcopy(request),kind,allowed))
        trace['scheduled_ms']=at

    def add(self,ms,frame,scene,previous_decision):
        if not self.enabled: return
        require(ms==self.previous+STEP and frame['sim_ms']==ms and
                all(type(frame[k]) in (int,float) and math.isfinite(frame[k])
                    for k in ('x','y','yaw','speed')),'定位输入缺帧或非有限')
        require('localization' not in scene,'定位回执残留或重复')
        self.previous=ms
        if abs(frame['speed'])<=.05:
            if self.still is None: self.still=ms
        else:
            self.still=None
        scene.setdefault('zones',[]).extend(deepcopy(self.zones))
        expected='indoor' if 180.<=frame['x']<210. else 'outdoor'
        trace=frame['localization']=dict(source='S/Q27 simulated positioning',simulated=True,
              ms=ms,measured_x=frame['x'],geometric_mode=expected,active_before=self.active,
              low_since_ms=self.still,request=None,reply=None,target=self.target)
        previous=previous_decision or {}
        pending=((previous.get('product') or {}).get('localization') or {}).get('pending')
        if pending:
            self._receive(pending,ms,frame,previous,trace)
        ready=[q for q in self.held if q[0]<=ms]
        if ready:
            entry=min(ready,key=lambda q:q[0])
            self.held.remove(entry)
            _,request,issue,eligible=entry
            candidate=_source(request['mode'],ms,frame,jump=issue=='位置跳变',quality=issue!='质量不足')
            measurement=math.dist(candidate['map_pose'][:2],(frame['x'],frame['y']))
            jump=measurement>1.e-6
            ack=eligible and issue!='失败'
            if issue=='错误访问回执':
                request['visit']+=1
            current=(ms*1000000<request['deadline_ns'] and request==pending)
            if ack and current and candidate['quality'] and not jump:
                self.active=request['mode']
            response=dict(header=header(self.context,'localization',ms,ms//STEP+1),
                          request=request,acknowledged=ack,confirmed=ack,
                          quality=candidate['quality'],jump=jump,
                          actual_mode=request['mode'] if ack else self.active)
            scene['localization']=response
            trace.update(reply=deepcopy(response),candidate=candidate,defect=issue,
                         residual_m=measurement,current=current)
        zone=self.lookup.get(self.switch_region)
        trace.update(active_mode=self.active,active_sample=_source(self.active,ms,frame),
                     switch_region=self.switch_region,moving_switch=bool(zone and zone['moving_switch']))
