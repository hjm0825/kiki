"""Compile an immutable Q28-R1 slot without touching any previous run, profile or binding."""
from functools import lru_cache
import json
from pathlib import Path

from adapter.formal_obstacles import definition
from business_map import BusinessMap, canonical, parse
from first_cases import observation, MODEL
from formal import digest, PLAN, require
import formal_scene
import formal_stop
import representative_cases
import scope
from site_map import SiteMap, files

from .graph import graph
from .operations import external_ops


@lru_cache(maxsize=1)
def _rows():
    rows=scope.positions()
    require(len(rows)==4026 and sum(p['layer']=='核心' for p in rows)==411,'Q28-R1 分层分母变化')
    return tuple(rows)


def _position(slot):
    if type(slot) is not int or not 1<=slot<=len(_rows()):
        raise ValueError('位置号须为 1 至 4026 的整数')
    p=_rows()[slot-1]
    require(p['slot']==slot and digest(p['condition'])==p['cid'] and p['id']==p['condition']['id'],
            '位置与原始条件不匹配')
    return p


def _registered(row):
    if row['category'] in ('S01','S02'):
        return formal_scene.implemented(row) or formal_stop.matches(row)
    return digest(row) in representative_cases.selected()


def _source_model(row):
    if row['category'] in ('S01','S02'):
        return formal_stop.model() if formal_stop.matches(row) else formal_scene.model(row['params']['lane_m'])
    return representative_cases.driver(row).model(row)


_SITES={}
_SITES_BY_SOURCE={}


def _checked_model(row, hashes):
    bundle=hashes[0]
    if bundle not in _SITES:
        model=_source_model(row)
        manifest,parts=files(model)
        expected=tuple(manifest[k] for k in ('bundle_id','map_sha256','xodr_sha256'))
        require(expected==tuple(hashes),'正式场地三项摘要不匹配')
        _SITES[bundle]=(model,manifest,parts['effective.json'],parts['simulation.json'])
    model,manifest,*_=_SITES[bundle]
    require(tuple(manifest[k] for k in ('bundle_id','map_sha256','xodr_sha256'))==tuple(hashes),
            '场地图包被替换')
    return model,manifest


def _program(row,data,hashes):
    category=row['category']
    draft=data['draft']
    program=dict(events=draft.get('events',{}),elements=draft.get('added',{}))
    if category in ('S01','S02'):
        if formal_scene.event_supported(row):
            program['formal_obstacle']=definition(row,data['barriers'],formal_scene.layout(row)[0])
        return program
    module=representative_cases.driver(row)
    cid=digest(row)
    info=dict(condition_id=row['id'],condition_sha256=cid,source=PLAN)
    snapshot=dict(bundle_id=hashes[0],barriers=data['barriers'],
                  business=dict(draft=draft,elements=program['elements']))
    if category=='S03':
        trigger=module.trigger(row)
        if trigger:
            info['obstacle_trigger']=trigger
        if 's03_walls' in data:
            info['s03_walls']=snapshot['s03_walls']=data['s03_walls']
    elif category=='S04':
        info['s04']=module.definition(row)
        from representative_s04_world import program as s04_program
        if module.blockers(row):
            # Unverified P1 permissions are never passed into the old P1 entry point.
            return s04_program(row)
    else:
        info.update(business_selection=module.SELECTION,business_inputs=digest(data))
        if module.blockers(row):
            return program
    return representative_cases.world_program(snapshot,info,row)


