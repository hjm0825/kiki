"""候选通用回读，保留静障分支，对固定窄道单独检查单车道和两端节点。"""
import json

from formal import INITIAL,PLAN,digest,require
from formal_scene import VALUES
import formal_s03
from start_area import verify_reset


def edge_of(graph,info):
    narrow = info['roads']==['pilot_straight']
    if narrow:
        require(info['origin_m']==[150.,370.] and info['lateral_m']==[-3.,3.] and
                info['independent_authorization']=='不适用' and
                not {'obstacle_trigger','strict_stop'} & info.keys(),'窄通道身份')
        expected = (6.,6.,0,0,1.5,108,0)
        nodes = [[150,370,0],[250,370,0]]
    else:
        require(info['roads']==['static'] and info['origin_m']==[130.,330.] and
                info['independent_authorization']=='未通过','静障身份')
        lane = -2*info['lateral_m'][0]
        require(info['lateral_m'][1]==1.5*lane and 2<=lane<=3,'静障宽度')
        expected = (lane,2*lane,1,0,1.5,108,0 if info.get('strict_stop') else 1)
        nodes = [[130,330,0],[230,330,0]]
    edges = [e for e in graph['edges'] if e['id']==info['roads'][0]]
    require(len(edges)==1,'路段不唯一')
    edge = edges[0]
    require(tuple(edge[k] for k in ('width','roadwidth','left','right','speed','direction','obstype'))==expected
            and [graph['nodes'][edge[k]] for k in ('start','end')]==nodes,'实际路段或节点漂移')
    return edge


def identity(m,row,*,site=None,scene=None):
    snap,binding = m['snapshot'],m['binding']
    require(formal_s03.matches(row) and m['mode'] in ('pilot','formal') and
            all(digest(binding[k]['values'])==VALUES[k] for k in INITIAL),'窄通道条件或参数')
    if m['mode']=='pilot':
        import pilot
        require('formal' not in m,'试跑混入正式身份')
        expected = pilot.validate(snap,binding,row)
    else:
        require('pilot' not in m and m['campaign']['cid']==digest(row),'正式条件身份')
        require(site is not None and scene is not None,'缺少待比对的原生场景')
        expected = formal_s03.validate(snap,binding,row,site=site,scene=scene)
    info = m[m['mode']]
    require(info['source']==PLAN and all(info[k]==v for k,v in expected.items()),'窄通道实际配置')
    return info


def inspect(run,info):
    def load(key):
        return json.loads((run.path/(key+'.json')).read_bytes())

    m = run.manifest
    listing = run.listing()
    token = run.run_id
    require(m['mode'] in ('pilot','formal') and info==m[m['mode']] and m['recording']=='locked' and
            run.locked and run.status=='complete' and m['run_id']==m['request_id']==token and
            listing['selected']==INITIAL and set(listing['sdk_members'])==set(INITIAL),'锁定运行与 SDK 成员')
    module = load('module-readback')
    params = module['parameters']
    epoch = module['epoch']
    expected = {k:v for role in INITIAL for k,v in m['binding'][role]['values'].items()}
    snap = m['snapshot']
    bundle = snap['bundle_id']
    require(len(expected)==405 and len(params)==410 and not module['differences'] and module['token']==token
            and digest({k:params[k] for k in expected})==digest(expected)
            and params['c1_control/task_id']==token and epoch==params['c1_control/scene_epoch']
            ==params['route_planner_node/diagnostics.scene_epoch']
            and params['route_map_server/map_file'].endswith('/sites/'+bundle+'/effective.json')
            and params['route_planner_node/route_planner.glog_dir'].endswith('/runs/'+token+'/glog'),
            '原始参数、地图路径或任务代号')
    road,topic = load('route-map-service'),load('map-readback')
    require(not topic['differences'] and not road['differences'] and topic['bundle_id']==bundle
            and topic['graph']==road['graph'],'地图服务与消息回读')
    edge = edge_of(road['graph'],info)
    sdk = load('sdk-execution')
    verify_reset(sdk['start'],sdk['goal'],snap)
    require(sdk['steps']==m['frame_count']==len(m['frame_write_us']) and sdk['first_sdk_ms']==0
            and sdk['last_sdk_ms']==m['last_ms']==50*(sdk['steps']-1) and m['step_ms']==50
            and sdk['task_start_ms'] is not None,'SDK 时钟和任务派发')
    return dict(epoch=epoch,parameters=len(params),parameters_sha256=digest(params),
                readback_ms=module['sdk_ms'],dispatch_ms=sdk['task_start_ms'],road=edge)
