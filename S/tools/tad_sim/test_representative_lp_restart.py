"""不操作已运行进程。用确定性替身和原始登记结构检验隔离、代次和恢复证据。"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from formal import digest
import representative_lp_restart as restart
import representative_lp_receipt as receipt


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value))


def endpoints(generation):
    return {name:[('%032x'%(generation*10+i))] for i,name in enumerate(
            (restart.INPUT,*restart.OUTPUT))}


@pytest.fixture
def info(tmp_path):
    work=tmp_path/'s-q11-abcd1234/S'
    prefix=work/'runs/tad-sim/modules/P1_Planning/install'
    path=work/'runs/tad-sim/runs'/('c'*32)
    lp=prefix/'lib/local_path_planner/local_path_planner'
    cfg=prefix/'share/local_path_planner/config'
    files=[cfg/(n+'.yaml') for n in ('vehicle','gridmap_generator','lidar','control')]
    files.extend([prefix/'share/p1_planning/config/planning.yaml',work.parent/'tmp/launch_params_abcd'])
    argv=[str(lp),*restart.ARGS]
    args=[]
    for f in files:
        argv+=['--params-file',str(f)]
        args.append(dict(path=str(f),sha256=hashlib.sha256(b'{}').hexdigest(),contents='{}'))
    argv.extend(restart.REMAP)
    lp_proc=dict(entry=str(lp),executable=str(lp),argv=argv,parameters=args,pid=101)
    params={f'member{i}':i for i in range(137)}
    token=path.name
    save(path/'planning-processes.json',[lp_proc,*[dict(entry=f'm{i}',pid=102+i) for i in range(4)]])
    save(path/'planning-registration.json',dict(pid=100))
    save(path/'module-readback.json',dict(parameters={'local_path_planner/'+k:v for k,v in params.items()},
                                          token=token,differences={}))
    run=NS(path=path,run_id=token,manifest=dict(campaign=dict(cid=restart.CID),
                                                formal=dict(condition_sha256=restart.CID)))
    sig=dict(old_pid=101,old_start=99,parent=100,scope=token,
             command=digest(argv),binary='b',parameters=digest(params),
             before=endpoints(1),signal='SIGTERM',domain=21)
    left=dict(old_pid=101,old_start=99,pidfd_exit=True,observer_domain=21,observer_init_ns=3)
    spawn=dict(new_pid=106,new_start=200,binary='b',command=digest(argv),domain=21)
    up=dict(after=endpoints(2),new_pid=106,parameters=params,command=digest(argv),binary='b',readback=True)
    return NS(run=run,work=work,proc=lp_proc,sent=sig,offline=left,starting=spawn,online=up)


def test_generation_initial_readback_and_partial_or_reused_ids():
    first,second=endpoints(1),endpoints(2)
    assert restart.generation(first,None)
    assert not restart.generation(first,{})
    assert restart.generation(second,first)
    second[restart.INPUT]=first[restart.OUTPUT[0]]
    assert not restart.generation(second,first)


def test_original_arguments_and_scope(info):
    assert restart.invocation(info.work,info.proc)==info.proc['argv']


@pytest.mark.parametrize('ended',[True,False])
def test_direct_child_cleanup_by_handle_only(monkeypatch,ended):
    action=restart.Restart()
    child=NS(status=0 if ended else None)
    child.poll=lambda:child.status
    child.wait=lambda timeout:setattr(child,'status',0)
    action.child,action.child_fd=child,789
    calls=[]
    with monkeypatch.context() as scoped:
        scoped.setattr(restart,'os',NS(close=lambda fd:calls.append(('closed',fd))))
        scoped.setattr(restart.signal,'pidfd_send_signal',lambda fd,sig:calls.append((sig,fd)))
        if ended:
            with pytest.raises(ValueError):
                action.check_child()
        else:
            action.check_child()
        action.close()
        action.close()
    assert calls==([] if ended else [(restart.signal.SIGINT,789)])+[('closed',789)]


@pytest.mark.parametrize('key',['navigation','tuning','manual','patch'])
def test_external_request_fails_before_any_publisher(key):
    pytest.importorskip('rclpy')
    from adapter.tad_ros_runtime import TadRosRuntime
    with pytest.raises(ValueError,match='脚本外操作'):
        TadRosRuntime.step(NS(representative=object()),50,[],**{key:[dict(navigation='continue')]})


def test_wrong_arguments_and_scope(info):
    for key,value in [('pid',0),('argv',info.proc['argv']+['--bad']),('entry','/tmp/fake')]:
        with pytest.raises(ValueError):
            restart.invocation(info.work,dict(info.proc,**{key:value}))
    for entry,key,change in [(-1,'path','/tmp/launch_params_bad'),(0,'contents','edited')]:
        changed=deepcopy(info.proc)
        changed['parameters'][entry][key]=change
        with pytest.raises(ValueError):
            restart.invocation(info.work,changed)
    with pytest.raises(ValueError):
        restart.selection(NS(root=Path('/unregistered/S'),run_dir=info.run.path))
    with pytest.raises(ValueError):
        restart.selection(NS(root=info.work,run_dir=info.run.path,processes_verified=False))


def drive(info,monkeypatch,last=2300):
    monkeypatch.setattr(receipt,'take',lambda *a:[])
    events={50:'sent',100:'offline',1100:'starting',1200:'online'}
    audit=receipt.Audit(info.run)
    phase='armed'
    for t in range(0,last+1,50):
        rec=None
        if t in events:
            phase=events[t]
            rec=dict(getattr(info,phase),phase=phase,wall_ns=1000+t,ms=t)
        f=dict(sim_ms=t,x=189.99 if t<50 else 190.,lp_restart=dict(phase=phase,receipt=rec))
        if 1100<t<=1200:
            g=dict(version='lp-dual-v1',ms=t,domain=21,old_pid=101,new_pid=106,new_start=200,
                   primary=endpoints(2),fresh=endpoints(2),joint=True,requested=True)
            if t==1200:
                g['confirmed']=dict(primary=endpoints(2),fresh=endpoints(2))
            f['lp_restart']['graph']=g
        view=dict(task=info.run.run_id+'/1',accepted=True,brake=int(t>50),plan_valid=t>=1200,
                  plan_ms=t,speed=0. if 100<=t<1300 else 1.)
        audit.step(f,view,None)
    return audit.finish()


def test_restart_is_not_permission_to_move(info,monkeypatch):
    ok,v,marks,issues=drive(info,monkeypatch)
    assert ok and not v['confirmation'] and marks['lp.stopped']==1100
    assert marks['lp.motion_without_confirmation']==1300 and marks['lp.new_plan']==1200
    assert any('未经本次确认' in note for note in issues)
    assert not drive(info,monkeypatch,0)[0]
    with pytest.raises(ValueError):
        drive(info,monkeypatch,1150)


@pytest.mark.parametrize('event,key,value',[
    ('sent','old_pid',999),('sent','parent',999),('sent','command','bad'),
    ('offline','pidfd_exit',False),('offline','old_start',1),('starting','binary','other'),
    ('starting','new_pid',101),('starting','domain',10),('online','after',endpoints(1)),
    ('online','new_pid',101),('online','parameters',{}),('online','readback',False)])
def test_mismatched_process_generation(info,monkeypatch,event,key,value):
    getattr(info,event)[key]=value
    with pytest.raises(ValueError):
        drive(info,monkeypatch)


def test_step_uses_sdk_time_and_fires_only_once(info,monkeypatch):
    action=restart.Restart()
    def interrupt(runtime):
        action.proc=info.proc
        action.started=99
        action.exit_poll=NS(poll=lambda _:True)
        return info.sent
    monkeypatch.setattr(action,'interrupt',interrupt)
    monkeypatch.setattr(action,'spawn',lambda _:info.starting)
    from types import SimpleNamespace
    import representative_lp_dual
    observer=SimpleNamespace(init_ns=10,sample=lambda runtime,restart,t:(info.online,dict(ms=t)))
    monkeypatch.setattr(representative_lp_dual,'Observer',lambda domain,offline:observer)
    emitted=[]
    for t in range(0,2201,50):
        v=action.step(NS(sim_ms=t,state=NS(x=189 if t==0 else 190),domain=21))
        if v['receipt']:
            emitted.append((v['phase'],t))
    assert emitted==[('sent',50),('offline',100),('starting',1100),('online',1150)]
    with pytest.raises(ValueError):
        action.step(NS(sim_ms=0))