def _requirements(row,program):
    """Execution evidence still required outside the world actor generator."""
    c,clause,p=row['category'],row['clause'],row['params']
    needs=[]
    if c=='S03':
        if 'formal_walls' in program: needs.append('analytic_walls')
        if 'formal_obstacle' in program: needs.append('pose_trigger')
    if c=='S04':
        if clause=='Q22.12' and 'permission_interval_s' in p: needs.append('traffic_permit')
        if p.get('borrow'): needs.append('borrowing_permission')
        if clause=='Q22.14': needs.append('actor_drive')
        if p.get('overtake'): needs.append('overtake_policy')
        if p.get('occupy_opposite'): needs.append('opposite_lane_permission')
        if clause=='Q22.24': needs.append('occlusion_and_intervention')
        if clause=='Q22.25': needs.append('priority_and_stop_line')
    if c=='S05': needs.append('traffic_permit')
    if c=='S06': needs.append('dock_geometry_and_measurement')
    if c=='S07': needs.append('obs_check')
    if c=='S08': needs.append('blockage_and_route_activation')
    if c=='S09': needs.append('fault_injection_and_receipt')
    return needs


@lru_cache(maxsize=256)
def _compile(first):
    row=_position(first)['condition']
    registered=_registered(row)
    owner='S-Q28-R1' if registered else 'P2-Q28-R1'
    if registered:
        hashes=formal_scene.hashes(row)
        origin,roads,station,lateral=formal_scene.layout(row)
        positions=formal_scene.positions(row)
        data=formal_scene.inputs(row)
        program=_program(row,data,hashes)
        model,manifest=_checked_model(row,hashes)
        reasons=[]
        if row['category']=='S04' and representative_cases.driver(row).blockers(row):
            from .dynamic import product
            from representative_s04_map import axis
            program,reasons=product(row,data,axis(row),source=program)
            owner='P2-Q28-R1'
        # S08 and S09 operate through the P2 host. Missing actions remain missing_external_ops.
    else:
        from .extensions import extra
        compiled=extra(row)
        if not compiled:
            reason='该条件的地图、实体或触发回读尚无对应实现'
            if row['category']=='S03':
                family={'Q21.6':'转弯实体与扫掠','Q21.7':'连续弯道实体与扫掠','Q21.8':'渐变墙解析',
                        'Q21.9':'横穿位姿触发','Q21.11':'对向实体与会车','Q21.12':'对向实体与会车',
                        'Q21.15':'单墙漏检实体','Q21.16':'实车位置触发投放'}.get(row['clause'],'几何')
                reason=row['clause']+' 扩展条件未接入'+family+'的独立场景与回读'
            return canonical(dict(supported=False,reasons=[reason],requirements=_requirements(row,{})))
        model,positions,layout,data,program,reasons=compiled
        origin,roads,station,lateral=layout
        cached=_SITES_BY_SOURCE.get(model.identity)
        if cached is None:
            cached=files(model)
            _SITES_BY_SOURCE[model.identity]=cached
        manifest,parts=cached
        hashes=tuple(manifest[k] for k in ('bundle_id','map_sha256','xodr_sha256'))
        _SITES.setdefault(hashes[0],(model,manifest,parts['effective.json'],parts['simulation.json']))
    if row['clause']=='Q26.2' and 'q26_clear' in program['events']:
        # Preserve the sealed S draft in inputs. Only NAV's two-factor evidence may
        # start the product removal clock; the old draft measures standing alone.
        program=dict(program,events={},p2_clearance={'source':digest(program),
                     'wait_ms':row['params']['clear_after_ms'],'clock':'NAV.blocked_since_ns'})
        owner='P2-Q28-R1'
    layout=dict(origin=origin,roads=roads,station=station,lateral=lateral)
    g=graph(model,row['category'],layout,positions)
    if row['category']=='S04' and row['params'].get('occupy_opposite'):
        from .graph import opposite
        opposite(g,model,row)
    timeout_ms=1000*row['params'].get('observe_s',90 if row['category']=='S04' else 180)
    if 'via' in positions and row['category'] in ('S05','S07'):
        timeout_ms=max(timeout_ms,300000)
    return canonical(dict(supported=not reasons,reasons=reasons,requirements=_requirements(row,program),
                          bundle_id=hashes[0],map_sha256=hashes[1],xodr_sha256=hashes[2],
                          config_sha256=manifest['config_sha256'],layout=layout,positions=positions,
                          inputs=data,objects=data['barriers'],draft=data['draft'],program=program,
                          sensor=observation(),graph=g,timeout_ms=timeout_ms,
                          source=owner))


