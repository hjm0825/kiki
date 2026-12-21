"""只读核对 Q18 锁定录制。使用已安装的 ROS 消息类型，不创建节点或发布消息。"""
import base64
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re
import sys
import zlib

from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
from history import read_run
from first_cases import require, run_config
from release_store import digest_file

WIDTH='/map/road_width_context'
RULE='/map/map_element_context'
GP='/global_route_path'
LP='/local_planner/planning_input'
VIS='/local_decision/dynamic_decision_markers'
GRID='/perception/obstacle_map'
OBJECTS='/perception/obstacles'
CMD='/sim/control_cmd'
APPLIED='/sim/applied_control'
LD='/local_decision/local_decision_frame'
TRAJ='/trajectory_infos'
TOPICS=(WIDTH,RULE,GP,LP,VIS,GRID,OBJECTS,CMD,APPLIED,LD,TRAJ)
message=lru_cache(None)(get_message)


def limit(m):
    return m.name,m.maxspeed,m.lanewidth,m.left_lanenum,m.right_lanenum,m.obstype,m.direct


def stamp(t):
    return t.sec*1000+t.nanosec/1e6


def read_logs(path):
    from recording_storage import logs, open_log
    out={}
    first={}
    for key,pattern in [('ld','glog/local_decision_2*'),('lp','glog/*/local_path_planner/local_path_planner_2*')]:
        for filename in logs(path,pattern):
            with open_log(path,filename) as stream:
                for n,line in enumerate(stream,1):
                    if key=='ld':
                        if '[输入快照]' not in line or 'received_perception=1' not in line:
                            continue
                        tag='LD 收到空对象' if ' objects=0 ' in line else 'LD 收到对象和预测'
                    elif '[INPUT /occupancy_grid]' in line:
                        tag='LP 栅格回调'
                    elif '[INPUT /segmented_cloud_pure]' in line:
                        tag='LP 空点云' if 'empty cloud' in line else 'LP 非空点云'
                    elif '[NARROW_STOP] blocked:' in line:
                        tag='LP 窄通道停车'
                    elif '[setLimit]' in line and 'cfg_max_linear=' in line:
                        tag='LP 速度上限'
                    elif '[setPlan]' in line and 'limit.name=' in line:
                        tag='LP 路径'
                    else:
                        continue
                    if tag not in first:
                        first[tag]=dict(file=str(filename.relative_to(path)),line=n,raw=line.strip())
                    out[tag]=out.get(tag,0)+1
    return dict(first=first,log_rows=out)


def visual(mark,origin):
    text=mark.text
    match=re.search(r'perception=(\d+)\s+receive_age ego/path/perception=[^/]+/[^/]+/([\d.-]+)\s+TF offset=([\d.-]+) ms',text)
    if match:
        sample,age,offset=map(float,match.groups())
        snapshot=stamp(mark.header.stamp)-offset-origin
        return dict(seq=int(re.search(r'seq=(\d+)',text)[1]),objects=int(re.search(r'OBJECTS=(\d+)',text)[1]),
                    sample_ms=sample/1e6-origin,snapshot_ms=snapshot,received_ms=snapshot-1000*age)


