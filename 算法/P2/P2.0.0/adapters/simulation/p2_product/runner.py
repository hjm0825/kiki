"""Launch only the isolated S native coordinator. Never open an existing drive for writing."""
import argparse
from contextlib import contextmanager, nullcontext
import fcntl
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
from types import SimpleNamespace
from urllib.request import urlopen
import uuid

from adapter.weather import factory as weather_defaults
from coordinator_commands import play_command, SETUP_HTTP_TIMEOUT_S
from ego_geometry import expected
from history import _save, read_run
from map_scenes import scene_documents
from native_scene import materialize
from . import cases, deployment, edited, dispatch_guard
from .capture import frozen_inputs, ENGINE_FILES, capture
from profile import configure
from release_store import digest_file
from .dispatch import MeasuredDiagnostics
from site_map import SiteMap
from adapters.control.frozen import load
from .candidate import check as check_candidate, files, sha, resources
from .scenarios import S,PROJECT,ROOT,PLANNER,CONTROLLER,SPEC,STEP,vehicle,xyz,context,digest

APP=S/'vendor/tadsim-1.0.0/opt/tadsim/resources/app'
URL='http://127.0.0.1:8302'
HERE=Path(__file__).resolve().parent


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def versions(program, experiment=None, module_profile=None):
    build=program.parents[3]
    if os.environ.get('P2_ENGINEERING')=='1':
        release=_engineering(program)
    else:
        release=check_candidate(build,program)
    files=release['sources']
    identity=dict(version='P2.0.0',registration=PLANNER,role='planning',frozen=os.environ.get('P2_ENGINEERING')!='1',candidate=True,
                  source_sha256=digest(files),build_sha256=digest_file(program),
                  interface='p2-simulation-v3')
    control=load(vehicle(),edited=edited.tracker_config(module_profile))[2]
    if module_profile is not None:
        edited.binding(module_profile,identity,control,digest(release['interfaces']))
    return dict(planning=identity,control=control,sources=files,
                deployment=deployment.selection(identity,control,experiment),
                build_record=digest(release),compiler=release['compiler'],cmake=release['cmake'],
                interfaces_sha256=digest(release['interfaces']))


def prepare(state,site,case,rep,v, *, module_receipt=None):
    SITE=case["bundle_id"]
    require(('module_profile' in case) == (module_receipt is not None), '工作台来源与工程场景不符')
    token=module_receipt['run_id'] if module_receipt is not None else uuid.uuid4().hex
    target=state/'sessions'/token
    stage=target/'input'
    folder=stage/'scene'
    folder.mkdir(parents=True)
    (stage/'hadmap').mkdir()
    shutil.copyfile(state/'sites'/SITE/'roads.xodr',stage/'hadmap'/site.name)
    name=case['case_id']
    path=folder/(name+'.sim')
    t_path=folder/(name+'_traffic.xml')
    points={n['id']:xyz(n['pose']) for n in case['graph']['nodes']}
    obj=case['positions']
    doc,traffic=scene_documents(site,name,obj,t_path.name)
    doc.write(path,encoding='utf-8',xml_declaration=True)
    traffic.write(t_path,encoding='utf-8',xml_declaration=True)
    _save(stage/'revision.json',dict(condition=digest(case),map=SITE,seed=case['seed']))
    meta=dict(schema=1,case_id=name,label=case['label'],repeat=rep,slot=case['slot'],
              condition_hash=case['cid'],build=v['planning']['build_sha256'],ego='Ego_001',
              version='P2.0.0',controller_version='C1.0.0',variant=case['category'],
              acceptance=v['planning']['frozen'],bundle_id=SITE,layer=case['layer'])
    snap=dict(native_engines={k:digest_file(APP/'service'/k) for k in ENGINE_FILES},p2_product=meta,scene_name=name+' '+case['label'],bundle_id=SITE,ego_geometry=expected(SPEC),
              start_pose=points['A'],goal_pose=points['B'],waypoints=[],start_speed=0.,step_ms=STEP,
              scene_objects=[],traffic_events=[],traffic_random_seed=case['seed'],
              native_scene_digest=digest_file(path),scene_digest=digest_file(stage/'revision.json'),
              simulation_release=json.loads((S/'release.json').read_text())['id'],**site.snapshot_fields)
    binding=dict(ego='Ego_001',planning=dict(identity=v['planning']),control=dict(identity=v['control']),
                 observation=case['sensor'],weather=dict(weather_defaults(),override_file=True))
    manifest=dict(request_id=token,mode='formal',record=True,recording='locked',step_ms=STEP,
                  plan_valid_ms=100,condition=case,snapshot=snap,binding=binding,scheme_id=1,
                  scheme_name='P2.0.0 + C1.0.0',version=dict(v['planning'],id=PLANNER),
                  control=dict(v['control'],id=CONTROLLER),deployment=v['deployment'],
                  p2_context=context(token,case,digest(v['deployment'])))
    if module_receipt is not None:
        manifest['module_receipt']=module_receipt
    src=SimpleNamespace(root=stage,scenario_path=path)
    path=materialize(src,target,manifest,state/'native-profile')
    return path,manifest


