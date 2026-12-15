"""MB Action 回放。目标、控制返回、地图与仿真时间由试验端驱动。"""
import json
import math
import os
from pathlib import Path
import signal
import sys
import time
from geometry_msgs.msg import PoseStamped
from std_msgs.msg import UInt32
from ld_local_decision_output_msgs.msg import GlobalPathMsg
from perception_fuse_msgs.msg import DetectedObjectArray
import probe as p

inputs = '/local_planner/planning_input'
outputs = '/local_planner/decider_output'
nav = '/nav_error_code'
statuses = '/planning/local_planner_status'
scenes = '/local_decision/local_scene_status'
widths = '/map/road_width_context'
elements = '/map/map_element_context'
cells = '/perception/obstacle_map'
inbox = p.received
feedback = []
seq = 0
cursor = 0
offset = False


def start(data, **options):
    global result, action, grid, stale, path, objects
    p.boot(data, **options)
    p.set_tf()
    for topic, msg in [(inputs,p.PlanningInput), (outputs,p.DeciderOutput), (nav,p.Int16),
                       (statuses,p.LocalPlannerStatusMsg), (scenes,p.LocalSceneStatusMsg),
                       (widths,p.RoadWidthContextMsg), (elements,p.MapElementContextMsg),
                       (cells,p.ObstacleMapContextMsg)]:
        p.listen(topic, msg)
    result = p.n.create_publisher(p.PlanningResult, '/local_planner/planning_result', 10)
    action = p.ActionClient(p.n, p.MoveBase, '/move_base_action')
    grid = p.n.create_publisher(p.OccupancyGrid, '/occupancy_grid', 2)
    stale = p.n.create_publisher(p.LocalDecisionFrameMsg, '/local_decision/local_decision_frame', 10)
    objects = p.n.create_publisher(DetectedObjectArray, '/perception/prediction/objects', 5)
    path = p.n.create_publisher(GlobalPathMsg, '/probe/path', 2)

    def relay(msg):
        if offset == 'empty':
            msg.global_path_points=[]
        elif offset:
            for pt in msg.global_path_points:
                pt.y += 1000.
        path.publish(msg)

    p.n.create_subscription(GlobalPathMsg, '/planning/global_path', relay, 5)
    assert p.spin(4,lambda: action.server_is_ready() and result.get_subscription_count())
    p.spin(.25)


def mission(x=20., y=0.):
    global handle, done, cursor
    p.spin(.1)
    cursor = len(inbox[inputs])
    feedback.clear()
    goal = p.MoveBase.Goal(actiontype=10, start=p.pose(0), goal=p.pose(x,y))
    handle = p.wait(action.send_goal_async(goal, feedback_callback=lambda msg: feedback.append(msg.feedback.statecode)))
    assert handle.accepted
    done = handle.get_result_async()


def end(case, cancel=False):
    if cancel:
        p.wait(handle.cancel_goal_async())
    response = p.wait(done)
    p.spin(.12)
    p.record(case, status=response.status, finsh=response.result.finsh, feedback=feedback.copy())


def next_input(wait=4):
    global cursor
    assert p.spin(wait,lambda: len(inbox[inputs])>cursor or done.done()), (p.log,feedback)
    assert not done.done(), (done.result(),feedback)
    msg = inbox[inputs][cursor]
    cursor += 1
    return msg


def send(msg, code=0, status=1, reach=False, stage=0, number=None, length=8, old=False):
    global seq
    seq += 1
    response = p.PlanningResult(goal_reached=reach, result_stage=stage, error_code=code,
        compute_result_valid=True,compute_success=code == 0, compute_sequence=number or seq,
        plan_speed=.7, plan_status=status, obstacle_distance=-1.)
    response.header.frame_id='map'
    response.header.stamp.sec=msg.header.stamp.sec-int(old)
    response.header.stamp.nanosec=msg.header.stamp.nanosec
    response.compute_stamp=response.header.stamp
    response.local_path.header=response.header
    response.local_path.poses=[PoseStamped(pose=p.pose(i*.1)) for i in range(length)]
    result.publish(response)


def cycle(case, code=0, status=1, order='', wait=4):
    msg = next_input(wait)
    before, previous = len(inbox[nav]), len(inbox[outputs])
    start = time.monotonic()
    if order == 'late':
        p.spin(.28)
    if order == 'plan-first':
        send(msg, number=1001)
        p.spin(.012)
        send(msg, stage=1, number=1000, length=0, old=True, reach=True)
    elif order == 'control-first':
        send(msg, stage=1, number=1003, length=0, old=True)
        p.spin(.012)
        send(msg, number=1004)
    elif order != 'missing':
        send(msg, code, status)
    assert p.spin(2,lambda:len(inbox[nav])>before)
    p.spin(.01)
    obs = dict(error=code,status=status,nav=inbox[nav][-1].data,has_curve=msg.has_curve,
               narrow=msg.is_narrow_channel,latency_ms=round((time.monotonic()-start)*1000,1),
               decider=len(inbox[outputs])-previous)
    if obs['decider']:
        w, e, st, d = (inbox[key][-1] for key in (widths,elements,statuses,outputs))
        obs.update(bridge=[st.planner_status,st.failure_code,st.trajectory_safe],
                   width=[w.road_width_valid,w.matched_road_width,w.failure_reason],
                   elements=[e.map_element_valid,e.map_element_failure_reason],
                   speed=d.target_speed,stop=d.is_stop)
    if inbox[scenes]:
        s = inbox[scenes][-1]
        obs.update(ld=[s.path_match_valid,s.failure_count,s.recovery_required,s.failure_code])
    p.record(case, **obs)


