"""Start an isolated, read-only S native desktop on the selected MVP evidence."""
import argparse
import fcntl
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time

from control import Control, Handler, DesktopServer
from desktop.launch import install_ego_catalog
from P2.adapters.simulation.runner import coordinator, URL, APP
from P2.adapters.simulation.scenarios import PROJECT, S, SITE, PLANNER, CONTROLLER
from .catalog import Catalog, check_route, require, read


class Review(Control):
    def recorded_run(self,ident):
        return self.catalog.get(ident)

    def config(self,bundle_id=None,include_roads=True):
        cfg = super().config(bundle_id,include_roads)
        cfg['p2_mvp'] = True
        return cfg

    def packet(self,token,stamp):
        data = super().get('/api/runs/'+token+'/frame', {'native':['1'],'sim_ms':[str(stamp)]})
        if not data.get('frame'):
            return data
        run = self.recorded_run(token)
        f = data['frame']
        p = f['p2']
        require(p['context']==run.manifest['p2_context'] and p['case_id']==run.manifest['condition']['case_id']
                and f['sim_ms']==data['sample_ms'], '帧上下文或时刻不符')
        reply = read(run.path/'route.json')['reply']
        check_route(run, reply)
        route = reply.get('route')
        require(bool(route) == p['gp']['ok'], 'GP 响应与当前帧的状态不符')
        if route:
            points = [[s['pose']['x'],s['pose']['y']] for s in route['samples']]
            data['layers']['gp'] = dict(points=points,observed=route['header']['stamp_ms'])
            data['native']['gp'] = self.replay_map(SITE).points(points)
        if f.get('jerk') is None and data['sample_ms']>0:
            prev = run.at(data['sample_ms']-run.manifest['step_ms'])
            if prev['frame'] and not prev['gaps'] and prev['frame']['p2']['context']==p['context']:
                f['jerk'] = (f['acceleration']-prev['frame']['acceleration'])*1000/run.manifest['step_ms']
        return data

    def get(self,path,query):
        if path=='/api/runs':
            return dict(runs=[x for _,x in self.catalog.rows(use_assessment=False) if x],error=self.play_error,readonly=True)
        if path=='/api/p2/report':
            kind = '工程探针 · 不计验收' if self.catalog.state.name.startswith('p2-probe-') else '阶段验收'
            return dict(title='P2 MVP · '+kind,runs=[r for r,_ in self.catalog.rows()])
        if path=='/api/p2/live':
            source = self.catalog.state/'active.json'
            token = read(source)['token'] if source.exists() else None
            if token:
                run = self.recorded_run(token)
                if run.status=='recording':
                    packet = self.packet(token,'latest')
                    if packet.get('frame') and read(source)['token']==token:
                        return dict(run=run.listing(),packet=packet)
            return dict(run=None,packet=None)
        if (m:=re.fullmatch(r'/api/runs/([0-9a-f]{32})/frame',path)) and query.get('native')==['1']:
            return self.packet(m[1],query['sim_ms'][0])
        if path=='/api/config' or re.fullmatch(r'/api/(v2/)?runs/[0-9a-f]{32}(/frame)?',path):
            return super().get(path,query)
        raise KeyError('只读复核入口不支持该操作')

    def browse(self,path,body):
        action = body.get('action')
        if path=='/api/scenes/initialize' and body=={}:
            # Only the ephemeral desktop receives map model and scene imports.
            install_ego_catalog(self.state/'desktop/userdata',self.state/'native-profile')
            return self.initialize_scenes(body)
        if path=='/api/v2/batches' and action=='list':
            return dict(batches=[],readonly=True)
        if path=='/api/v2/modules' and action=='list':
            return self.module_config(body)
        if path=='/api/v2/scenes' and action in (None,'read'):
            return self.scene_config(body)
        if path=='/api/v2/maps' and action in ('read','list'):
            return self.map_config(body)
        if path=='/api/scenes/geometry' and set(body)=={'id'}:
            return self.scene_geometry(body)
        raise ValueError('P2 实录只读。此入口不派发任务或修改录制。')


class BrowseHandler(Handler):
    def reply(self,code,obj):
        try:
            super().reply(code,obj)
        except (BrokenPipeError,ConnectionResetError):
            # The desktop may close while its last marker request is in flight.
            self.close_connection=True

    def log_message(self,fmt,*args):
        with (self.server.control.state/'review-http.log').open('a') as log:
            print(self.log_date_time_string(),fmt%args,file=log)

    def do_POST(self):
        try:
            length = int(self.headers.get('Content-Length','-1'))
            require(self.headers.get_content_type()=='application/json' and 0<length<=65536,'请求格式错误')
            body = json.loads(self.rfile.read(length))
            require(isinstance(body,dict),'请求格式错误')
            self.reply(200,self.server.control.browse(self.path,body))
        except (KeyError, ValueError, TypeError, OSError, RuntimeError, sqlite3.Error) as exc:
            self.reply(400,dict(error=str(exc)))


