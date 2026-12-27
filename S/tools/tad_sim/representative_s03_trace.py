"""S03 已锁定真实录制的只读复核入口，需先通过公共场景、SDK、审计、关闭台账和回放接入。"""
from collections import Counter
import json

from formal import INITIAL, digest, require
from formal_archive import Catalog
from formal_archive_inputs import restore
from formal_passage_frames import replay
from formal_passage_trace import finish
from formal_writer import completion
from probes.formal_s03_road_check import reason
from representative_s03_geometry import CURVES,reference_points,turns
from representative_s03 import validate
from representative_s03_audit import Audit
from site_map import graph_diff
from start_area import verify_reset


def identity(catalog,token,row):
    require(isinstance(catalog,Catalog),'只能读取本批关闭台账')
    run = catalog.recorded_run(token)
    entry,result = catalog.entries[token],catalog.results[token]
    m = run.manifest
    listing = run.listing()
    require(entry['campaign']==m['campaign'] and m['campaign']['cid']==digest(row)
            and entry['result']==digest(result) and result['locked'] and result['audit']=='verified'
            and completion(run)==result['completion'] and m['events_complete'] and not result.get('gaps')
            and m['mode']=='formal' and m['record'] is True and m['recording']=='locked'
            and run.run_id==m['request_id']==token and listing['selected']==INITIAL
            and set(listing['sdk_members'])==set(INITIAL) and not {'pilot','q18'}&m.keys(),
            '归档执行身份、原始条件、审计或 SDK 成员')
    snap = m['snapshot']
    site,scene = restore(run.path.parent.parent,snap,m['binding'])
    info = validate(snap,m['binding'],row,site=site,scene=scene)
    require(all(m['formal'].get(k)==v for k,v in info.items())
            and set(m['formal'])==set(info)|{'scope','plan','admission','rules','scene_binding'},
            '窄通道正式配置出现未核验条件')

    def read(key):
        return json.loads((run.path/(key+'.json')).read_bytes())

    module = read('module-readback')
    params = module['parameters']
    expected = {k:v for role in INITIAL for k,v in m['binding'][role]['values'].items()}
    epoch = module['epoch']
    require(len(expected)==405 and len(params)==410 and not module['differences'] and module['token']==token
            and digest({k:params[k] for k in expected})==digest(expected)
            and params['c1_control/task_id']==token and epoch==params['c1_control/scene_epoch']
            ==params['route_planner_node/diagnostics.scene_epoch']
            and params['route_map_server/map_file'].endswith('/sites/'+site.bundle.identity+'/effective.json')
            and params['route_planner_node/route_planner.glog_dir'].endswith('/runs/'+token+'/glog'),
            '地图、原始参数或任务代次')
    route,topic = read('route-map-service'),read('map-readback')
    require(not route['differences'] and not topic['differences'] and route['graph']==topic['graph']
            and topic['bundle_id']==site.bundle.identity and not graph_diff(site.source,route['graph']),
            '服务、话题或地图实际几何不符')
    sdk = read('sdk-execution')
    verify_reset(sdk['start'],sdk['goal'],snap)
    require(sdk['steps']==m['frame_count']==len(m['frame_write_us']) and sdk['first_sdk_ms']==0
            and sdk['last_sdk_ms']==m['last_ms']==50*(sdk['steps']-1) and m['step_ms']==50
            and sdk['task_start_ms'] is not None,'SDK 时钟和任务派发')
    return run,info,dict(epoch=epoch,dispatch_ms=sdk['task_start_ms'],params=digest(params),
                         graph=digest(route['graph']),scene=snap['scene_digest'])


def recorded(catalog,token,row):
    """仅用于关闭台账复核。原生重开、索引、双流和身份校验先于逐帧核验。"""
    run,info,config = identity(catalog,token,row)
    return trace(run,row,info,config)


