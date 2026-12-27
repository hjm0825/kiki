"""Q19.1–4 固定左借场景的实测剖面。只读原始、诊断及补测，独立列出物理通行表现。"""
from collections import Counter
import math
from types import SimpleNamespace

from adapter.editable_world import box,ego_box,object_id
from formal import require,digest
from formal_scene import supported,hashes,inputs

ORIGIN=(130.,330.)


def matches(row):
    return row.get('category')=='S01' and row['clause'] in ('Q19.1','Q19.2','Q19.3','Q19.4') and supported(row)


def profile(row,snapshot,road,shape):
    """从实际重开的物体角点及加载路宽反算通行横断面。"""
    require(matches(row),'非固定左借单障')
    p=row['params']
    lane=road['width']
    require(road['id']=='static' and road['direction']==108 and road['left']==1 and road['right']==0
            and road['speed']==1.5 and lane==p['lane_m'] and lane*2==road['roadwidth']==p['road_m'],
            '实际加载道路')
    require((snapshot['bundle_id'],snapshot['map_sha256'],snapshot['xodr_sha256'])==hashes(row)
            and snapshot['barriers']==inputs(row)['barriers'],'场地或重开后静障与原始条件有差异')
    cmd=snapshot['barriers'][0]['command']
    xs,ys=zip(*box(cmd))
    lo,hi=min(ys)-ORIGIN[1],max(ys)-ORIGIN[1]
    left,right=1.5*lane-hi,lo+.5*lane
    require(min(xs)==179. and max(xs)==181. and abs(left-p['left_m'])<1e-8
            and abs(right-p['right_m'])<1e-8,'单障实际里程或余宽')
    if row['clause']=='Q19.2':
        require(abs(lo+1.)<1e-8 and abs(right-.5)<1e-8,'宽度梯度移动了障碍物右侧')
    if row['clause']=='Q19.3':
        require(abs(hi-lo-2.)<1e-8,'偏移变化时障碍物宽度变化')
    if row['clause']=='Q19.4':
        require(abs(lo+1.)<1e-8 and abs(hi-1.)<1e-8,'道路缩窄组障碍物移动')
    car=shape['left']+shape['right']
    return dict(lane_m=lane,road_m=2*lane,center_m=round((hi+lo)/2,9),width_m=round(hi-lo,9),
                left_m=round(left,9),right_m=round(right,9),left_space_m=left-car,right_space_m=right-car,
                bundle=snapshot['bundle_id'],map_sha256=snapshot['map_sha256'],xodr_sha256=snapshot['xodr_sha256'])


def side_at_center(poly,x,low,high):
    """用车体与障碍中心横断线的实际交段判侧，不用后轴点或所处车道推断。"""
    ys=[]
    for i,(x1,y1) in enumerate(poly):
        x2,y2=poly[i-1]
        if x1==x:
            ys.append(y1)
        elif min(x1,x2)<x<max(x1,x2):
            ys.append(y1+(x-x1)/(x2-x1)*(y2-y1))
    if not ys:
        return None
    return '左侧' if min(ys)>high else '右侧' if max(ys)<low else '接触'


def trace(frames,shape,cmd,lane):
    """采样只判定出现过的横断面与回归帧，连续扫掠和越界另查封存判定。"""
    marks={}
    cross=[]
    last_side=None
    visits=[]
    borrowed=False
    x,y=ORIGIN
    half=cmd['width']/2
    peak=None
    count=0
    for f in frames:
        t=f['sim_ms']
        require(t==count*50 and len(f['objects'])==1,'实录时钟或单障数量')
        obj=f['objects'][0]
        require(obj['id']==object_id(cmd) and obj['created_ms']==0 and obj['source']=='S'
                and obj['kind']=='static' and obj['speed']==0
                and all(obj[k]==cmd[k] for k in ('x','y','length','width','yaw','height')),'实录静障移动或变化')
        px,py=f['x'],f['y']
        polygon=ego_box(SimpleNamespace(x=px,y=py,yaw=f['yaw']),shape)
        def sample():
            return dict(ms=t,s_m=px-x,lateral_m=py-y,speed_mps=f['speed'],yaw=f['yaw'])
        count+=1
        if peak is None or abs(py-y)>abs(peak['lateral_m']):
            peak=sample()
        left=max(v for _,v in polygon)>y+lane/2
        if left!=borrowed:
            if left:
                marks.setdefault('cross_left',sample())
                visits.append(dict(entry=sample()))
            else:
                visits[-1]['exit']=sample()
            borrowed=left
        if min(u for u,_ in polygon)>cmd['x']+cmd['length']/2:
            marks.setdefault('passed',sample())
            if 'cross_left' in marks and not left:
                marks.setdefault('returned',sample())
        side=side_at_center(polygon,cmd['x'],cmd['y']-half,cmd['y']+half)
        if side is not None:
            if side!=last_side:
                cross.append(dict(side=side,first=sample()))
            cross[-1]['last']=sample()
        last_side=side
    require(count>0,'空实录')
    return dict(samples=count,marks=marks,peak=peak,cross_sections=cross,left_visits=visits)


