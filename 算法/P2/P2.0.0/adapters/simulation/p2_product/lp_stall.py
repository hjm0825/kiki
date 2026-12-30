"""S09 combined fault. Only the command schedule is scripted.

The planner child misses a real deadline. The second stimulus is an S
perception input, separate from the unmodified simulator world and sensor.
The control receipt, late packet, measured speed and pose come from their
respective producers, never from the event schedule.
"""
from copy import deepcopy
from math import cos, sin

from .scenarios import STEP, digest, header, pose, vehicle

CID='fb65b373a90ce1c4c9e528a7d2c3e5e6136f2da6ff9e79c1067011f173462248'
SOURCE='S.Q27.10.perception-v1'
OBJECT='Q27.10/red/1'


def matches(case):
    if case.get('cid')!=CID:
        return False
    if not (case.get('category')=='S09' and case.get('clause')=='Q27.10'
            and case.get('slot') in (4018,4019,4020) and case.get('rep')==case['slot']-4017
            and case.get('source')=='P2-Q28-R1' and not case.get('supplement')
            and case.get('step_ms')==STEP and case.get('external_ops')==['compound_fault']
            and digest(case['condition'])==CID and case.get('objects')==[]
            and not case['program'].get('events') and not case['program'].get('p2_world')
            and case['condition']['params']['first']=='规划超时'
            and case['condition']['params']['second']=='红区'):
        raise ValueError('超时叠加红区的冻结输入、场景或触发身份不符')
    return True


class Stimulus:
    def __init__(self,case,context):
        if not matches(case):
            raise ValueError('本场景不得提出 LP 超时请求')
        self.context=context
        self.begin=None
        self.target=None

    def before(self,ms,frame,request,obs,scene,previous):
        if request and request['action']=='compound_first':
            proc=previous['product']['lp_instance']
            tr=previous.get('trajectory') or {}
            if not (self.begin is None and previous['permission']['move'] and
                    tr.get('grant')==previous['permission']['grant'] and
                    tr['header']['expires_ms']>ms and any(pt['speed']>0 for pt in tr['points'])
                    and proc['timeout']['state']=='ready' and proc['reply_seq']==ms//STEP and
                    proc['online'] and proc['plans'] and frame['speed']>.05):
                raise ValueError('超时前未证实有效运动解、控制权或真实运行实例')
            self.begin=ms
            scene['lp_block']=True
        if self.begin is None or ms<=self.begin:
            return
        if ms==self.begin+STEP:
            if not request or request['action']!='compound_second':
                raise ValueError('缺少第二个独立感知请求')
            # Fixed in the map from the first detection. Do not follow
            # the vehicle or copy a requested zone into the guard output.
            d=vehicle()['front']+.25+.420
            yaw=frame['yaw']
            self.target=dict(id=OBJECT,kind='pedestrian',length=.5,width=.5,vx=0.,vy=0.,
                             dynamic=True,pose=pose(frame['x']+d*cos(yaw),frame['y']+d*sin(yaw),yaw))
        if not (self.target and obs==frame['sensor_input'] and obs['complete'] is True
                and obs['objects']==[] and obs['header']==header(self.context,'perception',ms,ms//STEP+1)):
            raise ValueError('当前感知过期、含其他障碍或不属于本次试验')
        # IncidentIO receives a shallow copy. Replace the list in that copy only.
        if obs is frame['sensor_input']:
            raise ValueError('拒绝修改原传感器样本')
        obs['objects']=[deepcopy(self.target)]
        frame['challenge']=dict(source=SOURCE,physical=False,source_ms=ms,first_ms=self.begin+STEP,
                                object=deepcopy(self.target))

    def after(self,ms,frame,decision,control,owner):
        if self.begin is None or ms not in (self.begin,self.begin+STEP):
            return
        p=decision['permission']
        info=decision['product']
        timeout=info.get('lp_instance',{}).get('timeout',{})
        if (p['move'] or decision.get('trajectory') is not None or control['throttle']!=0.
                or control['brake']!=1. or timeout.get('state')!='pending' or
                timeout.get('at_ms')!=self.begin or not any(
                    i['reason']=='lp_worker_timeout' and not i['cleared'] and i['level']==2
                    and i['since_ns']==self.begin*1000000 for i in info.get('interlocks',[]))):
            return
        common=dict(receipt=deepcopy(control['receipt']),grant=p['grant'],pid=timeout['pid'],
                    expired_ns=timeout['expired_ns'],decision=p['reason'])
        if ms==self.begin:
            lp=info.get('lp') or {}
            if (lp.get('request_stop') is True and lp.get('accepted') is False
                    and p['reason']==lp.get('reason')=='lp_worker_timeout'):
                owner.reply('compound_first',ms,True,'lp_worker_timeout',dict(common,lp=deepcopy(lp)))
            return
        guard=info.get('guard') or {}
        if (p['reason']=='red_intrusion' and guard.get('valid') is True and guard.get('emergency') is True
                and guard.get('stop') is True and guard.get('wait_level')==1
                and any(e['object']==OBJECT and e['zone']==3 for e in guard['events'])):
            owner.reply('compound_second',ms,True,'red_brake_received',
                        dict(common,guard=deepcopy(guard),input=deepcopy(frame['challenge'])))