def grid_case():
    p.run('local_path_planner','local_path_planner','vehicle',
          [('/local_planner/planning_input','/probe/unused_input'),
           ('/local_planner/decider_output','/probe/unused_decider'),
           ('/local_planner/planning_result','/probe/unused_result')])
    assert p.spin(6, lambda:grid.get_subscription_count() >= 2)
    p.spin(.3)
    for frame in ('base_link','missing'):
        g = p.OccupancyGrid()
        g.header.frame_id = frame
        g.header.stamp = p.stamp
        g.info.origin=p.pose(0,0,math.pi/2)
        g.info.width,g.info.height,g.info.resolution=5,1,1.
        g.data=[-1,64,65,99,100]
        count = len(inbox[cells])
        grid.publish(g)
        assert p.spin(2,lambda:len(inbox[cells])>count)
        p.spin(.15)
        m=inbox[cells][-1]
        lp=(p.log/'grid').read_text().splitlines()[-1]
        assert lp.startswith(frame)
        p.record('grid_'+frame, lp=lp, valid=m.obstacle_map_valid, reason=m.failure_reason,
                 ld_input=[[round(c.x,2),round(c.y,2)] for c in m.occupied_cells])
    lp_proc = p.procs.pop()
    lp_proc.send_signal(signal.SIGINT)
    lp_proc.wait(5)


def refresh():
    g = p.OccupancyGrid()
    g.header.frame_id='base_link'
    g.header.stamp=p.stamp
    g.info.origin=p.pose(-1,-1)
    g.info.width,g.info.height,g.info.resolution=25,3,1.
    g.data=[0]*75
    grid.publish(g)
    obj=DetectedObjectArray()
    obj.header=g.header
    obj.header.frame_id='map'
    objects.publish(obj)


def bridge():
    global offset
    start(p.fixture())
    grid_case()
    mission(22.)
    end('unreachable')
    mission(.05)
    end('near_goal')
    mission(.1)
    end('same_mode')
    mission()
    for order in ('plan-first','control-first','missing','late'):
        cycle(order,order=order)
    cycle('before_cancel')
    end('cancel',True)
    mission()
    cycle('after_cancel')
    send(next_input(),reach=True)
    end('success_after_cancel')
    p.swap('positive_lanes',p.fixture(lanes=1))
    p.run('local_decision','local_decision_node','local_decision',
          [('/local_decision/local_decision_frame','/probe/decision'),('/planning/global_path','/probe/path')])
    p.n.create_timer(.08,refresh)
    p.spin(1.5)
    mission()
    for status in (-1,0,1,2,3):
        for i in range(2):
            cycle('status',status=status)
    for code in (3,4,18):
        for i in range(2):
            cycle('failure',code)
    offset = True
    for i in range(5):
        cycle('mismatch')
    offset = 'empty'
    for i in range(4):
        cycle('empty_route')
    offset = False
    for i in range(3):
        cycle('recovered')
    timer = p.n.create_publisher(UInt32,'/set_replan_time',1)
    assert p.spin(.35,lambda:timer.get_subscription_count())
    timer.publish(UInt32(data=1))
    p.spin(.06)
    for i in range(11):
        cycle('one_second_obstacle',4)
    cycle('obstacle_replan')
    f=p.LocalDecisionFrameMsg()
    f.header.timestamp=1.
    f.global_path_summary.global_path_id='old'
    f.scene_recognition.primary_scene=2
    f.behavior_decision.target_speed=.125
    f.behavior_decision.need_stop=True
    stale.publish(f)
    cycle('stale_narrow')
    cycle('stale_narrow')
    p.cloud(5,0)
    cycle('trigger_failed_replan',14)
    cycle('failed_replan_next')
    p.cloud(500,0)
    cycle('trigger_success_replan',14)
    cycle('success_replan_next')
    cycle('normal_replacement')
    end('cancel_after_replan',True)
    mission(10)
    cycle('new_path_stale')
    send(next_input(),reach=True)
    end('new_path')
    mission()
    for i in range(4):
        cycle('error3_reset',3)
    end('error3_terminal')
    mission()
    cycle('before_timeout')
    gp_process = p.procs[1]
    gp_process.send_signal(signal.SIGSTOP)
    try:
        cycle('force_timeout',14)
        p.spin(10.8)
    finally:
        gp_process.send_signal(signal.SIGCONT)
    cycle('after_timeout',wait=6)
    send(next_input(),reach=True)
    end('timeout_retry')


if __name__ == '__main__':
    assert 'OBS_BIN' in os.environ
    try:
        bridge()
    finally:
        p.finish()
    keys = ('new_goal.actiontype:', 'request route path', 'goal is close', 'same_mode,',
            'replan failed', 'error 3 wait','control is wrong', 'obs wait over', 'obs time set',
            'gridmap timeout', 'PlanningResult timeout', 'canceling')
    markers = [line for line in (p.log/'move_base.log').read_text(errors='replace').splitlines()
               if '[move_base]:' in line and any(k in line for k in keys)]
    (Path(__file__).parent/'events.log.txt').write_text('\n'.join(markers)+'\n')
    (Path(__file__).parent/'bridge.json').write_text(json.dumps(p.rows,indent=2,ensure_ascii=False)+'\n')
    (Path(__file__).parent/'bridge.trace').write_bytes((p.log/'trace').read_bytes())
