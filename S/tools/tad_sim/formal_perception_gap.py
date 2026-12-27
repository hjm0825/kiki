"""Q27.4–5 感知中断输入与实录检查。模拟定位区只用于标注所处位置。"""
from collections import Counter
import json
import math
from types import SimpleNamespace

from adapter.editable_world import Owner,Receiver
from adapter.observation import Sensor
from adapter.scene_events import location_input
from adapter.sensor_config import factory
from formal import PLAN,digest,require
from formal_scene import BUNDLE
from pilot_events import _gap


def selected(row):
    p=row['params']
    return (row['clause']=='Q27.4' and p['fault']=='感知缺帧'
            or row['clause']=='Q27.5' and p['stream']=='感知')


def gap_draft(row):
    require(selected(row),'仅适用感知中断')
    p=row['params']
    duration=p['duration_s']
    require([p[k] for k in ('road_length_m','road_width_m','speed_limit_mps',
                             'switch_region_length_m','max_stopped_abs_speed_mps','stopped_hold_s')]
            ==[100,6,1.5,30,.05,1] and p['localization_sources']==['室外','室内'],'道路、定位或停车条件')
    if row['clause']=='Q27.4':
        require(type(duration) in (int,float) and duration in (.1,.5,1,2),'短时异常持续时间')
    else:
        require(duration in (5,None) and p['until_manual'] is (duration is None),'持续断流的恢复方式')
    area=dict(kind='location',mode='gps',points=[[180.,367.],[210.,367.],[210.,373.],[180.,373.]])
    command=dict(op='perception',ego='Ego_001',action='interrupt')
    if duration is not None:
        command['frames']=round(duration*20)
    event=dict(condition=dict(type='line',points=[[190.,367.],[190.,373.]]),
               actions=dict(interrupt=dict(command=command)))
    draft=dict(added=dict(q27_gps=area),events=dict(q27_gap=event))
    if duration in (.1,.5,2):
        require(_gap(row,150.,370.)==dict(barriers=[],draft=draft),'试跑与复查的布置不同')
    return draft


