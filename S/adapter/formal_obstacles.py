"""Q19/Q20 的正式静障事件，仅在已核验的正式运行中由 SDK 创建。"""
from collections import deque

from .q18_timing import clearance_event, clearance_tick

CASES=('S01-05','S01-09','S01-10','S01-11','S02-07')
VERSION='q19-20-motion-1'


def definition(row,barriers,origin):
    """由冻结行构造。版本和参数作为正式条件实录的一部分，不能在驾驶中编辑。"""
    case,=row['cases']
    if case not in CASES:
        raise ValueError('未核验的静障事件类型')
    params=row['params']
    if (tuple(origin)!=(130.,330.) or params['road_m']!=6 or params['lane_m']!=3 or
            params['borrow']!='左' or params['ego_offset_m']!=0 or
            len(barriers)!=int(case!='S01-11')):
        raise ValueError('静障事件要求原始直道、同向左借权限和准确初态')
    spec=dict(version=VERSION,case=case,condition=row['id'],origin=list(origin),road_m=6.,
              approach_m=25.,window_ms=1000,delta_mps=.05)
    if barriers:
        spec['source']=barriers[0]['command']
        if (spec['source']['op']!='add' or spec['source']['id']!=1 or barriers[0]['at_ms']!=0 or
                spec['source']['x']!=origin[0]+(40 if case=='S02-07' else 50)):
            raise ValueError('初始静障位置或创建代次不符')
    if case=='S01-05':
        spec['clearance']=clearance_event(spec['source'])['q18_clear']['condition']
    if case in ('S01-11','S02-07'):
        put=params['add']
        if put['front_gap_m'] not in (5,10,15,20) or put['width_m']!=2 or put['length_m']!=2:
            raise ValueError('投放轮廓或车头间距不符')
        spec['add']=dict(op='add',id=len(barriers)+1,x=put['front_gap_m'],y=0.,yaw=0.,
                         width=put['width_m'],length=put['length_m'],height=1.)
    return spec


class StaticTrigger:
    """触发判断使用该步已积分的实车位姿和操作前世界。失败后不重复触发。"""
    def __init__(self,spec,shape):
        if spec.get('version')!=VERSION or spec['case'] not in CASES or not shape:
            raise ValueError('静障事件版本、类型或车辆包络错误')
        self.spec=spec
        self.shape=shape
        self.samples=deque()
        self.decision=None
        self.clear=None
        self.last=None
        self.started=None

    def step(self,ms,state,objects,dispatch_ms):
        from .editable_world import ego_box,object_id,placement
        cfg=self.spec
        case=cfg['case']
        x,y=cfg['origin']
        s=state.x-x
        lateral=state.y-y
        v=state.speed
        eps=cfg['delta_mps']
        if self.last is not None and ms!=self.last+50 or self.last is None and ms!=0:
            raise ValueError('静障触发时钟不连续')
        self.last=ms
        if dispatch_ms is not None and ms>dispatch_ms and v>eps and self.started is None:
            self.started=ms
        prev=self.samples[-1] if self.samples else None
        self.samples.append((ms,s,v))
        while self.samples[0][0]<ms-cfg['window_ms']:
            self.samples.popleft()
        moving=self.started is not None and v>eps
        meta=dict(started_ms=self.started,decision=self.decision)
        if self.decision is not None:
            return meta,None
        if 'source' in cfg and ms>0:
            source=cfg['source']
            obj=next((o for o in objects if o['id']==object_id(source)),None)
            if (not obj or obj['source']!='S' or obj['created_ms']!=0 or
                    any(obj[k]!=source[k] for k in ('x','y','yaw','length','width','height'))):
                raise ValueError('触发前障碍物或代次漂移')
        fire=False
        if case=='S01-05':
            actors={o['id']:o for o in objects}
            actors['ego']=dict(x=state.x,y=state.y,speed=v)
            self.clear=clearance_tick(self.clear,ms,dispatch_ms,actors,cfg['clearance'])
            meta['clearance']=self.clear
            fire=self.clear['trigger_ms']==ms
        elif case=='S01-09':
            gap=cfg['source']['x']-cfg['source']['length']/2-state.x
            peak=max(q[2] for q in self.samples)
            meta.update(forward_m=gap,peak_mps=peak)
            fire=(self.started is not None and 0<=gap<=cfg['approach_m'] and prev is not None
                  and s>prev[1] and v<prev[2] and peak-v>=eps)
        elif case=='S01-10':
            left=max(b for a,b in ego_box(state,self.shape))-y
            meta['left_extent_m']=left
            fire=moving and left>1.5 and s<50
        elif case=='S01-11':
            velocities=[e[2] for e in self.samples]
            meta.update(low_mps=min(velocities),high_mps=max(velocities))
            fire=(moving and ms-self.started>=cfg['window_ms'] and min(velocities)>eps and
                  max(velocities)-min(velocities)<=eps and s>self.samples[0][1])
        elif prev and self.started is not None and prev[1]<=40<s:
            # 首次越线时未进入左车道，不得在过线后择机重新投放。
            fire=1.5<lateral<=4.5
            if not fire:
                self.decision=dict(ms=ms,fire=False,reason='首次越过横断线时后轴不在左车道',
                                   s_m=s,y_m=lateral)
                meta['decision']=self.decision
        if not fire:
            return meta,None
        self.decision=dict(ms=ms,fire=True,s_m=s,y_m=lateral)
        meta['decision']=self.decision
        if 'add' in cfg:
            command,measurement=placement(dict(reference='boundary',command=cfg['add']),state,self.shape)
            if (abs(measurement['projected_gap_m']-cfg['add']['x'])>1e-7 or
                    abs(measurement['left_m'])>1e-7):
                raise ValueError('车头投影与投放间距不符')
            meta['placement']=measurement
        else:
            command=dict(op='remove',id=cfg['source']['id'])
        return meta,dict(event='formal_'+case,at_ms=ms,command=command,
                         target_created_ms=0 if command['op']=='remove' else None)


def create(program,shape):
    spec=(program or {}).get('formal_obstacle')
    if spec is None:
        return None
    if program.get('events') or program.get('elements'):
        raise ValueError('正式静障事件不得混入业务或其他事件')
    if spec.get('version')=='Q28-R1-S03-1':
        from representative_s03 import Runtime
        if set(program)-{'formal_obstacle','events','elements'}:
            raise ValueError('窄通道事件含未声明输入')
        return Runtime.from_spec(spec,shape)
    return StaticTrigger(spec,shape)
