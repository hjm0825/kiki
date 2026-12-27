"""普通手动场景的导航消息边界。未启动 SDK、ROS 或正式干预。"""
import ast
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace as NS

from adapter.traffic_permits import wire
from control import Control,Session
from formal import PLAN,approved,digest,require
from probes.isolated import ROOT
from release_store import digest_file
from world_actions import Inbox

CPP = ROOT/'runs/tad-sim/modules/P1_Planning/source/src/move_base/src/move_base.cpp'
ADAPTER = ROOT/'adapter/tad_ros_runtime.py'
HARNESS = Path(__file__).with_name('formal_nav_callbacks.cpp')


def compile_callbacks(folder):
    text = CPP.read_text()
    pieces = []
    for name in ('pause_cb','uipause_cb','uicontinue_cb'):
        prefix = 'void MoveBase::'+name+'('
        require(text.count(prefix)==1,'回调入口不唯一')
        start = text.index(prefix)
        pieces.append(text[start:text.index('\n}',start)+2])
    (folder/'callbacks.inc').write_text('\n'.join(pieces))
    exe = folder/'callbacks'
    subprocess.run(['g++','-std=c++17','-I',str(folder),str(HARNESS),'-o',str(exe)],check=True)
    return exe


def receive(exe,signals):
    raw = ''.join(f"{op} {p['x']} {p['y']} {p['z']}\n" for op,p in signals)
    out = subprocess.run([str(exe)],input=raw,capture_output=True,text=True,check=True).stdout.splitlines()
    require(len(out)==len(signals) and all(len(s)==3 and set(s)<={'0','1'} for s in out),'暂停回调输出')
    return out


def method():
    cls, = [n for n in ast.parse(ADAPTER.read_bytes()).body if isinstance(n,ast.ClassDef) and n.name=='TadRosRuntime']
    fn, = [n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_navigation']
    env = dict(wire=wire)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(ADAPTER),'exec'),env)
    return env[fn.name]


class SessionProbe:
    def __init__(self,directory):
        ctl = self.ctl = Control.__new__(Control)
        ctl.lock = threading.RLock()
        token = ctl.active_token = '1'*32
        self.job = Session(token,directory,phase='running',binding={'test':True})
        ctl.sessions = {token:self.job}
        self.queue = Inbox(directory,9)
        self.signals = []
        def capture(raw,topic):
            require(topic in ('/ui/pause','/ui/continue'),'导航话题')
            self.signals.append((topic[4],raw['point']))
        self.node = NS(task='A',epoch=9,sim_ms=500,nav_request=None,_signal=capture)
        self.nav = method()
        def latest(job):
            frame = dict(world=dict(token=token,epoch=9,ms=self.node.sim_ms),
                         navigation=dict(task=self.node.task,active=True))
            return dict(status='recording',packet=dict(frame=frame,sample_ms=self.node.sim_ms))
        ctl.latest = latest

    def send(self,key,op,task='A',epoch=9):
        return self.ctl.world_action(self.job.token,dict(navigation=op,request_id=key,task=task,scene_epoch=epoch))

    def step(self,active=True):
        self.node.sim_ms += 50
        return self.nav(self.node,self.queue.poll(),active)


def scenario(folder):
    s = SessionProbe(folder)
    rejected = {}
    def reject(key,*args):
        try:
            s.send(key,*args)
        except ValueError as exc:
            rejected[key] = str(exc)
        else:
            raise ValueError('接收了失效或未支持的操作 '+key)
    s.job.manifest['formal'] = True
    reject('formal','pause')
    del s.job.manifest['formal']
    reject('old','pause','old')
    reject('epoch','pause','A',8)
    reject('cancel','cancel')
    reject('reset','reset')
    require(not s.queue.poll(),'拒绝操作进入队列')
    trace = []
    def step(active=True):
        rows = s.step(active)
        trace.extend(rows)
        return [r['sent_ms'] is not None for r in rows]
    s.send('early','continue')
    require(step()==[False],'未暂停就继续')
    s.send('one','pause')
    s.send('same_step','continue')
    require(step()==[True,False],'同一步下发多个操作')
    reply = s.send('go','continue')
    require(step()==[True],'继续未发送')
    s.send('two','pause')
    require(step()==[True],'二次暂停')
    require(reply==s.send('go','continue') and step()==[],'重试触发重复入队')
    reject('go','pause')
    s.send('other_id','continue')
    require(step()==[True],'新请求未送达')
    s.send('late','pause')
    s.node.task = 'B'
    require(step()==[False],'切换后仍发送旧任务操作')
    s.send('inactive','pause','B')
    require(step(False)==[False],'非活动状态仍下发')
    require([op for op,_ in s.signals]==list('pcpc'),'实际下发顺序')
    return dict(rejected=rejected,trace=trace,signals=s.signals)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    rows,_,_,_ = approved(closed/'S/runs/tad-sim')
    with TemporaryDirectory() as temp:
        d = Path(temp)
        result = scenario(d)
        exe = compile_callbacks(d)
        calls = result['signals']
        plain = receive(exe,calls)
        # 在回调边界重放第一次 continue 的点。未让请求重新进入队列。
        replay = receive(exe,calls[:3]+[calls[1]])
        toggle = ('b',calls[0][1])
        stacked = receive(exe,[toggle]+calls[:2]+[toggle])
        require(plain==replay==['011','000','011','000'] and stacked==['101','111','101','000'],
                '复合暂停或重复点处理变化')
    records = []
    for i,row in enumerate(rows):
        p = row['params']
        if row['clause']=='Q27.7' or (row['clause']=='Q27.9' and p['invalid'] in ('旧确认回执','任务已变化')):
            records.append(dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],clause=row['clause'],
                candidate=p.get('choice',p.get('invalid')),displaced=p.get('displaced'),fault_injected=False))
    require(len(records)==8,'场景范围')
    files = [CPP,ADAPTER,HARNESS,ROOT/'adapter/traffic_permits.py',
             ROOT/'tools/tad_sim/control.py',ROOT/'tools/tad_sim/world_actions.py']
    return dict(plan=PLAN,source=closed.name,formal_executed=0,records=records,session=result,
        files={str(f.relative_to(ROOT)):digest_file(f) for f in files},
        callbacks=dict(bits=['bs_pause','locate_pause','ispause'],plain=plain,replayed_point=replay,stacked=stacked),
        scope='普通手动导航和回调对照。未执行接管、移位或真实旧回执注入。')


if __name__=='__main__':
    import sys
    print(json.dumps(check(Path(sys.argv[1]).resolve()),indent=2,ensure_ascii=False))