@contextmanager
def coordinator(state, *, stage_logs=False):
    profile=state/'native-profile'
    entries=[dict(name=n,interface='p2-simulation-v3',protocol_sha256=digest('p2-simulation-v3'))
             for n in (PLANNER,CONTROLLER)]
    configure(S,APP,profile,internal_pair=(entries,HERE/'run_sdk.sh'))
    from .log_spool import native_logs
    log_store=native_logs(state) if stage_logs else nullcontext(profile/'log')
    with log_store as logdir, _process(state,profile,logdir) as process:
        yield process


@contextmanager
def _process(state,profile,logdir):
    cfg=profile/'sys/local_service.config'
    data=json.loads(cfg.read_bytes())
    # The stop_scenario issuer must be scheduled last. The actual control
    # requests still occur synchronously inside each planning step.
    next(sc for sc in data['scheme']['schemes'] if sc['id']==1)['modules'].reverse()
    traffic=next(a for a in data['configs'] if a['name']=='Traffic')
    data['moduleLogDirectory']=str(logdir)
    traffic['binArgs'].append('--tx_log_dir='+str(logdir))
    _save(cfg,data)
    service=APP/'service'
    env=dict(os.environ,LD_LIBRARY_PATH=str(service/'simdeps'),P2_STATE=str(state))
    with (state/'native.log').open('xb') as log:
        process=subprocess.Popen([service/'txsim-local-service','--root='+str(profile),
                '--endpoint=127.0.0.1:8302','--logdir='+str(logdir)],env=env,
                stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
        try:
            for _ in range(120):
                require(process.poll() is None,'协调器提前退出')
                try:
                    with urlopen(URL+'/api/play/poll',timeout=1) as r:
                        if r.status==200:
                            break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError('协调器未就绪')
            with sqlite3.connect((profile/'data/service.sqlite').as_uri()+'?mode=ro',uri=True) as db:
                row=db.execute("SELECT scheme_id FROM multiego_scheme WHERE name='Ego_001'").fetchone()
                require(row==(1,),'调度器未加载唯一组合')
                pair=db.execute('SELECT modules FROM module_scheme WHERE id=1').fetchone()
                require(pair==(CONTROLLER+':50\n'+PLANNER+':50',),'调度器注册成员不符')
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def drive(state,path,manifest,process,*,interactive=False):
    token=manifest['request_id']
    session=state/'sessions'/token
    folder=state/'runs'/token
    diagnostics=MeasuredDiagnostics(state,URL,manifest,process)
    diagnostics.start()
    try:
        play_command(URL,'run',dict(scenarioPath=str(path),pauseOnStart=True),SETUP_HTTP_TIMEOUT_S)
        resets={}
        for role in ('planning','control'):
            r=json.loads((session/(role+'-reset.json')).read_bytes())
            require(r['identity']==manifest['binding'][role]['identity'] and r['token']==token
                    and r['role']==role and r['scheme_id']==1 and r['manifest_digest']==digest(manifest),
                    'SDK 实际加载身份失配')
            require(deployment.registered(r,token)==deployment.instance(token,r['pid']),
                    '运行实例与 SDK 重置记录不符')
            resets[role]=r
        require(resets['planning']['pid']!=resets['control']['pid'],'控制进程未独立')
        ready=json.loads((session/'service-ready.json').read_bytes())
        require(ready['ready'] is True and ready['wire_version']==3 and ready['domain']==156
                and ready['token']==token and ready['pid']==resets['planning']['pid']
                and ready['start_ns']<=ready['end_ns']<=time.monotonic_ns(),'服务发现记录不符')
        _save(folder/'sdk-members.json',resets,durable=True)
        _save(state/'active.json',dict(token=token))
        diagnostics.before_resume()
        from . import scheduler
        timeout=manifest['condition']['timeout_ms']/1000+90
        if scheduler.enabled(manifest['condition']):
            scheduler.run(URL,session,manifest,diagnostics,timeout)
        elif interactive:
            from . import world_control
            if 'module_receipt' in manifest:
                require(world_control.connected(), '工作台工程参数不能无连接恢复')
            if world_control.connected():
                world_control.run(URL,state,manifest,diagnostics,timeout)
            else:
                play_command(URL,'resume',{},timeout)
        else:
            play_command(URL,'resume',{},timeout)
    except BaseException:
        try:
            play_command(URL,'stop',{},10)
        except (ValueError,OSError):
            pass
        raise
    finally:
        try:
            diagnostics.close()
        finally:
            _save(state/'active.json',dict(token=None))
    run=read_run(state/'runs',token)
    audit=run.audit()
    # P2 uses S's full ordered recorder and its original queue proofs. P1's
    # campaign registration and final markers are not shared with this run.
    from formal_writer import verify_queue, diagnostics_proof
    writer=diagnostics.archive.writer
    queues=dict(sdk=run.manifest.get('write_queue'),diagnostics=dict(writer.stats))
    evidence=dict(status=run.status,outcome=run.outcome,frames=run.manifest['frame_count'],
                  diagnostics=diagnostics.error,audit=audit,control_sdk=None,queues=queues)
    try:
        evidence['control_sdk']=ctl=json.loads((session/'control-stop.json').read_bytes())
        sdk=json.loads((folder/'sdk-execution.json').read_bytes())
        require(not writer.thread.is_alive() and not writer.error and not writer.reason and
                not diagnostics.error,'协调器诊断未排空')
        verify_queue(run.manifest)
        diagnostics_proof(run,queues['diagnostics'])
        require(all(ctl[k]==sdk[k] for k in ('steps','first_sdk_ms','last_sdk_ms')) and
                ctl['pid']==resets['control']['pid'] and not ctl['service_error'] and
                ctl['ros_requests']==sdk['steps']==run.manifest['frame_count'],'双模块调度步或控制实收不一致')
    except (KeyError,OSError,TypeError,ValueError) as exc:
        evidence['error']=str(exc)
        raise
    finally:
        _save(folder/'audit.json',evidence,durable=True)
    return evidence


def _engineering(program):
    return dict(sources={str(p):sha(ROOT/p) for p in files(ROOT)},
                program=sha(program),interfaces=resources(Path(os.environ['P2_CONTROL_PREFIX'])),
                compiler='工程联测',cmake='独立构建')


def execute(state,program,slots,acceptance,interactive=False,supplement=None,module_profile=None):
    require(not interactive or (not acceptance and len(slots)==1 and os.environ.get('P2_ENGINEERING')=='1'),
            '交互模式仅允许一个独立工程场景')
    require(slots and len(slots)==len(set(slots)),'槽位为空或重复')
    require(socket.if_nameindex()==[(1,'lo')] and os.getpid()==1,'只允许独立本机网络及进程空间')
    require(state.parent==S/'runs' and state.name.startswith('p2-product-') and
            not (state/'freeze.json').exists(),'禁止复写批次')
    os.environ['P2_EXECUTABLE']=str(program)
    if module_profile is not None or edited.selected(supplement):
        require(interactive and not acceptance and slots==[1] and edited.shape(module_profile)==supplement,
                '只能从已保存的主车配置创建单次工程任务')
    compiled=[cases.compile_case(k,supplement=supplement,module_profile=module_profile) for k in slots]
    if supplement is not None:
        from .operator_input import PROFILE
        from .cases.destination import custom
        require(interactive is (supplement==PROFILE or custom(supplement) or edited.selected(supplement)) and
                all(c.get('supplement')==supplement and c['layer']=='新增' and
                    bool(c.get('operator_actions')) is (supplement==PROFILE) and
                    bool(c.get('destination')) is custom(supplement) and
                    bool(c.get('module_profile')) is edited.selected(supplement) for c in compiled),
                '手动处置及自选目标仅限独立工程场景，禁止混入正式专项')
    from .speed_exercise import enabled
    experiment=enabled(compiled[0],acceptance,interactive,len(compiled))
    v=versions(program,experiment,module_profile)
    require(v['planning']['frozen'] is acceptance,'工程和正式候选不能混用')
    from .cases.wall_proof import preflight as wall_preflight
    for case in compiled:
        wall_preflight(case,Path(os.environ['P2_CONTROL_PREFIX']))
    plan=dict(schema=1,versions=v,cases=compiled,step_ms=STEP,vehicle=vehicle(),acceptance=acceptance,
              **frozen_inputs(acceptance))
    if supplement is not None:
        plan['supplement']=supplement
    if interactive:
        plan['interactive']=True
        for name in ('in','out'):
            (state/'interactive'/name).mkdir(parents=True,mode=0o700)
    module_receipt=None
    if module_profile is not None:
        from .editor_channel import receive
        plan['module_origin'],module_receipt=receive(state.name,compiled[0],v)
    _save(state/'freeze.json',plan,durable=True)
    print('FROZEN',digest(plan),len(compiled),v['planning']['build_sha256'],flush=True)
    with coordinator(state,stage_logs=True) as process:
        previous=None
        issued=[]
        verified={}
        for case in compiled:
            rep=case['rep']
            if not case['supported']:
                print('UNSUPPORTED',case['slot'],case['reasons'],flush=True)
                continue
            # Only a new supported reset needs proof that the preceding drive is closed.
            # Keep unsupported slots in the ledger and never replay the previous drive.
            if previous is not None:
                dispatch_guard.verify_previous(state,plan,issued,*previous,case,verified)
            require(versions(program,experiment,module_profile)==v,'候选源或控制绑定有变动')
            site=cases.materialize(case,state)
            cases.reset_geometry(site,case)
            path,manifest=prepare(state,site,case,rep,v,module_receipt=module_receipt)
            event=dict(case_id=case['case_id'],slot=case['slot'],cid=case['cid'],
                       repeat=rep,run_id=manifest['request_id'])
            if previous is not None:
                dispatch_guard.recheck(state,plan,issued,case,verified)
            print('START',event,flush=True)
            with (state/'dispatch.jsonl').open('a') as file:
                print(json.dumps(event),file=file,flush=True)
                os.fsync(file.fileno())
            dispatched=time.monotonic_ns()
            try:
                result=drive(state,path,manifest,process,interactive=interactive)
            finally:
                _save(state/'sessions'/event['run_id']/'interval.json',
                      dict(start_ns=dispatched,end_ns=time.monotonic_ns()),durable=True)
            require(versions(program,experiment,module_profile)==v,'采集期间候选变化，隔离该次证据')
            require(frozen_inputs(acceptance)['inputs']==plan['inputs'],'S 或核验输入变化')
            print('END',event['slot'],result['status'],result['frames'],result['outcome'],
                  result['audit']['status'],result['audit']['gaps'][:2],flush=True)
            dispatch_guard.closed(result)
            issued.append(event)
            previous=(manifest,result)


def main():
    parser=argparse.ArgumentParser(description='独立新 S 环境，只能运行本地仿真。')
    parser.add_argument('--build',type=Path,required=True)
    parser.add_argument('--slots',type=int,nargs='+',required=True)
    parser.add_argument('--supplement',help='只运行显式登记的独立新增专项')
    parser.add_argument('--module-profile',help=argparse.SUPPRESS)
    parser.add_argument('--inside',type=Path)
    parser.add_argument('--acceptance',action='store_true')
    parser.add_argument('--development-control',type=Path)
    parser.add_argument('--interactive',action='store_true')
    args=parser.parse_args()
    require(not args.interactive or (not args.acceptance and len(args.slots)==1),
            '正式测量和多场景均禁止交互')
    profile=None
    if args.module_profile is not None or edited.selected(args.supplement):
        require(args.interactive and not args.acceptance and args.slots==[1]
                and 0 < len(args.module_profile or '') < 4096, '工程参数不得用于正式、批量或无来源任务')
        profile=json.loads(args.module_profile)
        require(edited.shape(profile)==args.supplement and args.module_profile==json.dumps(
                profile,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False),
                '工程配置摘要、键或编码无效')
        if not args.inside:
            from .editor_channel import require_parent
            require_parent()
    from .speed_exercise import PROFILES
    if str(args.supplement).startswith('P2-speed-'):
        require(args.supplement in PROFILES and not args.acceptance and not args.interactive and
                args.slots==[1], '速度插件仅允许独占工程条件，禁止正式、交互或多位置混采')
    build=args.build.resolve()
    if args.acceptance:
        require(args.development_control is None,'禁止工程构建进入正式批次')
        prefix=build/'control/install'
        binary=build/'sdk/adapters/simulation/p2_sim'
        source=build/'source'
        check_candidate(build,binary)
    else:
        require(args.development_control is not None,'工程诊断须指定 ROS 2 独立构建')
        prefix=args.development_control.resolve()
        binary=build/'adapters/simulation/p2_sim'
        source=ROOT
    require(binary.is_file() and (prefix/'local_setup.bash').is_file(),'缺少已构建的规划或控制接口')
    if args.inside:
        require(source.resolve()==ROOT.resolve(),'执行包与候选来源不一致')
        execute(args.inside.resolve(),binary,args.slots,args.acceptance,args.interactive,args.supplement,profile)
        return
    with (S/'runs/.p2-mvp.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        state=Path(tempfile.mkdtemp(prefix='p2-product-'+('batch-' if args.acceptance else 'probe-'),dir=S/'runs'))
        print('STATE',state,flush=True)
        for d in ('home','runtime','tmp','ros','runs','sessions'):
            (state/d).mkdir(mode=0o700)
        paths=[source/'adapters/simulation',source/'tools',source,PROJECT,S/'maps',S,S/'tools/tad_sim',
               S/'vendor/tad-python-sdk-1.0.0']
        env=dict(PATH='/usr/local/bin:/usr/bin:/bin',HOME=str(state/'home'),LANG='C.UTF-8',
                 XDG_RUNTIME_DIR=str(state/'runtime'),TMPDIR=str(state/'tmp'),P2_PROJECT=str(PROJECT),
                 ROS_LOG_DIR=str(state/'ros'),P2_CONTROL_PREFIX=str(prefix),ROS_LOCALHOST_ONLY='1',
                 PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=os.pathsep.join(map(str,paths)),
                 TADSIM=str(APP),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
        cmd=['unshare','--user','--map-root-user','--net','--ipc','--pid','--fork','--kill-child',
             '--mount-proc','bash','-ec','ip link set lo up; exec "$@"','P2',str(S/'venv/bin/python'),
             '-B','-u','-m','p2_product.runner','--build',str(build),'--inside',str(state),
             '--slots',*map(str,args.slots)]
        if args.supplement is not None:
            cmd.extend(['--supplement',args.supplement])
        if profile is not None:
            cmd.extend(['--module-profile',args.module_profile])
        if args.acceptance:
            cmd.append('--acceptance')
        else:
            env['P2_ENGINEERING']='1'
            cmd.extend(['--development-control',str(prefix)])
        if args.interactive:
            cmd.append('--interactive')
        with capture(state,args.acceptance,interactive=args.interactive), (state/'progress.log').open('xb') as log:
            process=subprocess.Popen(cmd,cwd=PROJECT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            for line in process.stdout:
                log.write(line)
                log.flush()
                print(line.decode(errors='replace'),end='',flush=True)
            raise SystemExit(process.wait())


if __name__=='__main__':
    main()
