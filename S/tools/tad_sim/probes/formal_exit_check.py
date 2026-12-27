"""Q27.6 已关闭记录的进程关系与启动器退出分支。没有创建、探测或终止实际进程。"""
import ast
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace as NS

from formal import PLAN,approved,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file

T = ROOT/'tools/tad_sim'
SOURCES = {'planning':(ROOT/'adapter/tad_ros_runtime.py','TadRosRuntime','step'),
           'control':(T/'control_module.py','ControlModule','on_step')}
TARGET = {'GP':('planning','route_planner_node'),'LP':('planning','local_path_planner'),
          'C':('control','tracker')}
BUNDLE = {'planning':'P1_Planning','control':'C1_Control'}


def nodes(source):
    tree = ast.parse(source)
    names = []
    for call in ast.walk(tree):
        if not isinstance(call,ast.Call):
            continue
        require(ast.unparse(call.func) in (
            'Node','LaunchDescription','DeclareLaunchArgument','LaunchConfiguration',
            'PathJoinSubstitution','FindPackageShare','ParameterValue','OpaqueFunction',
            '_share','SetEnvironmentVariable','Path(vehicle_file).read_text','Path','math.radians',
            "LaunchConfiguration('vehicle_spec').perform",'yaml.safe_load','dict'),'启动结构需重新核对 '+ast.unparse(call.func))
        if ast.unparse(call.func)=='Node':
            kw = {k.arg:k.value for k in call.keywords}
            require(not ({None,'respawn','on_exit','condition'} & kw.keys()),'节点退出策略变化')
            names.append(ast.literal_eval(kw['executable']))
    require(names and len(names)==len(set(names)),'节点清单重复或为空')
    return sorted(names)


def roster(folder,kind,names):
    reg = json.loads((folder/(kind+'-registration.json')).read_bytes())
    children = json.loads((folder/(kind+'-processes.json')).read_bytes())
    require(reg['command'][:4]==['ros2','launch',BUNDLE[kind].lower(),kind+'.launch.py']
            and reg['registration']==BUNDLE[kind],'启动命令变化')
    pids = [c['pid'] for c in children]+[reg['pid']]
    require(len(pids)==len(set(pids)) and all(isinstance(p,int) and p>0 for p in pids)
            and sorted(Path(c['entry']).name for c in children)==names
            and all('/modules/'+BUNDLE[kind]+'/install/lib/' in c['entry'] for c in children),
            '启动器与实际入口无法一一对应')
    return dict(parent=reg['pid'],children={Path(c['entry']).name:c['pid'] for c in children},
                registration=digest(reg),processes=digest(children))


class ReachedSpin(Exception):
    pass


def probe(kind,code):
    source,cls,method = SOURCES[kind]
    tree = ast.parse(source.read_text())
    base, = [x for x in tree.body if isinstance(x,ast.ClassDef) and x.name==cls]
    fn, = [x for x in base.body if isinstance(x,ast.FunctionDef) and x.name==method]
    # 只加载指定实例方法，环境不提供 subprocess 或 ROS。
    env = dict(math=math,time=time)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(source),'exec'),env)
    polls = []
    child = NS(poll=lambda:polls.append(code) or code,returncode=code)
    def spin(_):
        raise ReachedSpin()
    with TemporaryDirectory() as folder:
        stub = NS(children=[child],child=child,log=NS(name='offline'),sim_ms=450.,
                  representative=None,lp_restart=None,
                  wall_start=None,_spin=spin,recorded=True,directory=Path(folder),name='C1_Control')
        result = dict(launcher_return=code,exception=None,receipt=None,spin=False)
        try:
            if kind=='planning':
                env[method](stub,500,[])
            else:
                env[method](stub,NS(timestamp=lambda:500))
        except ReachedSpin:
            result['spin'] = True
        except RuntimeError as exc:
            result['exception'] = str(exc)
        path = Path(folder)/'control-exit.json'
        if path.exists():
            result['receipt'] = json.loads(path.read_bytes())
        expected = None
        if code is not None:
            expected = 'Native planner exited; see offline' if kind=='planning' else '所选控制模块提前退出'
        require(polls==[code] and result['exception']==expected and
                result['spin']==(kind=='planning' and code is None) and result['receipt']==(
                    dict(registration='C1_Control',exit_code=code,sdk_ms=500)
                    if kind=='control' and code is not None else None),'启动器退出处理不符')
        return result


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,_,_,_ = approved(closed/'S/runs/tad-sim')
    launchers = {}
    for kind,b in BUNDLE.items():
        base = ROOT/'runs/tad-sim/modules'/b
        rel = Path(b.lower())/'launch'/(kind+'.launch.py')
        path = base/'install/share'/rel
        require(path.read_bytes()==(base/'source/src'/rel).read_bytes(),'启动入口与随包源码不一致')
        launchers[kind] = dict(nodes=nodes(path.read_text()),launch=digest_file(path),
            adapter=digest_file(SOURCES[kind][0]),samples=[probe(kind,rc) for rc in (None,0,1,-9)])
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'历史复核变化')
    pilots = []
    for token,v in sorted(reviews.items(),key=lambda x:x[1]['slot']):
        if v['slot'] not in (25,26,29):
            continue
        run = read_run(ROOT.parent/PILOT/'runs',token)
        require(run.locked and run.status=='complete' and run.manifest['campaign']['slot']==v['slot']
                and v['audit']=='verified','历史试跑')
        pilots.append(dict(slot=v['slot'],token=token,manifest=digest_file(run.path/'manifest.json'),
            actual={k:roster(run.path,k,z['nodes']) for k,z in launchers.items()}))
    records = []
    for i,row in enumerate(rows):
        if row['clause']!='Q27.6':
            continue
        p = row['params']
        kind,node = TARGET[p['module']]
        require(node in launchers[kind]['nodes'],'未找到候选节点')
        records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],module=p['module'],
            restart=p['restart'],candidate=node,launcher=kind,fault_injected=False))
    require(len(pilots)==3 and len(records)==6 and {(v['module'],v['restart']) for v in records}==
            {(k,f) for k in TARGET for f in (True,False)},'范围变化')
    return dict(plan=PLAN,source=closed.name,records=records,launchers=launchers,pilots=pilots,
                formal_executed=0,scope='仅验证启动关系和启动器退出分支，未注入单节点故障或重启。')


if __name__=='__main__':
    import sys
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
