"""在同一条原生轨迹上区分生成时刻和控制器使用的里程计时刻。"""
import struct

from adapter.tracker_core import Point,projection
from formal import require
from probes.formal_follow_speed_check import project


def stamp(value,origin):
    ms = value*1000-origin
    require(abs(ms-round(ms))<1e-6 and round(ms)%50==0,'非录制时刻')
    return round(ms)


def measure(frame,states,paths,token):
    ctl = frame['control']
    output = frame['outputs']
    now = frame['sim_ms']
    tr = output['tracker']
    origin = output['clock_origin_ms']
    require(frame['world']['token']==token and tr and tr['scene_epoch']==frame['world']['epoch']
            and tr['task_id']==output['applied_task']==token+'/1'
            and tr['sequence']==ctl['sequence'] and tr['reason']=='tracking' and not tr['fault']
            and ctl['accepted'] and frame['plan_valid'],'场次、任务、指令或轨迹未对应')
    cmd = stamp(tr['sim_time'],origin)
    at = stamp(tr['trajectory_stamp'],origin)
    odom = stamp(tr['odom_stamp'],origin)
    plan = frame['plan_ms']
    require(0<=at<=cmd==ctl['source_ms']<=now and 0<=odom<=cmd and 0<=plan<=now
            and at in paths and plan in paths and odom in states and plan in states and at in states,
            '控制或轨迹来源缺失')
    base = project(paths[plan],states[plan])
    control = project(paths[at],states[odom])
    initial = project(paths[at],states[at])
    require(abs(base-frame['target_speed'])<1e-8 and abs(control-tr['target_speed'])<1e-8,
            '轨迹投影与实际目标不一致')
    return dict(ms=now,command_ms=cmd,plan_ms=plan,trajectory_ms=at,odom_ms=odom,sequence=ctl['sequence'],
                planner=base,initial=initial,tracker=control,odom=states[odom].speed,speed=frame['speed'],
                throttle=ctl['throttle'],brake=ctl['brake'],same_path=at==plan,
                odom_displacement_m=states[odom].x-states[at].x)

def precision(msg,state,limit):
    """区分由两个门限点插值、端点本身超出及其他情况，不改变原始判定。"""
    points = [Point(p.pose.position.x,p.pose.position.y,p.longitudinal_velocity_mps)
              for p in msg.trajectory.points]
    i,t,*_ = projection(points,state.x,state.y)
    left,right = points[i].speed,points[i+1].speed
    quantized, = struct.unpack('!f',struct.pack('!f',limit))
    value = left*(1-t)+right*t
    if value<=limit:
        return '未超原值'
    if (t==1 or left==quantized) and (t==0 or right==quantized):
        return '仅门限编码值参与插值'
    if value>quantized and max(left,right)>quantized:
        return '高于编码门限且有更高端点'
    return '其他插值'
