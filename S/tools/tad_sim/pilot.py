"""Q28.1 限定试跑。在初次冻结、准备及 SDK 加载时分别核验。"""
import gzip
import hashlib
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

from adapter import weather
from ego_config import INITIAL
from first_cases import MODEL, observation, left_geometry
from module_binding import digest
from release_store import identity, FROZEN

PLAN = '00abb248b34ce1139a20fa2cbd7c576774a8b4fb2b68cd28847cc6f06d421e13'
CHECKS = 'a88431532924e73079d025e6018f350bf539f71e91d8d88327f78f3c8e1a9585'
SELECTION = 'dfeb1988732cc006113b3bd14a9466394414a3eabebeb50686ff0f078a73acd1'
BUNDLE = '29ddafbb287de23f7422e23318850c2c272265fae6acd26e4f3a7e5e760865cf'
INDICES = (0,2,3, 90,128,200, 211,219,223, 601,613,625, 1058,1059,1062,
           1134,1135,1136, 1200,1201,1202, 1232,1234,1235, 1298,1299,1301)
AREAS = dict(S03='narrow', S04='follow', S05='traffic', S06='dock',
             S07='obs', S08='block', S09='recovery')
REASONS = (
    '基准左绕','右缘贴边、车道内通行','相邻车道干扰对照',
    '同侧密集','错位换侧','下游全幅封闭',
    '宽门对照','接近车宽','小于车宽',
    '低速近距','中速中距','限速远距',
    '立即许可','延迟许可','无许可对照',
    '低于分档点 1 mm','分档等号','高于分档点 1 mm',
    '检测内侧','检测等号','检测外侧',
    '10 秒判定前 5 秒','判定边界','判定后一步',
    '连续缺两帧','连续缺十帧','连续缺四十帧')


def require(ok, issue):
    if not ok:
        raise ValueError('试跑核验失败 · '+issue)


def selected(path):
    raw=gzip.decompress(Path(path).read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'条件清单')
    plan=json.loads(raw)
    rows=[plan['conditions'][i] for i in INDICES]
    require(digest(rows)==SELECTION and all(plan['slots'][3*i]['cid']==digest(r)
            for i,r in zip(INDICES,rows)), '条件身份')
    return rows


def name(row):
    return '试跑'+row['id']


def layout(row):
    cat=row['category']
    if cat in ('S01','S02'):
        require(row['params']['borrow']=='左','仅允许同向左借道')
        return (130.,330.), ('static',), (10.,90.), (-1.5,4.5)
    from pilot_yard import ORIGINS, ROADS
    area=AREAS[cat]
    span={'S04':(10.,190.),'S08':(0.,100.)}.get(cat,(10.,90.))
    w=1.5 if cat in ('S04','S05') else 3.
    return ORIGINS[area], ROADS[area], span, (-w,w)


def positions(row):
    (x,y),roads,(start,end),_=layout(row)
    return {k:dict(kind=k,road=road,pose=[x+s,y,0.])
            for k,road,s in [('start',roads[0],start),('goal',roads[-1],end)]}


def inputs(row):
    cat,p=row['category'],row['params']
    (x,y),_,_,_=layout(row)
    if cat in ('S06','S07'):
        from pilot_business import build
        return build(row,x,y)
    if cat not in ('S01','S02','S03'):
        from pilot_events import build
        return build(row,x,y)
    obstacles=p.get('obstacles')
    if cat=='S03':
        obstacles=[dict(s_m=p['s_m'],length_m=p['depth_m'],width_m=w,y_m=sign*(3.-w/2))
                   for sign,w in [(1,p['left_wall_m']),(-1,p['right_wall_m'])]]
    return dict(draft={},barriers=[dict(event=f'pilot_{i}',at_ms=0,command=dict(
        op='add',id=i,x=x+obj['s_m'],y=y+obj['y_m'],yaw=0.,length=obj['length_m'],
        width=obj['width_m'],height=1.)) for i,obj in enumerate(obstacles,1)])


def geometry(site,row):
    require(site.bundle.identity==BUNDLE,'综合场版本')
    origin,roads,span,(right,left)=layout(row)
    if roads==('static',):
        return left_geometry(site)
    x,y=origin
    for key in roads:
        ref=site.source.references[key]
        require(key not in site.audit['issues'] and ref['direction']==108 and ref['maxspeed']==1.5
                and ref['width']['stations']==[[0.,left,-right],[1.,left,-right]]
                and all(b==y for a,b,z in ref['points'])
                and ref['points'][0][0]==x and ref['points'][-1][0]>x,key+' 方向、宽度或限速')
        x=ref['points'][-1][0]
    require(x-origin[0]==(200 if row['category']=='S04' else 100),'道路长度')
    return site


