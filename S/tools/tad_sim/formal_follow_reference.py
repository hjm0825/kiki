"""Q22 直道前车引用的隔离校验。保留原生对象集合与当前业务检查的原始结果。"""
import json
from types import SimpleNamespace

from adapter.editable_world import Owner, Receiver, object_id, validate
from business_elements import inspect
from formal import digest, require
from formal_follow import inputs, matches
from pilot import positions


def declaration(script):
    """仅允许零时刻一次创建、随后只改速度。里程只引用这一代前车。"""
    events = script['draft']['events']
    spawn = events['q22_follow']
    require(spawn.keys()=={'condition','actions'} and spawn['condition']==dict(type='time',ms=0)
            and spawn['actions'].keys()=={'spawn'} and spawn['actions']['spawn'].keys()=={'command'},
            '创建时刻、依赖或次数不确定')
    command = validate(spawn['actions']['spawn']['command'])
    require(command.get('kind')=='vehicle' and command['op']=='add' and command['speed']>0,'前车初态')
    key = object_id(command)
    refs = []
    for name,event in events.items():
        if name=='q22_follow':
            continue
        condition = event['condition']
        if condition['type']=='distance':
            require(condition==dict(type='distance',actor=key,points=[[command['x'],command['y']]],
                                    compare='ge',value=condition['value']) and condition['value']>0,
                    '里程对象、起点或方向错误')
            refs.append(name)
        else:
            require(condition['type']=='complete' and 'actor' not in condition,'未知条件引用')
        for action in event['actions'].values():
            op = validate(action['command'])
            require(op['op']=='script' and op['kind']=='vehicle' and object_id(op)==key
                    and 'route' not in op and 'until' not in action,'前车实例或速度动作变化')
    require(len(refs)==int(len(events)>1),'前车里程触发次数')
    return command,refs


def replay_start(row,script,shape,info):
    program = dict(events=script['draft']['events'],elements=info['elements'])
    token = row['id']
    source = Owner(token,1,shape,[],[],program=program)
    reader = Receiver(token,1,program=program,shape=shape)
    x,y,yaw = positions(row)['start']['pose']
    state = SimpleNamespace(x=x,y=y,yaw=yaw,speed=0.)
    for ms in (0,50):
        packet = json.loads(json.dumps(source.step(ms,state,[],[]),allow_nan=False))
        require(not packet['ego_contacts'] and not packet['script_contacts'],'初始前车接触')
        objects = reader.accept(ms,packet,[],expected_actions=[],state=state)
        yield ms,packet['results'],objects


def resolve(row,script,shape,*,native=(),base=None,roads=None):
    require(matches(row) and digest(script)==digest(inputs(row)),'前车脚本或条件漂移')
    command,refs = declaration(script)
    key = object_id(command)
    require(not native,'单前车场景不允许附加原生交通')
    ids = {a['id'] for a in native}
    original = inspect(base or {},script['draft'],roads,actors=ids)
    # 此处仅在隔离世界中做预演。保留原生列表，不把脚本对象写入 Traffic。
    frames = list(replay_start(row,script,shape,original))
    require([ms for ms,_,_ in frames]==[0,50],'前车初始回读帧缺失')
    for ms,actions,objects in frames:
        require(len(objects)==1 and len(actions)==int(ms==0),'创建次数或对象数量')
        if not ms:
            action, = actions
            require(action['event']=='q22_follow/1/spawn' and action['origin']=='event'
                    and action['trigger_ms']==action['dispatch_ms']==action['effective_ms']==0
                    and not action['error'] and action['command']==command,'初始创建回执')
        obj, = objects
        require(obj['id']==key and obj['source']=='S' and obj['kind']=='vehicle' and
                obj['created_ms']==0 and obj['source_ms']==ms and obj['speed']==command['speed']
                and abs(obj['x']-command['x']-ms*.001*command['speed'])<1e-8
                and obj['y']==command['y'],'前车来源、代次或初始行程')
    candidate = inspect(base or {},script['draft'],roads,actors=ids|{key})
    require(not candidate['issues'] and candidate['elements']==original['elements'] and
            candidate['references']==original['references'],'独立业务引用仍不完整')
    return dict(native_ids=sorted(ids),script_id=key,created_ms=0,first_motion_ms=50,
                distance_events=refs,original_issues=original['issues'],candidate_issues=candidate['issues'])