def compile_case(slot,*,supplement=None,module_profile=None):
    """Return plain JSON. 'supported' means this world can be constructed, never a run verdict."""
    pos=_position(slot)
    row=pos['condition']
    common=json.loads(_compile(slot-pos['rep']+1))
    task=dict(**pos,case_id=row['id'],display_id=f'P{slot:04d}',label=row['name'],plan_sha256=PLAN,
              category=row['category'],clause=row['clause'],trigger=row['trigger'],model_sha256=MODEL,
              sensor_seed=row['sensor_seed'],step_ms=50,external_ops=external_ops(row),**common)
    if row['category']=='S07':
        task['obs_rule']=dict(polygon=[[-1.,1.5],[3.,1.5],[3.,3.5],[-1.,3.5]])
    if row['clause'] in ('Q23.8','Q24.6'):
        from .business_bridge import profile
        task['business_challenge']=profile(row)
    from ..operator_input import PROFILE, configure as operator_case
    from . import destination
    from .. import edited
    from ..speed_exercise import PROFILES, configure as speed_case
    if edited.selected(supplement) or module_profile is not None:
        edited.configure(task,supplement,module_profile)
    elif supplement in PROFILES:
        speed_case(task,supplement)
    elif destination.custom(supplement):
        require(task.get('supported') is True and task.get('bundle_id') in _SITES,'场地未就绪')
        destination.configure(task,supplement,_SITES[task['bundle_id']][0])
    elif supplement==PROFILE:
        operator_case(task)
    elif row['clause']=='Q25.6' and supplement is not None:
        # The original add/remove draft and first side-walk remain separately
        # reproducible. Never plan or count these diagnostics as an extra slot.
        from .extensions import program as original_program
        from .presence import program as side_walk
        require(supplement in ('Q25.6-static-v0','Q25.6-side-walk-v1'),'未登记的区域检测补充脚本')
        baseline=original_program(task['inputs'])
        require(digest(baseline)==task['program']['source_program_sha256'],'区域检测源脚本发生变化')
        task['program']=baseline if supplement=='Q25.6-static-v0' else side_walk(row,baseline,version=1)
        task.update(supplement=supplement,layer='新增',source='P2-'+supplement,
                    label=task['label']+' '+supplement,
                    display_id=task['display_id']+'-'+supplement)
    elif row['clause']=='Q25.8' and supplement is not None:
        from .crossing import configure
        configure(task,supplement)
    elif row['category']=='S08' and supplement is not None:
        from .reroute import configure
        configure(task,supplement)
    elif row['clause']=='Q27.9' and supplement is not None:
        from ..attempt import AFTER_STOP
        require(supplement==AFTER_STOP and row['params']['invalid']=='旧轨迹' and
                slot in (4003,4004,4005),'仅对旧轨迹原条件登记停稳后重试专项')
        task.update(supplement=supplement,layer='新增',source='P2-'+supplement,
                    label=task['label']+' '+supplement,
                    display_id=task['display_id']+'-'+supplement)
    elif row['clause']=='Q27.3':
        from .protection import configure
        configure(task,supplement)
    else:
        require(supplement is None,'该条件没有补充实体专项')
    raw=canonical(task)
    return dict(json.loads(raw),case_sha256=digest(task))


def verify(case):
    require(type(case) is dict and 'slot' in case,'缺少场景位置')
    require(canonical(case)==canonical(compile_case(case['slot'],supplement=case.get('supplement'),
                                                    module_profile=case.get('module_profile'))),'场景、触发、道路或重复身份被修改')


