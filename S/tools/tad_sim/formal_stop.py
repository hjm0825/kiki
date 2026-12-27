"""S01-06，禁止借道。保持左侧可通行几何，不沿用同向左借判定例外。"""
from collections import Counter
import re

from formal import digest, require
from formal_sweep import examine
from recording_storage import logs, open_log


CID='c1069b4d14fded08e1bc21e22bc70461f27afe42f271e12243eaf5b8ebefb7b3'
HASHES=('c860844c7822f6488caa096b793b9893816faa232490f2fe0b53f6c086eae86d',
        '1cb3370137dbcbd22e23b0b700acbf858bd5ec95d044fe1691463796a98c7157',
        '03f649904c0282ca8adbc02276c382df33ce026021acd80194e4b01afe095d9f')
DENY=dict(borrow_left=False,borrow_right=False,cross_left=False,cross_right=False)


def matches(row):
    return digest(row)==CID


def model():
    from business_map import BusinessMap, canonical
    from pilot_yard import generate
    base=generate()
    doc,settings=base.document,base.supplement
    road,=[f['properties'] for f in doc['features'] if f['properties']['id']=='static']
    road['obstype']=0
    settings['references']['static']['permissions']={'forward':dict(DENY)}
    return BusinessMap(canonical(doc),settings)


def geometry(site):
    ref=site.source.references['static']
    require((site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256)==HASHES
            and 'static' not in site.audit['issues'] and ref['permissions']['forward']==dict(DENY,code=3)
            and ref['permissions']['reverse']==dict(DENY,code=0) and ref['obstype']==0
            and ref['markings']==['broken'] and not ref['curbs'] and ref['direction']==108
            and ref['points']==[[130.,330.,0.],[230.,330.,0.]] and ref['maxspeed']==1.5
            and ref['width']['stations']==[[0.,4.5,1.5],[1.,4.5,1.5]],
            '禁借路段的几何、避停模式或双向权限')
    return site


def lp_decisions(path):
    """分开记录自由绕障、窄道分支和动态停车。不能由 is_bypass 单独推出禁借。"""
    files=logs(path,'glog/*/local_path_planner/local_path_planner_2*')
    missing=[]
    first={}
    counts=Counter()
    decision=re.compile(r'\[pathDeciderAndPlanning\] is_bypass=(\d+), is_narrow=(\d+), obstype=(\d+),')
    for file in files:
        name=str(file.relative_to(path))
        try:
            with open_log(path,file) as stream:
                for n,line in enumerate(stream,1):
                    match=decision.search(line)
                    if match:
                        key='bypass={},narrow={},obstype={}'.format(*match.groups())
                    else:
                        key=next((tag for tag in ('NARROW_STOP','NARROW_FUSION','DYNAMIC_STOP')
                                  if '['+tag+']' in line),None)
                    if key:
                        first.setdefault(key,dict(file=name,line=n,text=line.strip()))
                        counts[key]+=1
        except (OSError,ValueError) as exc:
            missing.append(dict(file=name,error=str(exc)))
    if not files:
        missing.append(dict(error='缺少 LP 决策日志'))
    return dict(files=[str(f.relative_to(path)) for f in files],missing=missing,counts=dict(counts),first=first)


class StopAudit:
    def __init__(self):
        self.uncertain=[]
        self.crossing=None
        self.low=1.5
        self.peak=None
        self.decisions=Counter()
        self.target=None
        self.last_decision=None
        self.accepted=0

    def sample(self,frame,previous,pose,shape,radius,swept,error,marks):
        t=frame['sim_ms']
        margin=331.5-max(y for x,y in swept)-error
        if margin<0:
            # 只取左侧分界线，其他道路越界由共用路界判定单独处理。
            margin,at,unknown=examine(previous or pose,pose,shape,radius,
                                      bounds=(-float('inf'),float('inf'),-float('inf'),331.5))
            if unknown:
                self.uncertain.append(t)
            if at is not None and self.crossing is None:
                self.crossing=dict(ms=t,fraction=at,observed_ms=t-50*(1-at) if previous else t)
                marks['forbidden_crossing']=t
        self.low=min(self.low,margin)
        if frame['plan_status']=='valid' and frame['trajectory']:
            lateral=max(abs(p[1]-330) for p in frame['trajectory'])
            if self.peak is None or lateral>self.peak['m']:
                self.peak=dict(ms=t,m=lateral)
        decision=frame['outputs'].get('ld') or {}
        stamp=decision.get('sdk_ms')
        sample=(stamp,decision.get('seq'))
        if (decision.get('valid') and 'forwarded' in marks and type(stamp) in (int,float)
                and marks['forwarded']<=stamp<=t and sample!=self.last_decision):
            self.last_decision=sample
            self.decisions[decision.get('reason','')]+=1
            if decision.get('stop') and str(decision.get('object')) in {
                    str(o['id']) for o in frame['objects']} and self.target is None:
                self.target=dict(ms=t,sdk_ms=stamp,seq=sample[1],object=decision['object'],reason=decision['reason'])
                marks['target_stop']=t
        tracker=frame['outputs'].get('tracker') or {}
        if (frame['control']['accepted'] and tracker.get('reason')=='planner_stop'
                and tracker.get('sequence')==frame['control']['sequence']):
            self.accepted+=1

    def finish(self,path,marks,low,counts):
        evidence=lp_decisions(path)
        modes=[k for k in evidence['counts'] if k.startswith('bypass=')]
        active=not evidence['missing'] and bool(modes) and all(k.startswith('bypass=0,') and k.endswith('obstype=0') for k in modes)
        inputs={key:[dict(value=list(k),count=n) for k,n in counts[key].items()]
                for key in ('gp','lp','widths','rules')}
        sequence=[marks.get(k) for k in ('started','forwarded','planner_stop','stopped')]
        wait=bool(None not in sequence and sorted(sequence)==sequence and low is not None
                  and low<=marks['stopped'] and marks['last']-low>=1000 and self.accepted
                  and self.target and self.target['ms']<=marks['stopped'] and 'passed' not in marks
                  and not self.crossing and not self.uncertain and self.peak is not None)
        return dict(required='禁止借道',free_bypass_disabled=active,lp=evidence,observed=inputs,
                    lane_margin_lower_m=self.low,crossing=self.crossing,unresolved=self.uncertain,
                    max_plan_offset=self.peak,stop_target=self.target,decision_frames=dict(self.decisions),
                    accepted_stop_frames=self.accepted,waiting_observed=wait,
                    independent_authorization='未通过')


def classify(result,context):
    """保留已证实的安全失败。双向换道标志及内部宽度不能使用左借例外。"""
    if result['algorithm']=='失败':
        return result
    if context['crossing']:
        return dict(result,algorithm='失败',reason='禁止借道时整车扫掠越过左侧分界线',
                    ms=context['crossing']['ms'])
    if not context['free_bypass_disabled']:
        detail='未核实局部规划全程处于避停模式'
    elif context['waiting_observed']:
        detail='已观测停车等待，仍缺独立禁借权限和真实路宽完整生效证据'
    else:
        detail='停因、扫掠或持续等待未完整核实'
    return dict(result,algorithm='证据不足',reason=detail,ms=result['last_ms'],obligations=False)
