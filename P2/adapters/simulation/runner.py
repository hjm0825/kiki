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
from pilot_yard import generate
from profile import configure
from release_store import digest_file
from .dispatch import MeasuredDiagnostics
from site_map import SiteMap
from P2.adapters.control.frozen import load
from .candidate import check as check_candidate
from .scenarios import (S,PROJECT,PLANNER,CONTROLLER,SPEC,SITE,NAMES,STEP,
                        scenario,vehicle,xyz,context,digest)

APP=S/'vendor/tadsim-1.0.0/opt/tadsim/resources/app'
URL='http://127.0.0.1:8302'
HERE=Path(__file__).resolve().parent


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def versions(program):
    build=program.parents[3]
    release=check_candidate(build,program)
    files=release['sources']
    identity=dict(version='P2.0.0-MVP',registration=PLANNER,role='planning',frozen=False,
                  source_sha256=digest(files),build_sha256=digest_file(program),
                  interface='p2-simulation-v3')
    return dict(planning=identity,control=load(vehicle())[2],sources=files,
                build_record=digest(release),compiler=release['compiler'],cmake=release['cmake'],
                interfaces_sha256=digest(release['interfaces']))


def prepare(state,site,case,rep,v):
    token=uuid.uuid4().hex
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
    obj={key:dict(kind=key,pose=points[k]) for key,k in (('start','A'),('goal','B'))}
    doc,traffic=scene_documents(site,name,obj,t_path.name)
    doc.write(path,encoding='utf-8',xml_declaration=True)
    traffic.write(t_path,encoding='utf-8',xml_declaration=True)
    _save(stage/'revision.json',dict(condition=digest(case),map=SITE,seed=case['seed']))
    meta=dict(case_id=name,label=case['label'],repeat=rep)
    from P2.tools.capture import ENGINE_FILES
    snap=dict(native_engines={k:digest_file(APP/'service'/k) for k in ENGINE_FILES},p2_mvp=meta,scene_name=name+' '+case['label'],bundle_id=SITE,ego_geometry=expected(SPEC),
              start_pose=points['A'],goal_pose=points['B'],waypoints=[],start_speed=0.,step_ms=STEP,
              scene_objects=[],traffic_events=[],traffic_random_seed=case['seed'],
              native_scene_digest=digest_file(path),scene_digest=digest_file(stage/'revision.json'),
              simulation_release=json.loads((S/'release.json').read_text())['id'],**site.snapshot_fields)
    binding=dict(ego='Ego_001',planning=dict(identity=v['planning']),control=dict(identity=v['control']),
                 observation=case['sensor'],weather=dict(weather_defaults(),override_file=True))
    manifest=dict(request_id=token,mode='formal',record=True,recording='locked',step_ms=STEP,
                  plan_valid_ms=100,condition=case,snapshot=snap,binding=binding,scheme_id=1,
                  scheme_name='P2.0.0-MVP + C1.0.0',version=dict(v['planning'],id=PLANNER),
                  control=dict(v['control'],id=CONTROLLER),p2_context=context(token,case,v['planning']['build_sha256']))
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


def drive(state,path,manifest,process):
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
            resets[role]=r
        require(resets['planning']['pid']!=resets['control']['pid'],'控制进程未独立')
        ready=json.loads((session/'service-ready.json').read_bytes())
        require(ready['ready'] is True and ready['wire_version']==3 and ready['domain']==156
                and ready['token']==token and ready['pid']==resets['planning']['pid']
                and ready['start_ns']<=ready['end_ns']<=time.monotonic_ns(),'服务发现记录不符')
        _save(folder/'sdk-members.json',resets,durable=True)
        _save(state/'active.json',dict(token=token))
        diagnostics.before_resume()
        play_command(URL,'resume',{},manifest['condition']['timeout_ms']/1000+90)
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


