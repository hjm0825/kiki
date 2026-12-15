"""P1+C1 与 S 的固定步长压力夹具。每类场景独立起停真实节点。"""
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import uuid
import sys
from adapter.tracker_core import State
from std_msgs.msg import UInt8MultiArray

import yaml
from adapter.process_evidence import processes
from adapter.tad_ros_runtime import TadRosRuntime, _pose, MoveBase

root = Path.cwd()
here = Path(__file__).resolve().parent
vehicle = yaml.safe_load((root/'vehicle/t100.yaml').read_text())
planner = Path(os.environ['P1_DIR'])
cases = ['long', 'slow', 'replace', 'cancel', 'failure', 'takeover', 'overshoot', 'pause']


def road():
    segment = dict(id='AB', name='AB', startid='A', endid='B', direct=108, chassistype=20,
                   linetype='normal', maxspeed=1.5, minspeed=0, maxtheta=1, mintheta=-1,
                   selftheta=.5, slowdis=2, followdis=.4, obsvalue=200, obstype=0, plantype=0,
                   controltype=0, leftlanenum=0, rightlanenum=0, runtype=0, xytolerance=.2,
                   thtolerance=.2, lanewidth=3.2, roadwidth=3.2)

    def feature(typ, xy, metadata):
        return dict(type='Feature', geometry=dict(type=typ,coordinates=xy), properties=metadata)

    data = [feature('Point', [x,0], dict(id=k,name=k,yaw=0)) for k,x in [('A',0),('B',800)]]
    data.append(feature('LineString', [[0,0],[800,0]], segment))
    path = root/'straight.json'
    path.write_text(json.dumps(dict(type='FeatureCollection',features=data)))
    return path


def exercise(name):
    token = uuid.uuid4().hex
    directory = root/'timing'/name/token
    directory.mkdir(parents=True)
    observer = subprocess.Popen(['/usr/bin/python3', str(here/'observe.py'), str(directory), name])
    tracker = runtime = stopped = None
    stream = (directory/'events.jsonl').open('w', buffering=1)
    def emit(kind, *data):
        record = [time.monotonic_ns(), runtime.sim_ms, kind, *data]
        stream.write(json.dumps(record,ensure_ascii=False)+'\n')
        if kind != 'step':
            print(name,record)
    try:
        target = {'long':650., 'overshoot':4.}.get(name,55.)
        runtime = TadRosRuntime(root, road(), directory, (0.,0.,0.), (target,0.,0.),
                                vehicle,time.time_ns()//1000,directory)
        tracker = subprocess.Popen(['bash','-ec','''
            unset AMENT_PREFIX_PATH COLCON_PREFIX_PATH CMAKE_PREFIX_PATH LD_LIBRARY_PATH PYTHONPATH
            source /opt/ros/humble/setup.bash
            COLCON_CURRENT_PREFIX="$C1_DIR" source "$C1_DIR/local_setup.bash"
            exec ros2 launch c1_control control.launch.py "$@"
            ''','tracker', 'task_id:='+token, 'scene_epoch:='+str(runtime.epoch)],
            start_new_session=True,stdout=(directory/'tracker.log').open('wb'),stderr=subprocess.STDOUT)
        (directory/'control-registration.json').write_text(json.dumps(dict(registration='C1_Control')))
        changed = []
        trigger = None
        reacted = False
        first_action = None
        last_feedback = None
        released = False
        for t in range(0, 32000, 50):
            if name=='overshoot' and trigger is not None and runtime.state.x < target+.2:
                # 注入前冲，越过终点 20 cm 后恢复 S 原运动学。
                runtime.state = State(runtime.state.x,0.,0.,.85)
            frame = runtime.step(t,[])
            if name in ['overshoot','takeover','failure','pause'] and trigger is None and frame['speed']>.5:
                trigger = t
                emit('injection',name,frame['speed'],frame['x'])
                if name=='failure':
                    runtime.state = State(frame['x'],3.,0.,frame['speed'])
                if name=='takeover':
                    runtime.pub['/chassis/state'].publish(UInt8MultiArray(data=[0]))
                if name=='pause':
                    time.sleep(2.5)
                    emit('resume')
            emit('step',frame['speed'],frame['control']['accepted'],frame['control']['reason'],
                 frame['tracker_reason'], frame['x'], frame['plan_status'])
            if runtime.navigation_feedback != last_feedback:
                last_feedback = runtime.navigation_feedback
                emit('feedback', last_feedback)
            if name=='slow' and not released:
                if stopped is None and runtime.links_since is not None:
                    expected = str(planner/'lib/route_map_server/route_map_server')
                    pid, = [pid for pid, _, exe, _ in processes(runtime.children[0].pid)
                            if exe == expected]
                    stopped = os.pidfd_open(pid)
                    signal.pidfd_send_signal(stopped,signal.SIGSTOP)
                    emit('map_pause',pid)
                if stopped is not None and runtime.task_start_ms is not None and t-runtime.task_start_ms>=5700:
                    signal.pidfd_send_signal(stopped,signal.SIGCONT)
                    os.close(stopped)
                    stopped = None
                    released = True
                    emit('map_resume')
            if runtime.goal_handle is not None and first_action is None:
                first_action = t
                emit('accepted',runtime.goal_handle.accepted,runtime.goal)
            if runtime.result_future and runtime.result_future.done() and not reacted:
                result = runtime.result_future.result()
                emit('action_end',result.status,result.result.finsh,runtime.failed)
                reacted = True
            if name=='slow' and released and reacted and runtime.failed:
                # 重试由测试夹具发起，单独保留首个失败的状态。
                runtime.segment_number += 1
                runtime.failed = ''
                runtime._new_attempt()
                emit('retry')
                reacted = False
                first_action = None
            if name=='replace' and first_action and len(changed)<2 and t-first_action>=(len(changed)+1)*100:
                x = 35. if not changed else 45.
                request = MoveBase.Goal(actiontype=10,start=_pose(0.,0.,0.),goal=_pose(x,0.,0.))
                emit('request', x)
                future = runtime.action.send_goal_async(request)
                changed.append(future)
                def accepted(f, x=x):
                    goal = f.result()
                    emit('replacement_accepted', x, goal.accepted)
                    if goal.accepted:
                        goal.get_result_async().add_done_callback(
                            lambda r: emit('replacement_result', x, r.result().status))
                future.add_done_callback(accepted)
            if name=='cancel' and trigger is None and frame['speed'] > .7:
                trigger = t
                emit('cancel',frame['speed'])
                runtime.goal_handle.cancel_goal_async().add_done_callback(
                    lambda f: emit('cancel_ack',len(f.result().goals_canceling)))
            if name=='cancel' and trigger is not None and t-trigger>=4200:
                break
            if name in ['failure','takeover','overshoot','pause']:
                if trigger is not None and t-trigger>=10500:
                    break
            elif name!='cancel' and first_action and t-first_action >= 8500:
                break
        emit('end',frame['speed'],runtime.failed)
    finally:
        if stopped is not None:
            signal.pidfd_send_signal(stopped,signal.SIGCONT)
            os.close(stopped)
        (directory/'observer.stop').touch()
        if tracker and tracker.poll() is None:
            os.killpg(tracker.pid,signal.SIGINT)
        if runtime:
            runtime.close()
        if tracker:
            tracker.wait(timeout=12)
        stream.close()
        if observer.wait(timeout=10):
            raise RuntimeError('观测失败')


def main():
    for case in sys.argv[1:] or cases:
        assert case in cases
        exercise(case)


if __name__ == "__main__":
    main()
