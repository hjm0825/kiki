"""Q27.5 隔离调用已安装 C1 tick。接收端是列表，无节点、无发布，不模拟整车闭环。"""
from collections import Counter
from contextlib import contextmanager
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace as NS

from formal import PLAN,approved,digest,require
from formal_native_inputs import frozen_car
from formal_scene import VALUES
from probes.isolated import ROOT
from release_store import digest_file


def stamp(ms):
    from builtin_interfaces.msg import Time
    return Time(sec=ms//1000,nanosec=ms%1000*1000000)


def sink():
    items = []
    return NS(publish=items.append,items=items)


@contextmanager
def clock(module):
    original = module.time
    time = NS(ms=0)
    time.monotonic = lambda:time.ms/1000
    require(not module.rclpy.ok(),'不得调用活动 ROS 上下文')
    try:
        module.time = time
        yield time
    finally:
        module.time = original
        require(not module.rclpy.ok(),'出现 ROS 上下文')


def fixture_node(values,arrival=False):
    from c1_control import tracker_node as n
    from ld_planning_msgs.msg import TrajectoryPoint
    car = frozen_car()
    cfg = n.TrackerConfig(**{k:values['c1_control/'+k] for k in vars(n.TrackerConfig())})
    geometry = n.VehicleGeometry(wheelbase_m=car['dimensions']['wheelbase_m'],
                                max_steer_rad=math.radians(car['equivalent_front_steer_limit_deg']),
                                speed_kmh=[0.],steer_fraction=[1.])
    node = NS(epoch=1,task='offline/1',lease=n.LeaseGate(1,'offline/1'),sequence=0,
              fault='',geometry=geometry,command_pub=sink(),status_pub=sink(),feedback_pub=sink(),
              last_wall=-.05,core=n.Tracker(cfg),stage=object(),stage_stamp=1.,cancel=False,
              sent=False,cancel_sent=False,stopped_since=None)
    node.feedback = lambda code:n.TrackerNode.feedback(node,code)
    node.steering_limit = lambda v:n.TrackerNode.steering_limit(node,v)
    node.odom = n.Odometry()
    node.odom.header.frame_id = 'odom'
    node.odom.child_frame_id = 'base_link'
    node.odom.pose.pose.orientation.w = 1.
    node.traj = n.TrajectoryInfos()
    node.traj.header.frame_id = 'map'
    node.traj.destination_info.command = 1
    node.traj.destination_info.position.orientation.w = 1.
    node.traj.destination_info.position.position.x = 0. if arrival else 8.
    for x in (0.,1.,8.):
        pt = TrajectoryPoint()
        pt.pose.position.x = x
        pt.longitudinal_velocity_mps = 0. if arrival else 1.
        node.traj.trajectory.points.append(pt)
    return node


def exercise(values,channel,duration,*,arrival=False,cancel=False):
    from c1_control import tracker_node as n
    require(channel in ('odom','trajectory','feedback','normal') and duration in (5000,None),
            '输入对照范围')
    node = fixture_node(values,arrival)
    first = 500
    end = first+duration if duration is not None else None
    statuses = Counter()
    changes,events,series = [],[],[]
    with clock(n) as timer:
        node.now = lambda:(1000+timer.ms)/1000
        node.get_clock = lambda:NS(now=lambda:NS(to_msg=lambda:stamp(1000+timer.ms)))
        for t in range(0,6550,50):
            timer.ms = t
            missing = first<=t and (end is None or t<end)
            sim,wall = node.now(),timer.monotonic()
            node.cancel = cancel and t>=first
            require(node.lease.receive(1,node.task,t//50+1,True,sim,sim,wall),'测试租约异常')
            if channel!='odom' or not missing:
                node.odom.header.stamp = stamp(t+1000)
                node.odom_wall = wall
            if channel!='trajectory' or not missing:
                node.traj.header.stamp = stamp(t+1000)
                node.traj_wall = wall
            before = len(node.feedback_pub.items)
            n.TrackerNode.tick(node)
            status = json.loads(node.status_pub.items[-1].data)
            cmd = node.command_pub.items[-1]
            why = status['reason']
            require(not status['fault'] and status['sequence']==cmd.sequence==t//50+1,'跟踪异常或命令序号')
            if why in ('stale_state','stale_trajectory'):
                require(cmd.throttle==0 and cmd.brake==1,'过期输入未输出全制动请求')
            if not changes or why!=changes[-1]['reason']:
                changes.append(dict(ms=t,reason=why,brake=cmd.brake,throttle=cmd.throttle))
            statuses[why] += 1
            for event in node.feedback_pub.items[before:]:
                events.append(dict(ms=t,code=event.feedback,withheld=channel=='feedback' and missing))
            series.append((t,why,cmd.sequence,cmd.throttle,cmd.brake,status['stage_arrived'],status['cancel_feedback']))
    result = dict(channel=channel,first_ms=first,end_ms=end,observed_until_ms=t,frames=len(series),
                changes=changes,counts=statuses,events=events,series_digest=digest(series))


    verify(result,arrival,cancel)
    return result


def verify(result,arrival=False,cancel=False):
    ch,end = result['channel'],result['end_ms']
    require(result['frames']==131 and result['first_ms']==500 and end in (5500,None)
            and result['observed_until_ms']==6500,'观察窗口')
    expected = [(0,'tracking')]
    events = []
    if ch in ('trajectory','odom'):
        expected.append((1000,'stale_state' if ch=='odom' else 'stale_trajectory'))
        if end is not None:
            expected.append((end,'tracking'))
    elif arrival or cancel:
        expected = [(0,'tracking'),(500,'canceled')] if cancel else [
            (0,'trajectory_stop'),(1000,'stage_arrived')]
        events = [dict(ms=1000,code=9 if cancel else 2,withheld=ch=='feedback')]
    require([(r['ms'],r['reason']) for r in result['changes']]==expected,'状态转换时刻')
    require(result['events']==events,'回执漏发、重复或未落入目标窗口')
    for row in result['changes']:
        if row['reason']!='tracking':
            require(row['brake']==1 and row['throttle']==0,'制动输出')


def check(closed):
    from c1_control import tracker_node as n,tracker_core
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,_,config,_ = approved(closed/'S/runs/tad-sim')
    values = config['modules']['control']['values']
    require(digest(values)==VALUES['control'],'C1 参数')
    bundle = ROOT/'runs/tad-sim/modules/C1_Control'
    files = {}
    for mod in (n,tracker_core):
        path = Path(mod.__file__)
        require(path.is_relative_to(bundle/'install') and
                path.read_bytes()==(bundle/'source/src/c1_control/c1_control'/path.name).read_bytes(),
                '已安装 C1 与随包源码不符')
        files[path.name] = digest_file(path)
    records = []
    for i,row in enumerate(rows):
        p = row['params']
        if row['clause']!='Q27.5' or p['stream']=='感知':
            continue
        duration = None if p['until_manual'] else p['duration_s']*1000
        feedback = p['stream']=='控制反馈'
        result = exercise(values,'feedback' if feedback else 'odom',duration,arrival=feedback)
        records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],stream=p['stream'],**result))
    require(len(records)==4,'定位及反馈断流覆盖')
    return dict(plan=PLAN,source=closed.name,files=files,params=values,records=records,formal_executed=0,
                arrival=exercise(values,'normal',5000,arrival=True),
                cancel=exercise(values,'feedback',5000,cancel=True),
                moving_target=exercise(values,'feedback',5000),
                trajectory=exercise(values,'trajectory',5000),
                scope='静止里程计、独立鲜活租约和可控时钟。仅测 C1 部件输入和回执列表，不接入 LP 或车辆。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