def check_observation(o,t,start,end,manual=False):
    """校验观察来源。未采样与一次真实的空观测分开。"""
    if start<=t<end:
        override=o.get('override') or {}
        require(o['state']=='interrupted' and o['capture'] is None and o['delivered_ms'] is None
                and not any(k in o for k in ('sample_ms','objects','cdr_zlib','recovered_delivery_ms'))
                and override.get('effective_ms')==start and override['command']['action']=='interrupt'
                and ('frames' not in override['command'] if manual
                     else override['command'].get('frames')==(end-start)//50)
                and override.get('remaining')==(None if manual else (end-t)//50),
                '中断期间仍有观测或倒计时不符')
    else:
        require(o['state']=='empty' and not o['objects'] and o['source']=='S' and
                not o['capture']['ids'] and o['capture']['ms']==o['sample_ms']==o['delivered_ms']==t
                and o['override'] is None,'空场新鲜观测')
        if t==end:
            require(o.get('recovery_ms')==o.get('recovered_delivery_ms')==t,'恢复后首个新样本')
    events=[(v['action'],v['effective_ms']) for v in o['transitions']]
    require(events==([('interrupt',t)] if t==start else [('recover',t)] if t==end else []),
            '中断或恢复次数、时刻')


def exercise(row,shape):
    """独立初始化。手动型在 5 s 后再多等一步，随后仅向离线传感器注入恢复。"""
    draft=gap_draft(row)
    program=dict(events=draft['events'])
    owner=Owner('gap_check',1,shape,[],[],program=program)
    receiver=Receiver('gap_check',1,program=program,shape=shape)
    sensor=Sensor(factory())
    require(sensor.config['hz']==20 and not sensor.config['delay_ms'],'核对所用采样频率和延迟')
    command=program['events']['q27_gap']['actions']['interrupt']['command']
    start=150
    end=start+50*command.get('frames',101)
    cuts=[]
    results=[]
    for t in range(0,end+101,50):
        state=SimpleNamespace(x=189.875+t/1000,y=370.,yaw=0.,speed=1.)
        require(location_input(draft['added'],state)['code']==2,'感知中断时位于模拟定位区内')
        packet=json.loads(json.dumps(owner.step(t,state,[],[],channels={'perception':sensor.apply},
                                                dispatch_ms=0),allow_nan=False))
        require(receiver.accept(t,packet,[],[],state,dispatch_ms=0)==[],'感知缺帧不生成实体')
        results.extend(packet['results'])
        if 'frames' not in command and t==end:
            require(not sensor.apply(t,'offline_recover',dict(op='perception',ego='Ego_001',action='recover')),
                    '显式恢复输入')
        sample,o=sensor.step(t,state,[])
        check_observation(o,t,start,end,manual='frames' not in command)
        if sample is None:
            cuts.append(t)
        else:
            require(sample.ms==t and not sample.objects,'传感器交付样本')
    require(len(results)==1 and not results[0]['error'] and results[0]['command']==command
            and results[0]['trigger_ms']==results[0]['effective_ms']==results[0]['dispatch_ms']==start
            and cuts==list(range(start,end,50)),'触发线、动作生效或中断步数')
    return dict(command=command,trigger_ms=start,first_fresh_ms=end,missed=len(cuts),
                recovery='自动' if 'frames' in command else '离线显式注入，未验证实机人工操作')


def preflight(site,rows,shape):
    ref=site.source.references['pilot_straight']
    require(site.bundle.identity==BUNDLE and 'pilot_straight' not in site.audit['issues']
            and ref['direction']==108 and ref['maxspeed']==1.5
            and ref['width']['stations']==[[0.,3.,3.],[1.,3.,3.]]
            and ref['points'][0][0]==150. and ref['points'][-1][0]==250.
            and all(y==370. for x,y,z in ref['points']),'模拟定位区的参考道路')
    groups=[]
    for i,r in enumerate(rows):
        if r['category']!='S09':
            continue
        group=dict(id=r['id'],cid=digest(r),clause=r['clause'],positions=[3*i+j for j in (1,2,3)])
        if selected(r):
            first,second=exercise(r,shape),exercise(r,shape)
            require(first==second,'感知中断重复初始化不一致')
            group.update(draft=gap_draft(r),offline=first)
        groups.append(group)
    counts=Counter(v['clause'] for v in groups)
    require(counts=={f'Q27.{n}':k for n,k in enumerate((6,12,6,8,6,6,6,8,6,4),1)}
            and {n for g in groups for n in g['positions']}==set(range(3823,4027))
            and [g['offline']['missed'] for g in groups if 'offline' in g]==[2,10,20,40,100,101],
            '故障恢复组数、计划位置或中断范围')
    return dict(plan=PLAN,bundle=BUNDLE,groups=groups,counts=counts,formal_executed=0)


def response(samples,start,end):
    """按录制帧和决策源时间分列，不能将传感器恢复当成算法恢复。"""
    changes=[]
    speeds=[]
    brakes=[]
    requested=[]
    prior=None
    low=None
    stopped=None
    seen=Counter()
    for i,f in enumerate(samples):
        t=f['sim_ms']
        c=f['control']
        require(t==start-50+i*50 and math.isfinite(f['speed']) and 0<=c['brake']<=1,
                '车体样本时序、速度或制动')
        decision=f['outputs'].get('ld')
        require(decision and decision['sdk_ms']<=t and
                (not prior or decision['sdk_ms']>=prior['sdk_ms']),'决策缺失或时间反向')
        if not prior or any(decision[k]!=prior[k] for k in ('valid','reason','stop')):
            changes.append(dict(ms=t,decision_ms=decision['sdk_ms'],valid=decision['valid'],
                                reason=decision['reason'],speed=f['speed'],stop=decision['stop'],
                                accepted=c['accepted'],brake=c['brake'],sequence=c['sequence']))
        if decision['stop']:
            requested.append((t,f['speed'],c['brake']))
        prior=decision
        if start<=t<end:
            speeds.append(f['speed'])
            brakes.append(c['brake'])
            seen['accepted']+=int(c['accepted'])
            seen['invalid_decision']+=int(not decision['valid'])
        if abs(f['speed'])<=.05:
            low=t if low is None else low
            if t-low>=1000 and stopped is None:
                stopped=t
        else:
            low=None
    require(start<end and (end-start)%50==0 and len(speeds)==(end-start)//50 and t>=end,
            '中断或恢复观察不完整')
    request=None
    if requested:
        times,v,u=zip(*requested)
        request=dict(first_ms=times[0],last_ms=times[-1],frames=len(times),
                     speed_mps=[min(v),max(v)],brake=[min(u),max(u)])
    return dict(first_ms=start-50,last_ms=t,changes=changes,confirmed_stop_ms=stopped,
                stop_request=request,during=dict(frames=len(speeds),speed_mps=[min(speeds),max(speeds)],
                                                 brake=[min(brakes),max(brakes)],**seen))