class ReadServer(DesktopServer):
    def service_actions(self):
        # There is no retention sweep or dispatch queue in a review session.
        pass


@contextmanager
def child(args,log):
    with log.open('xb') as f:
        p = subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
        try:
            yield p
        finally:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(timeout=5)


@contextmanager
def display(work, xvfb):
    if not xvfb:
        require(os.environ.get('DISPLAY'),'请在本机已登录的桌面运行 S/p2-review.sh')
        yield
        return
    xauth=work/'Xauthority'
    xauth.touch(mode=0o600)
    num=next(i for i in range(92,300) if not Path('/tmp/.X11-unix/X'+str(i)).exists())
    name=':'+str(num)
    os.environ.update(DISPLAY=name,XAUTHORITY=str(xauth))
    subprocess.run(['xauth','-f',str(xauth),'add',name,'.',secrets.token_hex(16)],check=True)
    with child([xvfb,name,'-screen','0','1920x1080x24','-nolisten','tcp','-auth',xauth], work/'display.log') as proc:
        for _ in range(100):
            if proc.poll() is not None:
                raise ValueError('隔离显示启动失败')
            if Path('/tmp/.X11-unix/X'+str(num)).exists():
                break
            time.sleep(.05)
        else:
            raise TimeoutError('等待隔离显示')
        yield


def review(args):
    work = args.inside
    require(os.getpid()==1 and os.geteuid()!=0 and work.resolve()==Path.home().parent and
            work.parent==S/'runs' and work.name.startswith('p2-review-'), '要求新建的隔离桌面')
    source = args.source.resolve(strict=True)
    require(source.parent==S/'runs' and re.fullmatch('p2-(mvp|probe)-[a-z0-9_]+',source.name),
            '请选择本机 P2 单独采集目录')
    catalog=Catalog(source)
    if args.verify!='live':
        # Verify once before the first simultaneous playlist and report requests.
        for _ in catalog.rows():
            pass
    shutil.copytree(source/'sites'/SITE,work/'sites'/SITE)
    with display(work,args.xvfb),coordinator(work),ReadServer(('127.0.0.1',8786),BrowseHandler) as server:
        profile=work/'native-profile'
        view=Review(S,work,profile/'data/scenario',URL)
        view.catalog=catalog
        server.control=view
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            user=work/'desktop/userdata'
            for owner in ('sys','data'):
                shutil.copytree(profile/owner/'scenario/Catalogs',user/owner/'scenario/Catalogs')
            install_ego_catalog(user,profile)
            cmd=[S/'venv/bin/python','-B',S/'tools/tad_sim/desktop/launch.py','--profile',profile]
            if args.verify:
                cmd.extend(['--debug-port','8791'])
            with child(cmd,work/'desktop.log') as process:
                if args.verify:
                    from P2.tests.native_review import verify
                    verify(work,catalog,process,args.verify)
                else:
                    raise SystemExit(process.wait())
        finally:
            server.shutdown()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path,help='S/runs/p2-mvp-… 或 p2-probe-…')
    parser.add_argument('--inside',type=Path)
    parser.add_argument('--verify',choices=['smoke','all','live'])
    parser.add_argument('--xvfb',type=Path)
    args=parser.parse_args()
    if args.inside:
        review(args)
        return
    require(not args.xvfb or args.verify,'虚拟屏只用于隔离核验')
    work=Path(tempfile.mkdtemp(prefix='p2-review-',dir=S/'runs'))
    print('REVIEW',work,flush=True)
    for name in ('home','tmp','ros','runtime'):
        (work/name).mkdir(mode=0o700)
    env=dict(PATH='/usr/local/bin:/usr/bin:/bin',HOME=str(work/'home'),LANG='C.UTF-8',TMPDIR=str(work/'tmp'),
             ROS_LOG_DIR=str(work/'ros'),XDG_RUNTIME_DIR=str(work/'runtime'),TADSIM=str(APP),
             PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',
             PYTHONPATH=os.pathsep.join(map(str,[PROJECT,S/'maps',S,S/'tools/tad_sim'])))
    if not args.xvfb:
        env.update(DISPLAY=os.environ.get('DISPLAY',''),
                   XAUTHORITY=os.environ.get('XAUTHORITY',str(Path.home()/'.Xauthority')))
    cmd=['unshare','--user','--map-current-user','--keep-caps','--net','--ipc','--pid','--fork',
         '--kill-child','--mount-proc','bash','-ec','ip link set lo up; exec "$@"','review',
         str(S/'venv/bin/python'),'-B','-u','-m','P2.tools.viewer',str(args.source.resolve()),'--inside',str(work)]
    if args.verify:
        cmd.extend(['--verify',args.verify])
    if args.xvfb:
        cmd.extend(['--xvfb',str(args.xvfb.resolve())])
    with (S/'runs/.p2-performance.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('正式性能采集中，请在结束后进行桌面点验')
        raise SystemExit(subprocess.call(cmd,env=env,cwd=PROJECT))


if __name__=='__main__':
    main()
