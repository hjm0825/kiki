"""Q22.24 遮挡和断流的源端区分，Q22.25 路口独立访问的参考时间线。"""
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

from adapter.adapter_core import convex_polygons_distance
from adapter.editable_world import box
from adapter.observation import Sensor
from first_cases import observation
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_visibility_wait import Exposure, StopWatch
from probes.isolated import ROOT
from release_store import digest_file


def contrast(p,vehicle):
    dims = vehicle['dimensions']
    pose = SimpleNamespace(x=-8-vehicle['envelope_m']['front'],y=0.,yaw=0.)
    actor = dict(kind='vehicle',id=1,x=0.,y=4.5,yaw=-math.pi/2,speed=1.,
                 length=dims['length_m'],width=dims['width_m'],height=dims['height_m'])
    screen = dict(actor,id=2,x=-4.,y=2.5,yaw=0.,speed=0.)
    require(min(y for x,y in box(screen))>1.5,'遮挡车侵入主车道')
    sensor = Sensor(observation())
    masked = p['visibility']=='遮挡车'
    lost = p['visibility']=='无遮挡断流'
    if lost:
        require(not sensor.apply(0,'q22_interrupt',dict(op='perception',ego='Ego_001',
                action='interrupt',frames=100)),'断流未生效')
    seen = []
    silence = []
    for ms in range(0,5050,50):
        actor['y'] = 4.5-ms*.001
        require(convex_polygons_distance(box(actor),box(screen))>0,'遮挡车与横穿轨迹冲突')
        delivered,log = sensor.step(ms,pose,[actor,screen] if masked else [actor])
        if delivered is None:
            require(log['state']=='interrupted','断流混入空观测')
            silence.append(ms)
        elif 1 in log['capture']['ids']:
            seen.append(ms)
        else:
            require(masked and log['capture']['ids']==[2],'无目标的观测来源不明')
    require(seen and len(silence)==(100 if lost else 0) and
            (0<seen[0]<5000 if masked else seen[0]==(5000 if lost else 0)),'遮挡与断流对照')
    return dict(first_seen_ms=seen[0],interrupted_frames=len(silence),carrier='仅用 T100 矩形核验遮挡，不代替叉车')


def exposure(p):
    c = p['comparison']
    require(c['apply_only_if_supported'] and c['suggest_mps']==.3 and c['wait_s']==5,'探行对照值')
    cap = c['max_m']
    identity = ('Ego_001','warehouse')
    meter = Exposure(*identity,cap,5000)
    restriction = p.get('restriction')
    travel = 0.
    event = None
    if restriction in ('无Traffic许可','停车空间不足'):
        return dict(restriction=restriction,reference_motion=False)
    # 匀速标尺每帧 1 cm，最后十帧模拟减速，制动位移也需计入。
    steps = 50 if restriction else round((cap-.1)*100)
    for i in range(steps+1):
        t = i*50
        travel = i/100
        pose = (travel,0.,0.)
        result = meter.observe(identity,t,pose,stopped=False,insufficient=False,blocked=True)
        if i==50 and (p.get('event') or restriction):
            event = dict(ms=t,at_m=travel,kind=p.get('event',restriction))
            if p.get('event')=='暂停再恢复':
                require(result==meter.observe(identity,t,pose,stopped=False,insufficient=False,blocked=True),
                        '冻结期间计时或位移变化')
    if restriction:
        require(p['has_forklift'] and travel==p['probe_m'],'叉车出现条件')
        return dict(trigger=event,reference_motion=True)
    for j in range(10):
        travel += .001*(10-j)
        t += 50
        pose = (travel,0.,0.)
        meter.observe(identity,t,pose,stopped=False,insufficient=True,blocked=True)
    t += 50
    clear = p.get('clear_delay_s')
    for elapsed in range(0,6050,50):
        last = meter.observe(identity,t+elapsed,pose,stopped=True,insufficient=True,
                             blocked=clear is None or elapsed<clear*1000)
    require(last['stopped_ms']==t and abs(last['remaining_m']-.045)<1e-8 and
            last['timeout_ms']==(None if clear==2 else t+5000),'提前停稳、等待或超时保持')
    return dict(trigger=event,clear_delay_s=clear,**last)


def junction(p):
    clock = StopWatch()
    visits = []
    require(not p['borrow'] and not p['overtake'] and p['limit_mps']==1 and p['slow_before_m']==10
            and p['stop_line_before_m']==2,'路口几何或权限')
    holds = p['holds_s'] if 'holds_s' in p else [p['forced_stop_s']]
    for visit,seconds in enumerate(holds,1):
        base = visit*20000
        delay = p.get('release_delay_s',0)*1000
        hold = seconds*1000
        control = p.get('junction')=='受控'
        def read(dt,restrictions,enter=False):
            return clock.observe(base+dt,visit,hold,at_line=dt>=-50,confirmed=dt>=0,
                                 restrictions=restrictions,crossed=enter)
        require(read(-100,[])['start_ms'] is None and read(-50,[])['start_ms'] is None,'提前计时')
        pending = [p['restriction']] if delay else []
        start = read(0,pending)
        if hold:
            require(read(hold-50,pending,True)['early_crossing'],'强停未满越线未识别')
        expiry = read(hold,pending,True)
        require(expiry['pending']==pending and expiry['early_crossing']==bool(delay),'强停届满仍有其他约束')
        if delay:
            require(read(hold+delay-50,pending,True)['early_crossing'],'附加约束提前消失')
        clear = read(hold+delay,['信号未验证'] if control else [],True)
        require(clear['early_crossing']==control and clear['start_ms']==base,'缺少信号或访问串用')
        visits.append(dict(visit=visit,hold_ms=hold,start=start,expiry=expiry,release_check=clear,
                           reference_release_ms=base+hold+delay))
    return visits


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭参考来源')
    car = yaml.safe_load(T100.read_bytes())
    records = []
    for i,row in enumerate(approved(closed/'S/runs/tad-sim')[0]):
        if row['category']!='S04' or row['clause'] not in ('Q22.24','Q22.25'):
            continue
        p = row['params']
        result = junction(p) if row['clause']=='Q22.25' else contrast(p,car) if 'visibility' in p else exposure(p)
        records.append(dict(condition=row['id'],cid=digest(row),positions=[i*3+j for j in (1,2,3)],
                            case=row['cases'][0],reference=result))
    require(len(records)==46,'仓库和路口计数')
    return dict(plan=PLAN,source=closed.name,formal_executed=0,records=records,
                scope='参考时钟与感知对照。未向 P1 下发参数、模拟路权、发送确认或判定实车行为。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),allow_nan=False,ensure_ascii=False,indent=2))
