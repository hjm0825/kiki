"""Transient PID 1 for the read-only P1/C1 parameter check. No TAD, clock or goals."""
from collections import Counter
import os
from pathlib import Path
import signal
import subprocess
import time
from types import SimpleNamespace

from adapter.launch_parameters import configure
from adapter.module_readback import check_processes, readback
from ego_config import encode
from module_binding import digest
from module_parameters import parameters
from release_store import digest_file

from .contract import ensure, token
from .frozen_receipt import (DOMAIN, NAMES, NODES, S, SCOPE, VERSIONS, check_process, compare, exclusive,
                             installations, private, read, record)


def inputs(run, work, request):
    ns = private(work)
    ensure(token(run.name) and run.name==request['token'] and run.parent==work/'original-load'
           and run.resolve(strict=True)==run and os.environ['ROS_LOCALHOST_ONLY']=='1'
           and os.environ['ROS_DOMAIN_ID']==DOMAIN and ns.keys()==request['parent'].keys()
           and all(ns[k]!=request['parent'][k] for k in ns), '独立加载命名空间或域错误')
    ref = request['reference']
    site = Path(request['map_file'])
    vehicle = S/'vehicle/t100.yaml'
    ensure(site.resolve(strict=True)==site and site.parent.parent==work/'maps'
           and site.name=='effective.json' and digest_file(site)==ref['map_sha256']
           and digest_file(vehicle)==ref['vehicle_sha256'] and request['log_root']==str(run/'glog'),
           '只允许当前私有城区地图与 T100 车型')
    installed = installations(work)
    cfg, binding = request['config'], request['binding']
    ensure(digest(cfg)==ref['config_sha256'] and cfg['selected']==VERSIONS
           and type(request['epoch']) is int and request['epoch']>0
           and binding['ego']==ref['ego']=='Ego_001' and binding['scene_id']==ref['scene_id']
           and binding['revision']==ref['revision'] and not binding['weather']['effects']['algorithm']
           and binding['observation']['mode']!='real','独立加载来源或支持范围异常')
    for role,version in VERSIONS.items():
        entry = parameters(work/'modules',vehicle,version)
        saved = cfg['versions'][version]
        values = entry.validate(saved['values'])
        changes = {k:v for k,v in values.items() if v!=entry.values[k]}
        ensure(entry.identity==installed[role]==saved['identity']==binding[role]['identity']
               and encode(values)==encode(saved['values'])==encode(binding[role]['values'])
               and encode(changes)==encode(binding[role]['overrides']),
               '原包身份、保存值或有效覆盖项与独立安装不同')
    return ns


