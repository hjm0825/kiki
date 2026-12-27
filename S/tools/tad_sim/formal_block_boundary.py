"""Q26.2 用同一条已归档的后轴轨迹串行复演五种清障时机，仅覆盖输入侧。"""
import json
from types import SimpleNamespace

from adapter.editable_world import Owner,Receiver,object_id
from adapter.observation import Sensor
from formal import require
from formal_blockage import WALL,prepare
from formal_native_inputs import frozen_car


def clock_check(ms,confirmed,visible,local):
    """区分本帧输入和上一帧输入。未证明局部不可通行时不给出登记结论。"""
    if local is None:
        return None
    begin = max(confirmed,local)
    return ms>=begin+10000 and visible


def replay(row,series,observation,marks,token):
    shape = frozen_car()['envelope_m']
    initial,program = prepare(row)
    owner = Owner(token,1,shape,initial,[],program=program)
    reader = Receiver(token,1,program=program,shape=shape)
    sensor = Sensor(observation)
    confirmed = marks['stopped']
    wait = row['params']['clear_after_ms']
    due = None if wait is None else confirmed+wait
    horizon = confirmed+10000
    events,points = [],[]
    last_seen = False
    first_seen = empty = None
    for i,f in enumerate(series):
        t = i*50
        require(t==f['sim_ms']==f['sdk_ms'] and f['task_start_ms']==(None if t<marks['dispatch'] else marks['dispatch'])
                and not f['collision'],'借用轨迹缺帧、派发不符或存在接触')
        state = SimpleNamespace(**{k:f[k] for k in ('x','y','yaw','speed')})
        dispatch = marks['dispatch'] if t>marks['dispatch'] else None
        packet = json.loads(json.dumps(owner.step(t,state,[],[],dispatch_ms=dispatch),allow_nan=False))
        applied = [('scene','q26_block',0,WALL)] if not t else []
        objects = reader.accept(t,packet,[],applied,state,dispatch_ms=dispatch)
        for e in packet['results']:
            require(e['trigger_ms']==e['dispatch_ms']==e['effective_ms']==t and not e['error'],'清障未生效')
            events.append((t,e['command']['op']))
        require(len(objects)==int(due is None or t<due) and not packet['ego_contacts'],'实体生命周期不一致')
        if due is not None:
            c = packet['clearances']['q26_clear']
            require(c['confirmed_ms']==(confirmed if t>=confirmed else None) and
                    c['trigger_ms']==(due if t>=due else None),'停稳或清障时刻不一致')
        sample,log = sensor.step(t,state,packet['entities'])
        require(sample is not None and sample.ms==log['delivered_ms']==t and
                log['capture']['ids']==[a['id'] for a in sample.objects],'观测缺失或不连续')
        ids = log['capture']['ids']
        require(ids in ([],[object_id(WALL)]),'错误观测对象')
        if ids and first_seen is None:
            first_seen = t
        if due is not None and t>=due and not ids and empty is None:
            empty = t
        if t>=confirmed:
            require(bool(ids)==bool(objects),'停稳后目标不可见或清障后残留')
        if t in (confirmed,horizon-50,horizon,horizon+50,horizon+100) or (due and abs(t-due)<=50):
            points.append(dict(ms=t,elapsed_ms=t-confirmed,speed=state.speed,entities=len(objects),
                               observed=bool(ids),previous=last_seen,
                               current_if_local_at_stop=clock_check(t,confirmed,bool(ids),confirmed),
                               previous_if_local_at_stop=clock_check(t,confirmed,last_seen,confirmed),
                               current_if_local_later=clock_check(t,confirmed,bool(ids),confirmed+50)))
        last_seen = bool(ids)
    require(len(series)==(horizon+100)//50+1 and first_seen==marks['visible'] and empty==due
            and events==([(0,'add'),(due,'remove')] if due is not None else [(0,'add')]),'边界帧或清障事件缺失')
    return dict(confirmed_ms=confirmed,threshold_ms=horizon,first_seen_ms=first_seen,first_empty_after_ms=empty,
                actions=events,points=points,local_confirmation_ms=None,registration=None)
