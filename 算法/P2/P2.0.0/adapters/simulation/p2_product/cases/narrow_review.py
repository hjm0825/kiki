"""Read only archived S03 extension evidence. Never advances a vehicle or runs a planner."""
from math import cos,sin
from types import SimpleNamespace

from adapter import editable_world as world
from adapter.observation import Sensor
from formal import digest,require
from formal_narrow_block import CheckClock

from ..scenarios import SPEC,STEP,header
from ..scene_io import ObservationMapper
from .compiler import verify
from .narrow_motion import Motion


def _transport(ctx,ms,sample):
    require(sample is not None and sample.ms==sample.due==ms<sample.expires,'窄道感知非当帧实收')
    objects=[dict(id=str(o['id']),kind=o['kind'],pose={k:float(o[k]) for k in ('x','y','yaw')},
                  width=o['width'],length=o['length'],dynamic=o['kind']!='static',
                  vx=o['speed']*cos(o['yaw']),vy=o['speed']*sin(o['yaw'])) for o in sample.objects]
    return dict(header=header(ctx,'perception',ms,ms//STEP+1),complete=True,objects=objects)


def review(a):
    """Count only complete, consecutive, independently reproduced deliveries."""
    t=None
    try:
        c=a.case
        verify(c)
        ctx=a.frames[0].f['p2']['context']
        require(ctx['scene']==int(c['case_sha256'][:13],16) and ctx['map']==int(c['bundle_id'][:13],16)
                and ctx['epoch']==(int(ctx['task'][:13],16) or 1),'扩展窄道任务或地图身份不符')
        reader=world.Receiver(ctx['task'],ctx['epoch'],shape=SPEC['envelope_m'])
        reader.obstacle_trigger=motion=Motion(c,reader.shape)
        sensor=Sensor(c['sensor'])
        mapper=ObservationMapper()
        clock=CheckClock()
        initial=[('scene',e['event'],0,e['command']) for e in c['objects']]
        received={}
        transport=None
        info=dict(verified_frames=0,wall_samples=0,actions=[])
        a.events['s03_readback']=info
        for index,r in enumerate(a.frames):
            t,f,w=r.t,r.f,r.world
            require(t==index*STEP and f['p2']['context']==ctx and f['p2']['case_id']==c['case_id']
                    and f['task_start_ms']==0 and not f['traffic_changes'] and
                    not (w['events'] or w['manual_triggers'] or w['clearances'] or w['event_overrides']),
                    '扩展窄道缺帧、额外事件或运行身份漂移')
            state=SimpleNamespace(**{k:f[k] for k in ('x','y','yaw','speed')})
            truth=reader.accept(t,w,[],initial if not index else [],state=state,dispatch_ms=0)
            require(f['objects']==truth,'实录实体与世界回读不符')
            before=sensor.latest
            for reply in w['results']:
                require(reply['error']=='' and reply['effective_ms']==t,'窄道动作未实际生效')
                if reply['origin']=='formal':
                    info['actions'].append(dict(event=reply['event'],ms=t))
                if reply['command']['op']=='perception':
                    require(sensor.apply(t,reply['event'],reply['command'])=='','漏检指令不可复算')
            if a.q=='Q21.16':
                tags={reply['event'] for reply in w['results']}
                clock.observe(t,f['speed'],'s03_block' in tags,'s03_clear' in tags,'clear' in a.p)
            sample,log=sensor.step(t,state,truth)
            recorded=f['observation']
            require(digest({k:v for k,v in recorded.items() if k!='s03_samples'})==digest(log),
                    '窄道感知投递、可见轮廓或干预日志与实录不符')
            if a.q=='Q21.15':
                from .narrow_samples import check
                records=recorded.get('s03_samples',[])
                check(c,w,before,sample,records)
                info['wall_samples']+=len(records)
            else:
                require('s03_samples' not in recorded,'非漏检条件出现额外样本')
            raw=_transport(ctx,t,sample)
            mapped=mapper.map(c,t,raw,f,w,sample=sample)
            require(digest(f['sensor_input'])==digest(raw) and digest(r.obs)==digest(mapped),
                    'S 接收、P2 感知输入或清空证据有缺失或篡改')
            if a.q=='Q21.15' and 's03_prediction' in f:
                from .wall_prediction import audit_frame
                from . import wall_array
                ids=audit_frame(c,ctx,t,f,sample,mapped)
                wire=f['s03_prediction']
                kind=wall_array.CHANNEL if wire['format']==wall_array.FORMAT else wall_array.LEGACY
                require(transport is None or transport==kind,'不同来源的预测禁止混用')
                transport=kind
                if kind==wall_array.CHANNEL:
                    binding=digest(wire['binding'])
                    require(info.setdefault('dds_binding_sha256',binding)==binding,'DDS 端点代次发生变化')
                info['prediction_frames']=info.get('prediction_frames',0)+1
                if ids is not None:
                    received[t]=ids
                    info['prediction_ld_frames']=len(received)
                    info['prediction_points']=info.get('prediction_points',0)+101*len(ids)
            for actor in truth:
                if actor['kind']=='static':continue
                if actor['id'] in log['capture']['ids']:info.setdefault('first_visible_ms',t)
                start=motion.commands['place']
                if (actor['x'],actor['y'])!=(start['x'],start['y']):info.setdefault('first_motion_ms',t)
            info['verified_frames']+=1
        require(a.trigger['trigger_ms']==motion.fired and a.trigger['verified_frames']==len(a.frames)
                and a.trigger['last_ms']==t and a.trigger['dispatch_ms']==0,'触发时刻或完整帧数与复算不符')
        info.update(trigger_ms=motion.fired,script_stop_ms=motion.stopped,
                    center_wait_ms=motion.hold,finished_ms=motion.finished)
        if motion.fired is None:
            a.absent('未实测到窄道位姿触发')
        elif a.q=='Q21.9' and motion.finished is None:
            a.absent('行人未按原方向完整横穿')
        elif a.q in ('Q21.11','Q21.12') and 'first_motion_ms' not in info:
            a.absent('对向车没有实测位移')
        elif a.q=='Q21.15':
            require(info['wall_samples']==a.p['drop_frames']+2,'缺少完整漏检窗口或恢复首帧')
            if info.get('prediction_frames',0)!=len(a.frames):
                a.miss('单侧墙体漏检未取得规划端预测序列的独立实收证据',motion.fired)
            else:
                require(len(received)==len(a.frames)-1,'初始停稳握手之外必须逐拍核实 LD 消费')
                begin=motion.fired
                end=begin+a.p['drop_frames']*STEP
                target=str(motion.commands['wall_drop']['target_id'])
                # This is a post-run truth check. No target, side or trigger
                # enters the published prediction or the planner input.
                walls={str(world.object_id(e['command'])) for e in c['objects']}
                require(target in walls and len(walls)==2,'两侧墙体身份不完整')
                window=[]
                for stamp in range(begin-STEP,end+STEP,STEP):
                    expected=walls-{target} if begin<=stamp<end else walls
                    require(stamp in received and set(received[stamp])==expected,
                            '漏检前后、漏检目标或另一侧的实收预测不一致')
                    window.append(dict(ms=stamp,ids=received[stamp]))
                info.update(prediction_target=target,prediction_window=window,
                            prediction_transport=transport)
        elif a.q=='Q21.16':
            info.update(low_ms=clock.low,confirmed_ms=clock.confirmed,clear_ms=clock.removed,
                        discarded_holds=clock.resets)
    except (RuntimeError,ValueError,KeyError,TypeError,AttributeError,IndexError,ArithmeticError) as exc:
        a.miss('窄道扩展原件复核失败 '+str(exc)[:120],t)