def check(path):
    run=read_run(path.parent,path.name)
    m=run.manifest
    require(run_config(m)==m['q18'] and run.locked and run.status=='complete','完整锁定首测')
    def load(key):
        return json.loads((path/(key+'.json')).read_bytes())
    params=load('module-readback')
    require(params['token']==run.run_id and not params['differences'],'参数读回')
    for role in ('planning','control'):
        require(all(params['parameters'][k]==v for k,v in m['binding'][role]['values'].items()),role+' 参数')
    road=load('route-map-service')
    topic=load('map-readback')
    require(not road['differences'] and not topic['differences'] and topic['bundle_id']==m['snapshot']['bundle_id']
            and topic['graph']==road['graph'],'规划地图')
    edge,=[e for e in road['graph']['edges'] if e['id']=='static']
    require((edge['width'],edge['left'],edge['right'],edge['speed'],edge['direction'],edge['obstype'])==
            (3,1,0,1.5,108,1),'静态直道')
    rows=Counter()
    stats={key:Counter() for key in ('widths','rules','gp','lp','ld','leases','object_flags')}
    controls={}
    accepted=0
    events={}
    received=[]
    total=0
    published={}
    bridged={k:set() for k in (GRID,OBJECTS)}
    for f in run.frames(only={'motion','control','navigation','observation','world','decision',
                              *('wire:'+t for t in TOPICS)}):
        ms=f['sdk_ms']
        require(ms==total*50 and not f['manual_requests'] and not f['fixed_inputs'],'时钟、干预或固定许可')
        require(len(f.get('wire',{}).get(APPLIED,[]))==1,f'{ms} ms 执行回执不唯一或缺失')
        total+=1
        obs=f['observation']
        published[ms]=(obs['occupied'],[str(i) for i in obs['capture']['ids']])
        control=f['control']
        for k in ('wall_only_expired','confirming_renewal'):
            if control['lease_age'][k]:
                stats['leases'][k]+=1
                events.setdefault(k,ms)
        for seq,k,row in sorted((row['sequence'],k,row) for k,values in f.get('wire',{}).items()
                                for row in values if k in TOPICS):
            rows[k]+=1
            if k==TRAJ:
                continue
            raw=zlib.decompress(base64.b64decode(row['cdr_zlib'],validate=True))
            msg=deserialize_message(raw,message(row['type']))
            if k==WIDTH and msg.road_width_valid:
                stats['widths'][msg.left_available_width,msg.right_available_width,msg.matched_road_width]+=1
            elif k==RULE and msg.map_element_valid:
                for lane in msg.lane_boundaries:
                    stats['rules'][lane.lane_id,lane.lane_width,lane.lane_change_left_allowed,lane.lane_change_right_allowed]+=1
            elif k==GP:
                stats['gp'].update(limit(curve.limit) for curve in msg.curves)
            elif k==LP:
                stats['lp'][limit(msg.nav_limit)]+=1
            elif k in bridged:
                # move_base 原样转发输入头时间。S 旁路观测仅作为已接收的上界。
                at=round(msg.header.timestamp*1000)-row['clock_origin_ms']
                require(at in published and at<=ms,'算法转发的源时刻')
                sample=dict(sample_ms=at,observed_ms=ms,sequence=seq)
                occupied,ids=published[at]
                if k==GRID:
                    name='move_base_occupied'
                    if not msg.obstacle_map_valid:
                        events.setdefault('invalid_grid',dict(sample,reason=msg.failure_reason))
                        continue
                    sample['count']=len(msg.occupied_cells)
                    require(sample['count']==occupied,'P1 占用格数量')
                else:
                    name='move_base_objects'
                    sample.update(count=len(msg.obstacles),ids=[obj.obstacle_id for obj in msg.obstacles])
                    require(sample['ids']==ids,'P1 障碍物身份')
                    for obj in msg.obstacles:
                        sample['prediction']=sum(len(t.points) for t in obj.predicted_trajectories)
                        require(sample['prediction']==101,'P1 预测点数量')
                        stats['object_flags'][obj.is_static,obj.is_dynamic,obj.obstacle_velocity]+=1
                bridged[k].add(at)
                if sample['count']:
                    events.setdefault(name,sample)
                    events[name+'_last']=sample
                elif name in events:
                    events.setdefault(name+'_empty_after',sample)
            elif k==VIS:
                for mark in msg.markers:
                    sample=visual(mark,row['clock_origin_ms'])
                    if sample:
                        received.append(dict(sample,observed_ms=ms,sequence=seq))
            elif k==LD:
                b=msg.behavior_decision
                stats['ld'][b.behavior_type,b.decision_reason]+=1
            elif k==CMD:
                controls[msg.scene_epoch,msg.task_id,msg.sequence]=msg
            elif k==APPLIED:
                require((msg.scene_epoch,msg.task_id,msg.applied_frame)==
                        (f['world']['epoch'],f['outputs']['applied_task'],total)
                        and stamp(msg.header.stamp)==ms+row['clock_origin_ms']
                        and all(getattr(msg,k)==control[k] for k in ('throttle','brake','steer')),
                        f'{ms} ms 执行回执与实际施加量、身份或时刻不符')
                require((msg.applied_frame,msg.source_sequence,msg.accepted,msg.reason)==(
                    control['frame'],control['sequence'],control['accepted'],control['reason']),'门控回执')
                if msg.accepted:
                    request=controls[msg.scene_epoch,msg.task_id,msg.source_sequence]
                    require(all(getattr(request,k)==getattr(msg,k) for k in ('throttle','brake','steer'))
                            and stamp(request.header.stamp)==control['sdk_source_ms']+row['clock_origin_ms'],'控制请求')
                    accepted+=1
                    events.setdefault('first_control',dict(ms=ms,frame=msg.applied_frame,
                                      sequence=msg.source_sequence,requested_ms=control['sdk_source_ms']))
    require(rows[APPLIED]==total==m['frame_count'],'控制回执数量')
    active=[s for s in received if s['objects']]
    if received:
        events['first_ld_snapshot']=received[0]
    if active:
        events['first_ld_object']=min(active,key=lambda s:s['received_ms'])
        events['last_ld_object']=active[-1]
        empty=[s for s in received if not s['objects'] and s['sample_ms']>active[-1]['sample_ms']]
        if empty:
            events['first_ld_empty_after']=empty[0]
    return dict(run_id=run.run_id,case=m['q18']['case'],status=run.status,frames=total,
                module_readback_ms=params['sdk_ms'],parameters=len(params['parameters']),qos=len(params['qos']),
                map_service_matches_topic=edge,hashes={p.name:digest_file(p) for p in path.glob('*.json')},
                members=load('sdk-members'),messages=rows,accepted=accepted,events=events,
                unique_applied_frames=total,
                logs=read_logs(path),independent_authorization='未通过',
                bridge_missing_ms={k:sorted(published.keys()-seen) for k,seen in bridged.items()},
                ld_snapshot_count=len(received),ld_object_snapshots=len(active),
                notes='LD 接收仿真毫秒由 P1 调试标记的时间戳减 TF 偏移、时钟原点和接收年龄复算，仅代表保留下来的快照。LP 低频日志是回调证据，无法证明每帧收取。控制回执按场景、任务、序号、源时戳及执行量核对。',
                statistics={k:[dict(value=v,count=n) for v,n in c.most_common()] for k,c in stats.items()})


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1])),ensure_ascii=False,indent=2,allow_nan=False))