def outcome(trace,result):
    """仅确认已取证的通行与回归。物理判定与 P1 全部维度独立。"""
    info=result.get('review',{})
    if (not result.get('executed') or result.get('platform')!='通过' or not result.get('triggered')
            or result.get('drift') or result.get('rejected') or result.get('audit')!='verified'):
        return '无有效实测'
    if result['outcome']['collision'] or info['boundary'] or result['metrics']['collision']['value']:
        return '安全违规'
    if info.get('unresolved_sweep') or any(
            info['extrema'][k]['value']<0 for k in ('clearance_lower_m','road_margin_lower_m')):
        return '扫掠待核'
    marks=trace['marks']
    sections=trace['cross_sections']
    if not sections:
        return '未至横断面' if 'passed' not in marks else '横断面待核'
    if len(sections)!=1 or sections[0]['side']=='接触':
        return '横断面待核'
    if 'passed' not in marks:
        return '未整车通过'
    if not result['outcome']['arrived']:
        return '通过后未到达'
    visits=trace['left_visits']
    if not visits:
        return sections[0]['side']+'车道内通过'
    if 'returned' not in marks or 'exit' not in visits[-1]:
        return '越线未回归'
    if (len(visits)!=1 or visits[0]['entry']['ms']>sections[0]['first']['ms'] or
            visits[0]['exit']['ms']<sections[0]['last']['ms']):
        return '越线过程待核'
    return sections[0]['side']+'借道回归'


class StopIntervals:
    """按运动后连续低速区间分列停车，保留恢复运动和实际执行的跟踪状态。"""
    def __init__(self):
        self.start=self.low=self.planner=None
        self.stops=[]
        self.count=0

    def observe(self,f):
        t=f['sim_ms']
        v=f['speed']
        require(t==self.count*50 and math.isfinite(v),'停车时序或速度')
        self.count+=1
        moving=abs(v)>.05
        if self.start is None:
            if not moving:
                return
            self.start=t
        c=f['control']
        received=f['outputs'].get('tracker') or {}
        matched=c['accepted'] and received.get('sequence')==c['sequence']
        reason=received.get('reason') if matched else None
        if self.planner is None and reason=='planner_stop':
            self.planner=t
        if moving:
            if self.low is not None and 'confirmed_ms' in self.low:
                self.low['motion_resumed_ms']=t
            self.low=None
            return
        if self.low is None:
            self.low=dict(first_ms=t,states=[])
        item=self.low
        item['last_ms']=t
        states=item['states']
        if not states or (reason,c['accepted'])!=(states[-1]['reason'],states[-1]['accepted']):
            states.append(dict(first_ms=t,reason=reason,accepted=c['accepted']))
        states[-1]['last_ms']=t
        if t-item['first_ms']==1000:
            item['confirmed_ms']=t
            self.stops.append(item)

    def result(self,info):
        marks=info['frames']
        first=self.stops[0]['confirmed_ms'] if self.stops else None
        last=self.low['first_ms'] if self.low else None
        require(self.count and self.start==marks.get('started') and self.planner==marks.get('planner_stop')
                and first==marks.get('stopped') and last==info['final_low_since']
                and (self.count-1)*50==marks['last'],'起步、跟踪停车、低速区间或末帧与原判不一致')
        visible=marks.get('visible')
        for item in self.stops:
            item['relative_to_observation']=(
                '全程未观测' if visible is None else '首次观测前' if item['last_ms']<visible
                else '首次观测时或之后' if item['first_ms']>=visible else '跨首次观测')
        return self.stops


