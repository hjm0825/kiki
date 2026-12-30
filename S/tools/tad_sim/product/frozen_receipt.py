"""One fixed pair. A real process and its parameter service must agree on every value."""
import fcntl
import json
import os
from pathlib import Path
import socket
import stat

from adapter.module_readback import differences, PLANNERS
from ego_config import encode
from module_binding import digest
from module_package import host_compatible
from release_store import FROZEN, digest_file, identity, verify

from .contract import ensure, token


S = Path(__file__).resolve().parents[3]
LOCK = S/'runs/.p2-mvp.lock'
NAMES = dict(planning='P1_Planning',control='C1_Control')
VERSIONS = dict(planning='P1.0.0',control='C1.0.0')
ENTRIES = dict(planning=PLANNERS,control=('c1_control/tracker',))
NODES = tuple(p.split('/')[1] for p in PLANNERS)+('c1_control',)
DOMAIN = '148'
SCOPE = 'independent-ros-parameters-v1'


def read(path):
    return json.loads(path.read_bytes())


def record(path, value):
    with path.open('x') as stream:
        stream.write(encode(value)+'\n')


def private(work):
    ensure(os.getpid()==1 and os.geteuid()!=0 and Path.home()==work/'home'
           and (work/'home').resolve(strict=True)==work/'home'
           and work.name.startswith('p2-workbench-') and work.resolve(strict=True)==work
           and work.stat().st_uid==os.geteuid() and not work.stat().st_mode & 0o077
           and [name for _,name in socket.if_nameindex()]==['lo'],
           '实际加载只允许在独立进程和回环网络的私有 S 工作台内进行')
    return {k:os.readlink('/proc/self/ns/'+k) for k in ('net','ipc','pid')}


def exclusive(fd):
    # The viewer and its disposable child retain the same open file description.
    ensure(LOCK.resolve(strict=True)==LOCK and os.path.samestat(os.fstat(fd),LOCK.stat()),
           '单实例锁不属于本机当前工作区')
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise ValueError('已有仿真或独立加载占用单实例窗口') from exc


def check_payload(folder):
    # The release fingerprint deliberately skips bytecode. The transient loader may
    # only import the exact ordinary files of a frozen, unpacked delivery.
    ensure(folder.resolve(strict=True)==folder and {p.name for p in folder.iterdir()}==
           {'package.json','import.json','install'}, '原包私库清单或载荷目录不符')
    for name in ('import.json','package.json'):
        ensure(stat.S_ISREG((folder/name).lstat().st_mode), '原包登记应为本地普通文件')
    prefix = folder/'install'
    ensure(stat.S_ISDIR(prefix.lstat().st_mode), '仅支持原包私库安装目录')
    for item in prefix.rglob('*'):
        mode = item.lstat().st_mode
        ensure((stat.S_ISREG(mode) or stat.S_ISDIR(mode)) and item.name!='__pycache__'
               and item.suffix not in ('.pyc','.pyo'), '原包安装含链接、缓存或非常规载荷')


def check_process(role, prefix, row):
    """Use the fixed native executable or the exact Python tracker invocation."""
    entry = row['entry']
    ensure(entry in {str(prefix/'lib'/name) for name in ENTRIES[role]} and
           type(row['argv']) is list and row['argv'], '算法实际入口不符')
    if role=='planning':
        ensure(row['executable']==row['argv'][0]==entry,'规划程序与启动参数不符')
        return
    python = Path('/usr/bin/python3')
    ensure(row['argv'][:2]==[str(python),entry] and row['executable']==str(python.resolve(strict=True))
           and Path(entry).read_bytes().splitlines()[:2]==
           [b'#!/usr/bin/python3',b'from c1_control.tracker_node import main'],
           '控制解释器或跟踪器入口不符')
    libs = {str(prefix/'lib'/('lib'+name+'__rosidl_typesupport_c.so'))
            for name in ('carla_sim_msgs','ld_control_feedback_msgs','module_diagnostics')}
    names = {Path(lib).name for lib in libs}
    ensure({lib for lib in row['libraries'] if Path(lib).name in names}==libs,
           '控制消息库不属于当前安装或缺失')


def installations(work):
    store = work/'modules'
    ensure(host_compatible() and store.resolve(strict=True)==store, '原包依赖或安装目录不可核验')
    result = {}
    for role,name in NAMES.items():
        frozen = FROZEN[name]
        folder = store/name
        prefix = folder/'install'
        check_payload(folder)
        ensure((prefix/'local_setup.bash').is_file()
               and digest_file(S/'packages/module-bundles'/(name+'.tadmod'))==frozen['archive'],
               '原包或启动依赖与冻结交付不一致 · '+name)
        verified = verify(store,name)
        ensure(verified==frozen['registration'] and frozen['display']==VERSIONS[role],
               '安装内容或完整版本与冻结原包不符 · '+name)
        result[role] = identity(verified)
    return result


