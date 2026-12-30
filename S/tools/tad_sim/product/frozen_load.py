"""Read back an installed P1/C1 pair. This endpoint never calls a simulator action."""
from contextlib import closing
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import time
from uuid import uuid4
from xml.etree import ElementTree as ET

from ego_config import encode, scene_key
from module_binding import bind, digest
from release_store import digest_file

from .contract import ensure, token
from .editor_binding import saved_scene
from .frozen_receipt import (DOMAIN, LOCK, NAMES, S, VERSIONS, confirm, exclusive,
                             installations, private, record)


def validate(body):
    ensure(isinstance(body,dict) and set(body)=={'request_id','scene_id','ego','revision'}
           and token(body['request_id']) and body['ego']=='Ego_001'
           and all(type(body[k]) is int and body[k]>0 for k in ('scene_id','revision')),
           '仅接受本车已保存的场景和修订')


def claim(requests, request_id):
    ensure(isinstance(requests,set) and token(request_id) and request_id not in requests,
           '入口未开放或请求已处理，拒绝重复加载')
    requests.add(request_id)


def snapshot(service, body):
    scene, ego, revision = body['scene_id'],body['ego'],body['revision']
    source = saved_scene(service.egos,scene)
    ensure(ego in source['groups'], '原场景未登记本车')
    capture = service.scenes.capture(scene,preview=True)
    site = service.city.bundle
    ensure(capture.name==source['name'] and digest_file(capture.scenario_path)==source['sha256']
           and digest_file(capture.map_path)==site.xodr_sha256
           and digest_file(site.effective_path)==site.map_sha256,
           '独立加载只接受当前工作台已核实的原生城区地图')
    entries = ET.parse(capture.scenario_path).findall('planner/egolist/egoinfo')
    route, = (e.find('route') for e in entries if e.find('ego').get('group')==ego)
    ensure(route is not None and route.get('end'), '缺少已保存的本车路线终点')
    goal = [float(v) for v in route.get('end').split(',')[:2]]
    current = service.scene_config(dict(scene_id=scene,ego=ego))
    config = current['config']
    ensure(current['revision']==revision and not current['blockers'] and config['selected']==VERSIONS,
           '原车修订、原包或兼容性检查不符')
    with closing(sqlite3.connect(service.egos.path.as_uri()+'?mode=ro',uri=True)) as db:
        row = db.execute('SELECT rev,value FROM configs WHERE k=?',(scene_key(scene,ego),)).fetchone()
    ensure(row==(revision,encode(config)), '原车保存记录缺失或已变化')
    binding = bind(service,scene,revision)
    installed = installations(service.state)
    for role,version in VERSIONS.items():
        entry = config['versions'][version]
        ensure(entry['identity']==binding[role]['identity']==installed[role] and
               encode(entry['values'])==encode(binding[role]['values']), '安装身份或保存参数已变化')
    ensure(binding['observation']['mode']!='real' and not binding['weather']['effects']['algorithm'],
           '独立参数核验不连接实车或天气发布通道')
    check = service.check_navigation(dict(scene_id=scene,ego=ego,goal_wgs84=goal))
    issues = check['issues']
    multi = len(source['groups'])>1
    ensure(check['scene_id']==scene and check['summary']['ego']==ego and
           check['revision']==revision and check['summary']['selected']==VERSIONS and
           ((multi and len(issues)==1 and issues[0]['target']=='scene'
             and 'T100 · Ego_001' in issues[0]['error'] and not check.get('checked_digest')) or
            (not multi and not issues and check.get('checked_digest'))),
           '发车检查有未核清的配置或场景问题')
    reference = dict(scene_id=scene,ego=ego,revision=revision,config_sha256=digest(config),
                     scene_name=capture.name,scene_sha256=source['sha256'],groups=source['groups'],
                     capture_sha256=capture.digest,map_sha256=site.map_sha256,
                     vehicle_sha256=digest_file(S/'vehicle/t100.yaml'))
    return dict(reference=reference,binding=binding,config=config,issues=issues,
                map_file=str(site.effective_path.resolve(strict=True)))


def environment(work, run, fd):
    # No renderer-provided command, parameter, path, driver or ROS setup is accepted.
    return dict(PATH='/usr/bin:/bin',HOME=str(work/'home'),TMPDIR=str(run/'tmp'),
                LANG='C.UTF-8',ROS_DOMAIN_ID=DOMAIN,ROS_LOCALHOST_ONLY='1',
                ROS_LOG_DIR=str(run/'roslog'),PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',
                OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',S_LOCK_FD=str(fd),
                PYTHONPATH=os.pathsep.join(map(str,[S,S/'tools/tad_sim'])))


def execute(run, fd):
    for name in ('tmp','roslog','glog'):
        (run/name).mkdir(mode=0o700)
    cmd = ['/usr/bin/unshare','--user','--map-current-user','--keep-caps','--net','--ipc',
           '--pid','--fork','--kill-child','--mount-proc','/bin/bash','-ec',
           '/usr/bin/ip link set lo up; source /opt/ros/humble/setup.bash; exec "$@"',
           'original-load',str(S/'venv/bin/python'),'-B','-s','-m','product.frozen_worker']
    with (run/'worker.log').open('xb') as log:
        worker = subprocess.Popen(cmd,cwd=run,env=environment(run.parent.parent,run,fd),
                                  pass_fds=(fd,),stdout=log,stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL,start_new_session=True)
        try:
            code = worker.wait(timeout=70)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('原包加载或回收超时，未确认参数实收') from exc
        finally:
            if worker.poll() is None:
                # unshare --kill-child tears down the isolated PID namespace even on timeout.
                try:
                    os.killpg(worker.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
                worker.wait(timeout=5)
    ensure(code==0,'独立加载失败或进程未完全回收，详见本次 worker.log')


def load(service,body):
    validate(body)
    ensure(getattr(service,'reload_requests',None) is not None, '当前工作台未开放独立参数核验')
    work = service.state
    parent = private(work)
    ensure(not service.historical and not service.actions.supported
           and not service.sessions and not service.active_token and service.root==S and
           service.modules.store==work/'modules' and service.egos.path==work/'ego-config.sqlite'
           and service.scenes.userdata==work/'desktop/userdata', '需要没有运行通道的私有 S 编辑工作台')
    with LOCK.open('rb') as lock:
        exclusive(lock.fileno())
        with service.lock:
            claim(service.reload_requests,body['request_id'])
            base = work/'original-load'
            base.mkdir(mode=0o700,exist_ok=True)
            ensure(base.resolve(strict=True)==base and not base.stat().st_mode & 0o077, '回执目录不可信')
            run = base/uuid4().hex
            run.mkdir(mode=0o700)
            try:
                original = snapshot(service,body)
                selection = service.modules.selected()
                request = dict(**original,request_id=body['request_id'],token=run.name,parent=parent,
                               epoch=time.time_ns()//1000,log_root=str(run/'glog'))
                record(run/'request.json',request)
                execute(run,lock.fileno())
                exclusive(lock.fileno())
                ensure(private(work)==parent and encode(snapshot(service,body))==encode(original)
                       and not service.active_token and not service.sessions and
                       service.modules.selected()==selection,'原场景、配置、进程环境或调度已变化')
                result = confirm(run,request)
                record(run/'confirmed.json',result)
                return result
            except Exception as exc:
                record(run/'failed.json',dict(request=body,error=str(exc),token=run.name))
                raise ValueError(f'原包实收未通过 · {run.name} · {exc}') from exc