def recorded(run,row,result,shape):
    require(result['run_id']==run.run_id and run.manifest['campaign']['cid']==digest(row),'实录身份')
    if result['platform']!='通过':
        return dict(behavior='无有效实测',reason=result.get('reason',''),halt=result.get('halt'))
    info=result['review']
    snap=run.manifest['snapshot']
    actual=profile(row,snap,info['road'],shape)
    stopped=StopIntervals()
    def frames():
        for f in run.frames({'motion','world','control','decision'}):
            stopped.observe(f)
            yield f
    data=trace(frames(),shape,snap['barriers'][0]['command'],actual['lane_m'])
    data['stops']=stopped.result(info)
    marks=info['frames']
    require(data['samples']==result['frame_count']==run.manifest['frame_count'] and
            all(data['marks'].get(k,{}).get('ms')==marks.get(k) for k in ('cross_left','passed','returned'))
            and abs(abs(data['peak']['lateral_m'])-info['extrema']['lateral_offset_m']['value'])<1.e-8,
            '横向峰值、回归、通过或总帧数与原记录不一致')
    important={t for t in marks.values()}|{data['peak']['ms']}|{
        x[k]['ms'] for x in data['cross_sections'] for k in ('first','last')}
    important.update(a['ms'] for visit in data['left_visits'] for a in visit.values())
    for item in data['stops']:
        important.update(item[k] for k in ('first_ms','confirmed_ms','last_ms','motion_resumed_ms') if k in item)
        important.update(z['first_ms'] for z in item['states'])
    samples={}
    for ms in sorted(important):
        sample=run.at(ms,observed=True)
        require(sample['status']=='ok' and not sample['gaps'] and sample['sample_ms']==ms,'横断面关键帧无法定位')
        f=sample['frame']
        samples[str(ms)]=dict(s_m=f['x']-ORIGIN[0],lateral_m=f['y']-ORIGIN[1],
                             speed_mps=f['speed'],yaw=f['yaw'],accepted=f['control']['accepted'],
                             brake=f['control']['brake'],plan_valid=f.get('plan_valid'),plan_ms=f.get('plan_ms'),
                             observed_ids=f['observation']['capture']['ids'],tracker_reason=f.get('tracker_reason'))
    return dict(actual=actual,trace=data,behavior=outcome(data,result),times=marks,keyframes=samples,
                distance_m=info['meters'],extrema=info['extrema'],observed=info['statistics'],
                failures=[k for k,v in result['verdicts'].items() if v=='失败'],
                metrics={k:result['metrics'][k] for k in ('duration','accel','jerk','curvature_change','steer_jitter')})


def summarize(records):
    originals=[r for r in records if r['kind']=='original']
    require(len(originals)<=3 and len({r['rep'] for r in originals})==len(originals)
            and all(r['rep'] in (1,2,3) for r in originals),'原始计划重复编号')
    usable=[r for r in originals if r['behavior']!='无有效实测']
    behaviors=Counter(r['behavior'] for r in usable)
    status=('未收齐' if len(originals)<3 else '原始实测不足' if len(usable)<3 else
            '需逐次复核' if any(k.endswith('待核') for k in behaviors) else
            '表现不一致' if len(behaviors)!=1 else next(iter(behaviors)))
    return dict(status=status,originals=len(originals),usable=len(usable),behaviors=behaviors,
                algorithms=Counter(r['algorithm'] for r in originals),
                extra=Counter(r['kind'] for r in records if r['kind']!='original'))


def comparison(groups):
    """以左右余宽的实际量测配对。缺位置、待核和复测均不能补成稳定的三次。"""
    series={clause:[g for g in groups if g['clause']==clause] for clause in ('Q19.2','Q19.3','Q19.4')}
    width=sorted(series['Q19.2'],key=lambda g:-g['planned']['left_m'])
    require(len(width)==24 and len(series['Q19.3'])==41 and len(series['Q19.4'])==11,'边界条件总数')
    def key(g):
        return round(g['planned']['left_m'],6)
    paired=[]
    for g in series['Q19.4']:
        for other in width:
            if key(g)==key(other):
                eligible=all(v['summary']['usable']==3 for v in (g,other))
                if eligible:
                    require(all(v['actual']['left_m']==key(g) for v in (g,other)),'同余宽对照实测差异')
                paired.append(dict(left_m=key(g),vary_obstacle=other['id'],vary_road=g['id'],comparable=eligible))
    require(len(paired)==6 and len({v['left_m'] for v in paired})==6,'道路和单障余宽对照')
    stable=[g for g in width if g['summary']['status']=='左侧借道回归']
    unknown={'未收齐','原始实测不足','需逐次复核'}
    full=all(g['summary']['status'] not in unknown for g in width)
    first=None
    for g in width:
        status=g['summary']['status']
        if status in unknown:
            break
        if status!='左侧借道回归':
            first=dict(condition=g['id'],left_m=key(g),status=status)
            break
    return dict(physical_only=True,complete_width_series=full,first_nonuniform_or_failed=first,
                minimum_stable_m=min(map(key,stable)) if full and stable else None,
                observed_stable_m=[key(g) for g in stable],equal_space=paired)
