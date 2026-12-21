"""TAD control registration owning exactly one ROS tracker for this run."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess

from txsim_module import SimModule, SimModuleService
from module_binding import sdk_receipt
from adapter.launch_parameters import configure
from adapter.process_evidence import evidence


class ControlModule(SimModule):
    def __init__(self, name, state):
        self.name, self.state = name, state
        self.child = self.log = None
        self.handshake = None
        self.recorded = False

    def on_init(self, helper):
        pass

    def on_reset(self, helper):
        self.close()
        self.recorded = False
        scene = Path(helper.scenario_file_path())
        request = json.loads(scene.with_suffix('.t100.json').read_text())
        sdk_receipt(self.state, request, self.name, 'control')
        self.binding = request.get('binding')
        self.token = request['request_id']
        session = self.state/'sessions'/request['request_id']
        self.handshake = session/'control-start.json'
        from live_session import persistent_recording
        self.work_root = self.state/'runs' if persistent_recording(request) else session/'work'

    def on_step(self, helper):
        if self.child:
            if self.child.poll() is not None:
                from history import _save
                _save(self.directory/'control-exit.json',
                      dict(registration=self.name,exit_code=self.child.returncode,
                           sdk_ms=helper.timestamp()),durable=True)
                raise RuntimeError('所选控制模块提前退出')
            if not self.recorded and not self.binding:
                prefix = self.state/'modules'/self.name/'install'
                nodes = evidence(self.child.pid, prefix)
                loaded = any(path.startswith(str(prefix) + '/') and 'typesupport' in path
                             for node in nodes for path in node['libraries'])
                if loaded:
                    (self.directory/'control-processes.json').write_text(json.dumps(nodes, ensure_ascii=False))
                    self.recorded = True
            return
        if not self.handshake.is_file():
            return
        context = json.loads(self.handshake.read_text())
        if context['run_id'] != self.token:
            raise ValueError('控制启动请求与重置会话不一致')
        directory = self.work_root/context['run_id']
        self.directory = directory
        env = dict(os.environ, ROS_DOMAIN_ID=str(context['domain']), ROS_LOCALHOST_ONLY='1',
                   ROS_LOG_DIR=str(directory/'roslog'), LD_LIBRARY_PATH=os.environ['T100_ROS_LIBRARY_PATH'])
        self.log = (directory/'native-control.log').open('a')
        command = ['ros2','launch', self.name.lower(),'control.launch.py',
                   'task_id:='+context['run_id'],'scene_epoch:='+str(context['epoch'])]
        command = configure(command, directory, 'control', self.binding)
        self.child = subprocess.Popen(command, env=env, stdout=self.log, stderr=subprocess.STDOUT,
                                      stdin=subprocess.DEVNULL, start_new_session=True)
        (directory/'control-registration.json').write_text(json.dumps(dict(
            registration=self.name, pid=self.child.pid, command=command,
            prefix=str(self.state/'modules'/self.name/'install'))))

    def close(self):
        if self.child:
            for sig,timeout in [(signal.SIGINT,5),(signal.SIGTERM,2),(signal.SIGKILL,1)]:
                try:
                    os.killpg(self.child.pid, sig)
                    self.child.wait(timeout=timeout)
                    break
                except ProcessLookupError:
                    break
                except subprocess.TimeoutExpired:
                    continue
            self.child = None
        if self.log:
            self.log.close()
            self.log = None

    def on_stop(self, helper):
        self.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--ip_addr_port',default='')
    args = parser.parse_args()
    name = os.environ['T100_MODULE_NAME']
    module = ControlModule(name,Path(os.environ['T100_STATE']))
    try:
        SimModuleService().serve('Ego_001-'+name,module,args.ip_addr_port)
    finally:
        module.close()
