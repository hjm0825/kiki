"""S 活动目标下的任务上下文与 C1 恢复门控。隔离执行，不创建节点。"""
import ast
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace as NS

from formal import PLAN,approved,digest,require
from formal_scene import VALUES
from probes.formal_c1_stream_check import clock,fixture_node,stamp
from probes.formal_nav_pause_check import ADAPTER,method
from release_store import digest_file


def functions(timer):
    from carla_sim_msgs.msg import TaskContext,ControlLease
    from std_msgs.msg import Header
    from geometry_msgs.msg import Pose
    env = dict(TaskContext=TaskContext,ControlLease=ControlLease,Header=Header,Pose=Pose,math=math,time=timer)
    tree = ast.parse(ADAPTER.read_bytes())
    cls, = [x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='TadRosRuntime']
    nodes = [x for x in tree.body+cls.body if isinstance(x,ast.FunctionDef) and
             x.name in ('_ms','_pose','_check_stage','_task_tick')]
    require(len(nodes)==4,'任务分支变化')
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(ADAPTER),'exec'),env)
    return env


def exercise(values,mode):
    from c1_control import tracker_node as n
    from carla_sim_msgs.msg import TaskContext as C
    node = fixture_node(values)
    node.context_seen = False
    node.traj_wall = -math.inf
    motions = deepcopy(node.traj)
    sent,signals,frames = [],[],[]
    runtime = NS(epoch=node.epoch,task=node.task,goal=(8.,0.,0.),goal_handle=NS(accepted=True),
        goal_future=NS(done=lambda:True),result_future=NS(done=lambda:False),cancel_future=None,
        failed='',arrived=False,stage_received=True,ready_deadline_ms=45000,last_lease_ms=-100,
        lease_seq=0,lease=n.LeaseGate(node.epoch,node.task),legacy=False,nav_request=None,
        _send=lambda topic,msg:sent.append((topic,msg)),_signal=lambda raw,topic:signals.append(topic))
    nav = method()
    with clock(n) as timer:
        env = functions(timer)
        runtime._check_stage = lambda:env['_check_stage'](runtime)
        node.now = lambda:(1000+timer.ms)/1000
        node.get_clock = lambda:NS(now=lambda:NS(to_msg=lambda:stamp(1000+timer.ms)))
        for t in range(0,601,50):
            timer.ms = runtime.sim_ms = t
            if t in (200,400):
                req = dict(navigation='pause' if t==200 else 'continue',scene_epoch=1,task=node.task)
                require(nav(runtime,[req],True)[0]['sent_ms']==t,'未下发导航请求')
            now = stamp(1000+t)
            sent.clear()
            env['_task_tick'](runtime,now)
            held = 200<=t<400
            record = dict(ms=t)
            if t%100==0:
                require([x[0] for x in sent]==['/sim/task_context','/sim/control_lease'],'消息顺序')
                ctx,grant = (x[1] for x in sent)
                require(ctx.phase_code==C.CONTROLLER_ACTIVE and ctx.control_allowed and grant.enabled
                        and not grant.suspended and grant.sequence==1+t//100,'目标活动期间发送值变化')
                record['source'] = dict(phase=ctx.phase_code,allowed=ctx.control_allowed,enabled=grant.enabled,
                                        suspended=grant.suspended,sequence=grant.sequence)
                if mode!='navigation' and held:
                    ctx,grant = deepcopy(ctx),deepcopy(grant)
                    ctx.phase_code = C.PAUSED
                    ctx.control_allowed = grant.enabled = False
                    grant.suspended = mode=='suspended'
                n.TrackerNode.on_task_context(node,ctx)
                n.TrackerNode.on_lease(node,grant)
                record['input'] = dict(phase=ctx.phase_code,allowed=ctx.control_allowed,enabled=grant.enabled,
                                       suspended=grant.suspended)
            else:
                require(not sent,'非周期发布')
            node.odom.header.stamp = now
            node.odom_wall = timer.monotonic()
            # 150 ms 最后一条运动轨迹在继续时仍新鲜。500 ms 才再送一条。
            if t<200 or t>=500:
                traj = deepcopy(motions)
                traj.header.stamp = now
                n.TrackerNode.on_traj(node,traj)
            n.TrackerNode.tick(node)
            status = json.loads(node.status_pub.items[-1].data)
            cmd = node.command_pub.items[-1]
            require(not status['fault'] and status['sequence']==cmd.sequence==t//50+1,'控制异常')
            record.update(reason=status['reason'],brake=cmd.brake,throttle=cmd.throttle,closed=node.lease.closed,
                          cleared=node.traj is None)
            frames.append(record)
    require(signals==['/ui/pause','/ui/continue'],'导航请求不完整')
    verify(mode,frames)
    return dict(mode=mode,signals=signals,frames=frames)


def verify(mode,frames):
    require(mode in ('navigation','suspended','disabled') and [r['ms'] for r in frames]==list(range(0,601,50)),
            '模式或步长')
    for r in frames:
        t = r['ms']
        blocked = mode=='disabled' and t>=200
        gap = mode!='navigation' and 400<=t<500
        why = ('no_task_lease' if blocked or (mode=='suspended' and 200<=t<400)
               else 'stale_trajectory' if gap else 'tracking')
        require(r['reason']==why and r['cleared']==gap and r['closed']==blocked,'任务恢复状态 '+str(r))
        require((r['throttle']>0 and r['brake']==0) if why=='tracking' else
                (r['throttle']==0 and r['brake']==1),'驱动请求与门控不符')


def order(values,when):
    from c1_control import tracker_node as n
    from carla_sim_msgs.msg import TaskContext as C
    node = fixture_node(values)
    node.context_seen = False
    node.traj_wall = -math.inf
    target = deepcopy(node.traj)
    rows = []
    with clock(n) as timer:
        node.now = lambda:(1000+timer.ms)/1000
        node.get_clock = lambda:NS(now=lambda:NS(to_msg=lambda:stamp(1000+timer.ms)))
        for t in (0,50,100,150):
            timer.ms = t
            msg = C(scene_epoch=node.epoch,task_id=node.task,control_allowed=True,phase_code=C.CONTROLLER_ACTIVE)
            if when=='before' and t==0 or t==100:
                n.TrackerNode.on_task_context(node,msg)
            node.odom.header.stamp = stamp(1000+t)
            node.odom_wall = timer.monotonic()
            sim = node.now()
            require(node.lease.receive(node.epoch,node.task,t//50+1,True,sim,sim,timer.monotonic()),'新租约')
            tr = deepcopy(target)
            tr.header.stamp = stamp(1000+t)
            tr.task_type.command = 9 if t==0 else 0
            n.TrackerNode.on_traj(node,tr)
            cancel_after_input = node.cancel
            if when=='between' and t==0:
                n.TrackerNode.on_task_context(node,msg)
            n.TrackerNode.tick(node)
            status = json.loads(node.status_pub.items[-1].data)
            cmd = node.command_pub.items[-1]
            rows.append(dict(ms=t,context_seen=node.context_seen,cancel_after_input=cancel_after_input,
                             cancel=node.cancel,reason=status['reason'],brake=cmd.brake,throttle=cmd.throttle))
    expected = ['canceled']*2 if when=='later' else ['planner_stop','tracking']
    require([r['reason'] for r in rows]==expected+['tracking']*2 and
            rows[0]['cancel_after_input']==(when!='before') and
            all((r['brake']==0 and r['throttle']>0) if r['reason']=='tracking' else
                (r['brake']==1 and r['throttle']==0) for r in rows),'任务命令 9 回调顺序')
    return dict(context=when,frames=rows)


def check(closed):
    require((closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),'关闭来源')
    rows,_,cfg,_ = approved(closed/'S/runs/tad-sim')
    values = cfg['modules']['control']['values']
    require(digest(values)==VALUES['control'],'参数')
    samples = [exercise(values,k) for k in ('navigation','suspended','disabled')]
    records = []
    for i,row in enumerate(rows):
        p = row['params']
        if row['clause']=='Q27.9' and p['invalid'] in ('旧轨迹','旧执行权限'):
            records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],invalid=p['invalid']))
    require(len(records)==2,'目标条件')
    return dict(plan=PLAN,source=closed.name,records=records,formal_executed=0,samples=samples,
        adapter=digest_file(ADAPTER),control=VALUES['control'],
        task9=[order(values,k) for k in ('before','between','later')],
        scope='已接受且持续活动目标。仅 navigation 使用 S 原始上下文和租约，未接 P1、未实车运行。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2,allow_nan=False))