def trace(run,row,info,config):
    """供已核身份的服务在入账前复算。返回原始证据及缺口，不自动签发或判定。"""
    from probes.first_wire import GP,LP,LD,VIS,WIDTH,RULE,GRID,OBJECTS,limit,read_logs
    from representative_s04_replay import Decisions
    from probes.pilot_readback import CHANNELS,wire
    from representative_s03_cdr import decode
    from probes.formal_narrow_check import TOPICS,markers

    token = run.run_id
    m = run.manifest
    expected = validate(m['snapshot'],m['binding'],row)
    require(run.locked and run.status=='complete' and m['mode']=='formal' and m['recording']=='locked'
            and m['events_complete'] and m['campaign']['cid']==digest(row) and m['request_id']==token
            and all(info.get(k)==v==m['formal'].get(k) for k,v in expected.items())
            and config.get('dispatch_ms') is not None and config.get('epoch') is not None,
            '正式锁定录制、条件、任务或派发回读不符')
    audit = Audit(row,token,config['epoch'])
    decisions = Decisions(run)
    bends=turns(row) if row['clause'] in CURVES else []
    channels = CHANNELS|{'native'}|{'wire:'+topic for topic in (*TOPICS,GRID,VIS,LD)}
    signals,commands,last = {},{},{}
    counts = {key:Counter() for key in ('gate','distance_m','gp','lp','width','map','ld')}
    setup = m['binding']['weather']
    for index,f in enumerate(run.frames(channels)):
        t = index*50
        weather = f['weather']
        native = weather['native']
        require(f['sim_ms']==t and weather['setting']==setup['initial'] and weather['effects']==setup['effects']
                and not weather['override'] and ((native['quality']=='valid' and native['values']==weather['setting'])
                or (not t and native['quality']=='missing')), '天气干预或帧时序不符')
        if not t:
            snap = m['snapshot']
            verify_reset([f['x'],f['y'],f['yaw']],snap['goal_pose'],snap)
        packet=dict(f['world'])
        received=packet.pop('traffic_received')
        require(received is bool(f['native_messages']['TRAFFIC']) and
                (packet.pop('traffic_time') is not None)==received and packet.pop('observed_ms')==t
                and not packet.get('latest_events') and not f['navigation']['commands'],
                '窄通道原生来源、任务或回读时刻')
        if abs(f['speed'])>.05:
            require(f['control']['accepted'] and f['outputs']['applied_task']==token+'/1','运动中拒控或任务错配')
        audit.step(dict(f,world=packet))
        decoded = {}
        decisions.step(f,audit.receipts.ids,matched=audit.receipts.marker,decoded=decoded)
        messages = dict(f['wire'])
        for topic in (GP,LP,WIDTH,RULE,GRID,OBJECTS,VIS,LD):
            for rec in messages.pop(topic,[]):
                origin = 'S.rx' if topic==LD else 'S.monitor'
                require(rec['source']==origin and 0<=rec['observed_sdk_ms']<=t,'消息来源或观测时刻')
                # 两项复核共用这一帧同一条原始消息的完整 ROS 解码。
                msg = decoded.pop(id(rec)) if topic in (OBJECTS,VIS,LD) else decode(rec)
                if topic in (GRID,OBJECTS):
                    audit.receipts.bridge(t,rec,msg,grid=topic==GRID)
                elif topic==VIS:
                    # 只把已对齐原始日志、序号、标签与完整源帧的快照传给 audit。
                    continue
                elif topic==LD:
                    status = (reason(msg.road_width_context,'width'),reason(msg.map_element_context,'map'))
                    counts['ld'][' / '.join(status)] += 1
                elif topic==GP:
                    for curve in msg.curves:
                        reference_points(curve,bends)
                        counts['gp'][limit(curve.limit)] += 1
                elif topic==LP:
                    if msg.has_curve:
                        reference_points(msg.curve,bends)
                    counts['lp'][limit(msg.nav_limit)] += 1
                else:
                    scope = 'width' if topic==WIDTH else 'map'
                    counts[scope][reason(msg,scope)] += 1
        require(not decoded,'未逐条复核本帧决策、标记或转发')
        for topic in TOPICS:
            for rec in messages.pop(topic,[]):
                data = markers(topic,rec,t)
                if data:
                    name,value = data
                    signals.setdefault(name,value)
                    if value.get('ready'):
                        signals.setdefault(name+'_ready',value)
        wire(dict(f,wire=messages),counts,commands,audit.marks)
        last = f

    require(last and last['sdk_ms']==m['last_ms'] and audit.scan.frames==m['frame_count']==sum(counts['gate'].values())
            and audit.dispatch==config['dispatch_ms'] and audit.index==run.events,
            '原始帧数、派发、控制或事件索引差异')
    finish(run.outcome,last,audit.marks,info['observation_ms'])
    data = audit.result()
    data['ld']=decisions.summary()
    expected = {(road,1.5,6.,0,0,0,3) for road in info['roads']}
    for key in ('gp','lp'):
        require(counts[key].keys()<=expected, '规划路段实际几何、车道、方向或限速')
        if not counts[key]:
            data['gaps'].append(key+' 路径缺失')
        counts[key] = [dict(value=list(k),count=v) for k,v in counts[key].items()]
    for key in ('width','map','ld'):
        if not counts[key] or any('无效' in value for value in counts[key]):
            data['gaps'].append(key+' 上下文无效或缺失')
    if data['receipts']['invalid_grid']:
        data['gaps'].append('P1 占用图无效')
    timeline = dict(data['marks'],start=0,last=m['last_ms'])
    for kind in ('minimum','contacts'):
        for k,v in data['sweep'][kind].items():
            timeline[kind+'.'+k] = v['ms']
            if 'interval_start' in v:
                timeline['prior.'+k] = v['interval_start']
    for i,v in enumerate(data['sweep']['unresolved']):
        timeline['unresolved.'+str(i)] = v['ms']
    for i,stop in enumerate(data['stops']):
        timeline.update({f'stop.{i}.{k}':v for k,v in stop.items()})
    for k,v in signals.items():
        timeline.update({k:v['ms'],k+'.source':v['source_ms']})
    for i,msg in enumerate(data['receipts']['transitions']):
        timeline[f'visible.{i}'] = msg['first_ms']
        for layer in ('forwarded','grid','ld'):
            rec = msg[layer]
            if rec:
                timeline[f'{layer}.{i}'] = rec['frame']
                timeline[f'{layer}.{i}.source'] = rec.get('source_ms',rec.get('sample_ms'))
    require(all(0<=v<=m['last_ms'] and v%50==0 for v in timeline.values()),'关键帧不在录制时刻')
    timeline = {key:int(t) for key,t in timeline.items()}
    return dict(run=token,cid=digest(row),scope='S03 锁定实录独立复核，未作平台或算法判定',
                readback=config,signals=signals,counts=counts,logs=read_logs(run.path),timeline=timeline,
                replay=replay(run,timeline),**data)
