"""只从实录重建每次运动区间。保留拒控、本车和其他实体接触的独立记录。"""
import math
from types import SimpleNamespace

from adapter import editable_world as world
from first_trace import T100
from formal import digest,require
from formal_native_inputs import frozen_car
from release_store import digest_file
from representative_cases import active_row,driver,eligible,world_program
from representative_s04_replay import packet_before_receipt


def instruments(row,m,car,epoch):
    """使用实录中的原始地图与脚本，重新生成接收侧实体，不复用已存储的判定。"""
    snap=m['snapshot']
    program=world_program(snap,m['formal'],row)
    factory=world.Receiver
    if row['category']=='S03':
        from representative_s03_sweep import Sweep
        if 'formal_walls' in program:
            from representative_walls import Receiver as factory
        sweep=Sweep(row,car)
    elif row['category']=='S04':
        from representative_s04_world import Receiver as factory
        from representative_dynamic_safety import Sweep
        sweep=Sweep(row)
    else:
        from representative_business_safety import Sweep
        sweep=Sweep(row,program['elements'])
    return factory(m['run_id'],epoch,program,car['envelope_m']),sweep


def scan(frames,row,manifest,epoch,dispatch_ms):
    car=frozen_car()
    receiver, sweep=instruments(row,manifest,car,epoch)
    barriers=driver(row).inputs(row)['barriers']
    old_plan=None
    if row['clause']=='Q27.9':
        from representative_old_plan import Navigation
        old_plan=Navigation(digest(row),manifest['run_id'],epoch)
    latest,observed,contacts={},{},{}
    rejects=[]
    collision=False
    for index,f in enumerate(frames):
        t=index*50
        p=SimpleNamespace(**{key:f[key] for key in ('x','y','yaw','speed')})
        require(t==f['sim_ms']==f['sdk_ms']==f['world']['ms'] and
                f['task_start_ms']==(dispatch_ms if t>=dispatch_ms else None)
                and not (f['manual_requests'] or f['fixed_inputs'] or f['tuning']['events'])
                and all(math.isfinite(v) for v in vars(p).values()),
                '停派档案时序、任务、外部干预或位置异常')
        if old_plan is not None:
            old_plan.check(t,f)
        else:
            require(not f['navigation']['commands'] and not f['navigation'].get('requested'),
                    '停派档案含计划外导航操作')
        packet=packet_before_receipt(f,t,latest,observed)
        prior=receiver.live
        initial=[('scene',e['event'],t,e['command']) for e in barriers if e['at_ms']==t]
        _,legs=world.advance(prior,t,receiver.obstacle_trigger)
        commands=receiver.accept(t,packet,[],initial,p,dispatch_ms=dispatch_ms if t>dispatch_ms else None)
        require(digest(commands)==digest(f['objects']),'独立重开实体与实际真值不符')
        if row['category']=='S03':
            moving=[key for key,v in prior.items() if v['kind']!='static']
            require(len(moving)<=1,'窄通道出现额外对向车')
            sweep.step(t,p,f['control'],prior,receiver.live,legs[moving[0]] if moving else [])
        elif row['category']=='S04':
            sweep.step(f)
        else:
            sweep.step(t,p,f['control'],prior,receiver.live,legs,packet)
        for name in ('ego_contacts','script_contacts'):
            if packet[name]:
                contacts.setdefault(name,dict(ms=t,value=packet[name]))
        if f['collision']:
            contacts.setdefault('sdk_collision',dict(ms=t))
        require(not collision or f['collision'],'碰撞未锁存')
        collision=f['collision']
        if abs(p.speed)>.05 and not f['control']['accepted']:
            rejects.append(t)
    data=sweep.result()
    violations=data.pop('contacts')
    violations.update(contacts)
    return dict(data,violations=violations,rejected_in_motion_ms=rejects)


def check(run,row,candidates,entry):
    from representative_evidence import configuration
    m=run.manifest
    require(active_row(m)==row and eligible(row,candidates) and entry['campaign']==m['campaign']
            and entry['manifest']==digest_file(run.path/'manifest.json'),'停派位置或归档场景错配')
    info=configuration(run,row)
    frames=run.frames({'motion','control','world','native','decision','navigation'})
    result=scan(frames,row,m,info['epoch'],info['dispatch_ms'])
    require(result['frames']==m['frame_count'] and
            ('sdk_collision' in result['violations'])==bool(run.outcome['collision']),
            '停派实录的帧或碰撞结果不符')
    return dict(result,entry=entry,token=run.run_id,shape=frozen_car()['envelope_m'],vehicle=digest_file(T100),
                algorithm_changed=False,scope='停派后逐帧核对整车、路界、实体和脚本接触，原判保留')