def native_site(site,scene,row):
    from map_scenes import scene_documents
    require(scene.name==name(row),'场景名称')
    docs=scene_documents(site,scene.name,positions(row),scene.traffic_path.name)
    for path,doc in zip((scene.scenario_path,scene.traffic_path),docs):
        require(ET.tostring(ET.parse(path).getroot())==ET.tostring(doc.getroot()),'原生任务或交通')
    return geometry(site,row)


def validate(snapshot,binding,row):
    require(not snapshot.get('first_case') and snapshot['scene_name']==name(row)
            and snapshot['bundle_id']==BUNDLE and snapshot['model_sha256']==MODEL
            and snapshot['step_ms']==50 and binding['ego']=='Ego_001'
            and binding['scene_id']==snapshot['scene_id'],'场景、步长、车型或场地')
    for role,version in INITIAL.items():
        entry=binding[role]
        frozen=next(v for v in FROZEN.values() if v['display']==version)
        require(entry['identity']==identity(frozen['registration']) and not entry['overrides'],version)
    for key,obj in positions(row).items():
        require(math.dist(snapshot[key+'_pose'],obj['pose'])<1e-5,key+' 位姿')
    require(snapshot['start_speed']==0 and not snapshot['waypoints'] and not snapshot['scene_objects']
            and not snapshot['traffic_events'] and snapshot['traffic_random_seed']==row['seed']==55,'任务与交通')
    require(binding['observation']==observation() and row['sensor_seed']==1
            and binding['weather']==dict(weather.factory(),override_file=True),'天气与感知')
    expected=inputs(row)
    require(snapshot['barriers']==binding.get('barriers',[])==expected['barriers'],'障碍布置')
    business=snapshot.get('business',{})
    require(business.get('draft',{})==expected['draft']
            and business.get('elements',{})==expected['draft'].get('added',{}),'业务元素或事件')
    origin,roads,_,limits=layout(row)
    return dict(condition_id=row['id'],condition_sha256=digest(row),source=PLAN,selection=SELECTION,
                origin_m=list(origin),lateral_m=list(limits),roads=list(roads),
                independent_authorization='未通过' if roads==('static',) else '不适用',
                observation_ms=row['params'].get('observe_s',180)*1000)


def check_plan(plan):
    rows=plan['conditions']
    require(plan['options']['repeats']==1 and plan['options']['versions']==[INITIAL]
            and plan['planned']==len(rows)==27 and digest([r['condition'] for r in rows])==SELECTION,
            '本轮九类条件与顺序')
    for r in rows:
        c=r['condition']
        require(r['category']==c['category'] and r['name']==name(c) and r['bundle']==BUNDLE
                and r['id']==r['scene_id'] and r['frozen_cid']==digest(c)
                and r['seed']==c['seed'] and r['sensor_seed']==c['sensor_seed'],'计划条目')


def verify_run(state,manifest):
    """两侧都从当前未提交尝试反查已准入批次。不能用请求体自报的条件放行。"""
    from campaign import Ledger
    from batch_runtime import reference
    require(manifest.get('mode')=='pilot' and not manifest.get('baseline_id')
            and manifest.get('record') is True and manifest.get('recording')=='locked'
            and manifest['step_ms']==50 and 'q18' not in manifest,'阶段与锁定')
    ledger=Ledger(state)
    with ledger.transaction() as db:
        active=db.execute("""SELECT s.*,b.config,b.rules FROM attempts a JOIN slots s ON s.slot=a.slot
            JOIN batches b ON b.id=s.batch WHERE a.id=? AND a.result IS NULL AND s.result IS NULL
            AND b.stage='pilot'""",(manifest['request_id'],)).fetchone()
        require(active is not None,'缺少本轮活动尝试')
        plan=ledger._read(db,active['config'])
    check_plan(plan)
    require(json.loads(active['rules'])==dict(evidence=CHECKS,plan=active['config']),'准入依据')
    row=next((r for r in plan['conditions'] if digest(r)==active['cid']),None)
    require(row and active['rep']==1 and active['side']==0 and active['kind'] in ('original','retest'),
            '条件摘要与尝试')
    ref=dict(reference(dict(active,versions=INITIAL)),scene_id=row['id'],revision=row['revision'],
             defaults_revision=row['defaults_revision'])
    require(manifest.get('campaign')==ref,'执行位置与计划不符')
    snap,binding=manifest['snapshot'],manifest['binding']
    raw=dict(snap)
    if 'native_scene_digest' in raw:
        raw['scene_digest']=raw.pop('native_scene_digest')
    require(raw['scene_id']==row['id'] and [digest([binding,raw])]==row['checked'],'已重开场景与版本')
    info=validate(raw,binding,row['condition'])
    return dict(info,plan=active['config'],admission=CHECKS),row['condition']