def start_ticks(pid):
    return int((Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()[19])


def launch(run, work, request, role, children):
    name = NAMES[role]
    prefix = work/'modules'/name/'install'
    command = ['/opt/ros/humble/bin/ros2','launch']
    if role=='planning':
        command += ['p1_planning','planning.launch.py','map_file:='+request['map_file'],
                    'log_root:='+str(run/'glog'),'vehicle_spec:='+str(S/'vehicle/t100.yaml')]
    else:
        command += ['c1_control','control.launch.py','task_id:='+run.name]
    command.append('scene_epoch:='+str(request['epoch']))
    command = configure(command,run,role,request['binding'])
    argv = ['/bin/bash','-ec','prefix="$1"; shift; COLCON_CURRENT_PREFIX="$prefix" '
            'source "$prefix/local_setup.bash"; exec "$@"','s-original',str(prefix),*command]
    env = dict(os.environ,PLANNING_SIM_ROOT=str(S),PLANNING_SIM_VEHICLE='t100',T100_MODULE_NAME=name)
    with (run/(role+'.log')).open('xb') as log:
        process = subprocess.Popen(argv,cwd=run,stdin=subprocess.DEVNULL,stdout=log,
                                   stderr=subprocess.STDOUT,env=env,start_new_session=True)
        children[role] = process
        record(run/(role+'-registration.json'),dict(registration=name,pid=process.pid,
                                                     command=command,prefix=str(prefix),start_ticks=start_ticks(process.pid)))


def observe(runtime, children):
    result = {}
    for role,process in children.items():
        ensure(process.poll() is None,'算法启动器已退出 · '+role)
        reg = read(runtime.run_dir/(role+'-registration.json'))
        prefix = runtime.root/'runs/tad-sim/modules'/NAMES[role]/'install'
        ensure(reg['pid']==process.pid and reg['start_ticks']==start_ticks(process.pid)
               and reg['command']==process.args[5:] and reg['prefix']==str(prefix.resolve(strict=True)),
               '独立启动器或命令与记录不同')
        for row in check_processes(runtime.root,role,runtime.binding[role],reg):
            check_process(role,prefix.resolve(strict=True),row)
            pid = str(row['pid'])
            proc = Path('/proc')/pid
            env = (proc/'environ').read_bytes().split(b'\0')
            ensure(b'ROS_LOCALHOST_ONLY=1' in env and ('ROS_DOMAIN_ID='+DOMAIN).encode() in env
                   and pid not in result,'节点不属于本次独立回环域')
            result[pid] = dict(start_ticks=start_ticks(pid),launcher=process.pid,entry=row['entry'],
                               launcher_ticks=reg['start_ticks'],arguments_sha256=digest(row['argv']),
                               sha256=digest_file(Path(row['entry'])))
    ensure(len(result)==len(NODES),'未发现全部独立算法进程')
    return result


def ready(node):
    graph = Counter(node.get_node_names_and_namespaces())
    ensure(all(graph[(n,'/')]<=1 for n in NODES),'参数服务节点重名')
    if not all(graph[(n,'/')]==1 for n in NODES):
        return False
    for name in NODES:
        names = dict(node.get_service_names_and_types_by_node(name,'/'))
        for path,kind in (('list_parameters','ListParameters'),('get_parameters','GetParameters')):
            if names.get('/'+name+'/'+path)!=['rcl_interfaces/srv/'+kind]:
                return False
    return True


def check(run, work, request, children, ns):
    import rclpy
    from rclpy.executors import SingleThreadedExecutor

    # Native SDK validation looks up root/runs/tad-sim/modules. This private alias
    # points at the actual imports without touching S/runs/tad-sim or copying binaries.
    root = run/'readback-root'
    alias = root/'runs/tad-sim/modules'
    alias.parent.mkdir(parents=True)
    alias.symlink_to(work/'modules',target_is_directory=True)
    ensure(alias.resolve(strict=True)==work/'modules','私有原包入口无效')
    for role in NAMES:
        launch(run,work,request,role,children)
    rclpy.init(args=[])
    node = rclpy.create_node('s_original_readback',start_parameter_services=False,enable_rosout=False)
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    try:
        runtime = SimpleNamespace(root=root,run_dir=run,binding=request['binding'],epoch=request['epoch'],
                                  map_file=Path(request['map_file']),node=node,executor=executor,
                                  sim_ms=None,business_id=None,traffic_map=None)
        until = time.monotonic()+25
        while not ready(node):
            ensure(time.monotonic()<until and all(p.poll() is None for p in children.values()),
                   '六节点参数服务未就绪')
            executor.spin_once(timeout_sec=.1)
        before = observe(runtime,children)
        readback(runtime)
        ensure(ready(node) and observe(runtime,children)==before,'实收期间进程或服务发生变化')
        compare(request,read(run/'module-readback.json'))
        def checksums(suffix):
            return {r:digest(read(run/(r+'-'+suffix+'.json'))) for r in NAMES}
        record(run/'observation.json',dict(scope=SCOPE,token=run.name,domain=DOMAIN,namespaces=ns,
                                          registration_sha256=checksums('registration'),
                                          processes_sha256=checksums('processes'),
                                          request_sha256=digest(request),nodes=sorted(NODES),children=before))
    finally:
        executor.remove_node(node)
        executor.shutdown(timeout_sec=1)
        node.destroy_node()
        rclpy.try_shutdown()


def close(run, children):
    # Only PID 1 of the verified inner namespace can reach this point.
    for sig,seconds in ((signal.SIGINT,4),(signal.SIGTERM,2),(signal.SIGKILL,1)):
        for process in children.values():
            try:
                os.killpg(process.pid,sig)
            except ProcessLookupError:
                pass
        until = time.monotonic()+seconds
        while True:
            if all(p.poll() is not None for p in children.values()):
                try:
                    while os.waitpid(-1,os.WNOHANG)[0]:
                        pass
                except ChildProcessError:
                    pass
            remaining = sorted(int(p.name) for p in Path('/proc').iterdir() if p.name.isdecimal() and p.name!='1')
            if not remaining or time.monotonic()>=until:
                break
            time.sleep(.05)
        if not remaining:
            break
    record(run/'cleanup.json',dict(token=run.name,remaining=remaining,closed=not remaining))
    ensure(not remaining,'独立子进程未全部回收')


def main():
    run = Path.cwd()
    work = run.parent.parent
    fd = int(os.environ.pop('S_LOCK_FD'))
    exclusive(fd)
    os.set_inheritable(fd,False)
    request = read(run/'request.json')
    ns = inputs(run,work,request)
    children = {}
    try:
        check(run,work,request,children,ns)
    finally:
        close(run,children)


if __name__=='__main__':
    main()