def compare(request, report):
    """Rebuild the exact service table, including run-specific fields, from the saved pair."""
    ref, binding = request['reference'], request['binding']
    ensure(token(request['token']) and type(request['epoch']) is int and request['epoch']>0
           and report['token']==request['token'] and type(report['epoch']) is int and report['epoch']==request['epoch']
           and report['sdk_ms'] is None and report['differences']=={},
           '实收回执的请求、时钟或差异异常')
    ensure(binding['scene_id']==ref['scene_id'] and binding['ego']==ref['ego']=='Ego_001'
           and binding['revision']==ref['revision'] and digest(request['config'])==ref['config_sha256']
           and request['config']['selected']==VERSIONS, '原场景、主车或保存修订不符')
    values = report['parameters']
    expected = {'route_map_server/map_file':request['map_file'],
                'route_planner_node/route_planner.glog_dir':request['log_root'],
                'route_planner_node/diagnostics.scene_epoch':request['epoch'],
                'c1_control/task_id':request['token'],'c1_control/scene_epoch':request['epoch']}
    roles = {}
    for role, name in NAMES.items():
        member = binding[role]
        saved = request['config']['versions'][VERSIONS[role]]
        ensure(saved['identity']==member['identity']==identity(FROZEN[name]['registration'])
               and encode(saved['values'])==encode(member['values']) and saved['values']
               and not expected.keys() & saved['values'].keys(), '原包身份或保存值已变化 · '+name)
        expected.update(saved['values'])
        current = {k:values[k] for k in saved['values'] if k in values}
        roles[role] = dict(identity=member['identity'],count=len(current),values=current,
                           values_sha256=digest(current))
    ensure(not differences(expected,values) and encode(expected)==encode(values) and
           {k.split('/')[0] for k in values}==set(NODES), '六节点实收参数与已保存值或本次启动参数不符')
    return roles


def confirm(run, request):
    """Read only the just-created raw files, after the private PID namespace has exited."""
    work = run.parent.parent
    ensure(token(request['request_id']) and token(run.name) and run.name!=request['request_id']
           and run.name==request['token'] and run.parent==work/'original-load'
           and request['log_root']==str(run/'glog') and encode(read(run/'request.json'))==encode(request),
           '实收目录或请求号不匹配')
    observed = read(run/'observation.json')
    ensure(set(request['parent'])=={'net','ipc','pid'} and observed['token']==run.name
           and observed['request_sha256']==digest(request)
           and observed['domain']==DOMAIN and observed['nodes']==sorted(NODES)
           and observed['scope']==SCOPE and observed['namespaces'].keys()==request['parent'].keys()
           and all(observed['namespaces'][k]!=ns for k,ns in request['parent'].items())
           and read(run/'cleanup.json')==dict(token=run.name,remaining=[],closed=True),
           '独立环境、服务来源或进程回收未确认')
    pids, launchers = set(), set()
    for role,name in NAMES.items():
        prefix = work/'modules'/name/'install'
        rows = read(run/(role+'-processes.json'))
        launcher = read(run/(role+'-registration.json'))
        ensure(observed['registration_sha256'][role]==digest(launcher) and
               observed['processes_sha256'][role]==digest(rows) and
               launcher['registration']==name and launcher['prefix']==str(prefix)
               and type(launcher['pid']) is int and launcher['pid']>1 and
               sorted(row['entry'] for row in rows)==sorted(str(prefix/'lib'/e) for e in ENTRIES[role]),
               '独立启动入口或数量不符 · '+name)
        ensure(launcher['pid'] not in launchers, '独立启动器进程重复')
        launchers.add(launcher['pid'])
        for row in rows:
            check_process(role,prefix,row)
            pid = row['pid']
            info = observed['children'][str(pid)]
            ensure(type(pid) is int and pid>1 and pid not in pids and
                   type(info['start_ticks']) is int and info['start_ticks']>0 and
                   info['launcher']==launcher['pid'] and info['entry']==row['entry'] and
                   info['launcher_ticks']==launcher['start_ticks'] and
                   type(info['launcher_ticks']) is int and 0<info['launcher_ticks']<=info['start_ticks'] and
                   info['arguments_sha256']==digest(row['argv']) and
                   info['sha256']==digest_file(Path(row['entry'])),
                   '算法进程、入口或消息库不符 · '+name)
            pids.add(pid)
    ensure(not launchers.intersection(pids) and len(pids)==len(observed['children'])==len(NODES),
           '六个独立算法进程缺证')
    report = read(run/'module-readback.json')
    roles = compare(request,report)
    return dict(scope=SCOPE,token=run.name,reference=request['reference'],roles=roles,
                request_id=request['request_id'],nodes=sorted(NODES),readback_sha256=digest(report),
                issues=request['issues'],processes=len(pids),closed=True,tad_reset=False,dispatch=False)