class _DirectedEndpoints:
    """Only project the endpoints onto the straight home lane. Keep S's audit and road grants."""
    def __init__(self,site,case,key):
        ref=site.source.references[key]
        p=case['condition']['params']
        left=key=='pilot_follow'
        require((left and case['category']=='S04' and p.get('borrow') is True)
                or (key=='static' and case['category']=='S01' and p.get('borrow')=='右'),
                '借道条件与所属车道不符')
        edge,=case['graph']['edges']
        grants=ref['permissions']
        require(case['layout']['roads']==[key] and edge['source_id']==key
                and site.audit['issues'][key]==['路缘或跨线、借道授权需核对独立执行通道']
                and grants['forward']==dict(code=3,borrow_left=left,cross_left=left,
                                            borrow_right=not left,cross_right=not left)
                and grants['reverse']==dict(code=0,borrow_left=False,cross_left=False,
                                             borrow_right=False,cross_right=False)
                and not ref['curbs'] and ref['direction']==108
                and edge['borrow_left'] is left and edge['borrow_right'] is (not left)
                and ref==_SITES[case['bundle_id']][0].references[key],
                '借道有向地图与独立执行约束不一致')
        a,b=ref['points']
        require(a[0]<b[0] and a[1]==b[1] and
                all(min(w[1:])>=1.5 for w in ref['width']['stations'])
                and all(q['road']==key and q['pose'][1]==a[1] and q['pose'][2]==0.
                        for q in (case['positions']['start'],case['positions']['goal'])),
                '借道起终点必须在本车道实测中心线上')
        self.first,self.last,self.y=a[0],b[0],a[1]

    def road_pose(self,x,y,yaw=None):
        import math
        require(math.isfinite(x) and math.isfinite(y) and self.first<=x<=self.last and
                abs(y-self.y)<=1.5 and (yaw is None or math.isfinite(yaw) and
                abs(math.remainder(yaw,math.tau))<=.002),'起终点超出本车道或方向不一致')
        return x,y,0.


def reset_geometry(site,case):
    """Validate the loaded S map without assigning new slots to P1's selected subset."""
    verify(case)
    require(case['supported'],'场景条件不支持原生派发')
    row=case['condition']
    if _registered(row):
        # Even a P2-specific action on a registered site keeps S's original checks.
        checked=formal_scene.geometry(site,row)
        if case.get('destination'):
            # Re-open the actual native geometry. The original condition's
            # own start and endpoint checks do not attest to a selected goal.
            point=case['positions']['goal']['pose']
            checked.road_pose(*point)
        if checked is not site or case['category']!='S04':
            return checked
    keys=('bundle_id','map_sha256','xodr_sha256','config_sha256')
    require(all(site.manifest[k]==case[k] for k in keys) and
            site.bundle.identity==case['bundle_id'] and
            site.source.identity==_SITES[case['bundle_id']][0].identity,
            'P2 场地地图、配置或原生道路与条件不一致')
    if case['program'].get('formal_walls',{}).get('source')=='P2-Q21-bend-v1':
        from .curved import inspect
        inspect(site,case)
    roads=set(case['layout']['roads'])
    if len(roads)==1 and roads.intersection(site.audit['issues']):
        key,=roads
        require(key in site.audit['mapping'],'缺原生参考线')
        return _DirectedEndpoints(site,case,key)
    for k in ('start','goal'):
        point=case['positions'][k]
        roads.add(point['road'])
        site.road_pose(*point['pose'])
    require(roads and all(key in site.source.references and key in site.audit['mapping']
            and key not in site.audit['issues'] for key in roads),'P2 场景引用的原生道路未通过地图核验')
    return site


def site_model(case):
    verify(case)
    require(case.get('bundle_id') in _SITES,'无可物化的地图')
    _,_,raw,supplement=_SITES[case['bundle_id']]
    return BusinessMap(raw,parse(supplement))


def materialize(case,state):
    """Use only the caller's separate run tree. Existing bundles are independently re-opened."""
    state=Path(state)
    source=site_model(case)
    site=SiteMap.publish(state,source)
    require(site.bundle.identity==case['bundle_id'] and site.bundle.map_sha256==case['map_sha256'] and
            site.bundle.xodr_sha256==case['xodr_sha256'] and site.manifest['config_sha256']==case['config_sha256'],
            '运行地图、业务配置或原生道路摘要错误')
    return site