def execute(state,program,keys,reps):
    require(len(keys)==len(set(keys)),'同一工程探针的场景不能重复，请分批保留新版本')
    require(socket.if_nameindex()==[(1,'lo')] and os.getpid()==1,'只允许隔离的本机网络与进程空间')
    os.environ['P2_EXECUTABLE']=str(program)
    site=SiteMap.publish(state,generate())
    require(site.bundle.identity==SITE,'综合测试场版本不符')
    v=versions(program)
    cases=[scenario(site,k) for k in keys]
    from P2.tools.capture import frozen_inputs
    plan=dict(versions=v,site=SITE,cases=cases,repetitions=reps,step_ms=STEP,vehicle=vehicle(),
              **frozen_inputs(reps==3))
    _save(state/'freeze.json',plan,durable=True)
    with coordinator(state,stage_logs=True) as process:
        for case in cases:
            for rep in range(1,reps+1):
                require(versions(program)==v,'运行期间候选版本变化')
                path,manifest=prepare(state,site,case,rep,v)
                event=dict(case_id=case['case_id'],repeat=rep,run_id=manifest['request_id'])
                print('START',event,flush=True)
                with (state/'dispatch.jsonl').open('a') as file:
                    print(json.dumps(event),file=file,flush=True)
                    os.fsync(file.fileno())
                dispatched=time.monotonic_ns()
                try:
                    result=drive(state,path,manifest,process)
                finally:
                    _save(state/'sessions'/event['run_id']/'interval.json',
                          dict(start_ns=dispatched,end_ns=time.monotonic_ns()),durable=True)
                require(versions(program)==v,'采集期间候选版本变化，隔离该次证据')
                require(frozen_inputs(reps==3)['inputs']==plan['inputs'],'S 或验收输入已修改')
                print('END',event,result['status'],result['frames'],result['outcome'],
                      result['audit']['status'],result['audit']['gaps'][:2],flush=True)
                require(result['status']=='complete' and result['audit']['status']=='verified',
                        '未完整录制，保留缺证并停派')
                require(not result['outcome']['collision'] and result['outcome']['reason'] not in
                        ('road_boundary','motion_without_grant','safety_clearance','sweep_unproven','speed_limit'),'安全异常，停派')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--build',type=Path,required=True)
    parser.add_argument('--cases',choices=NAMES,nargs='+',default=['M01'])
    parser.add_argument('--inside',type=Path)
    parser.add_argument('--acceptance',action='store_true')
    args=parser.parse_args()
    keys=list(NAMES) if args.acceptance else args.cases
    reps=3 if args.acceptance else 1
    build=args.build.resolve()
    prefix=build/'control/install'
    binary=build/'sdk/adapters/simulation/p2_sim'
    require(binary.is_file() and (prefix/'local_setup.bash').is_file(),'缺少已构建的规划或控制接口')
    if args.inside:
        execute(args.inside,binary,keys,reps)
        return
    with (S/'runs/.p2-mvp.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        state=Path(tempfile.mkdtemp(prefix='p2-mvp-' if args.acceptance else 'p2-probe-',dir=S/'runs'))
        print('STATE',state,flush=True)
        for d in ('home','runtime','tmp','ros','runs','sessions'):
            (state/d).mkdir(mode=0o700)
        env=dict(PATH='/usr/local/bin:/usr/bin:/bin',HOME=str(state/'home'),LANG='C.UTF-8',
                 XDG_RUNTIME_DIR=str(state/'runtime'),TMPDIR=str(state/'tmp'),
                 ROS_LOG_DIR=str(state/'ros'),P2_CONTROL_PREFIX=str(prefix),ROS_LOCALHOST_ONLY='1',
                 PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=os.pathsep.join(map(str,[PROJECT,S/'maps',S,S/'tools/tad_sim'])),
                 TADSIM=str(APP),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
        cmd=['unshare','--user','--map-root-user','--net','--ipc','--pid','--fork','--kill-child',
             '--mount-proc','bash','-ec','ip link set lo up; exec "$@"','P2',str(S/'venv/bin/python'),
             '-B','-u','-m','P2.adapters.simulation.runner','--build',str(build),'--inside',str(state),'--cases',*keys]
        if args.acceptance:
            cmd.append('--acceptance')
        from P2.tools.capture import capture
        with capture(state,args.acceptance), (state/'progress.log').open('xb') as log:
            process=subprocess.Popen(cmd,cwd=PROJECT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            for line in process.stdout:
                log.write(line)
                log.flush()
                print(line.decode(errors='replace'),end='',flush=True)
            raise SystemExit(process.wait())


if __name__=='__main__':
    main()
