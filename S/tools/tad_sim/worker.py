"""Process boundary between the TAD module SDK and a selected ROS build."""

import json
import socket
import subprocess
import sys
import traceback
from pathlib import Path


class PlanningWorker:
    def __init__(self, environment, options):
        self.socket, child = socket.socketpair()
        self.socket.settimeout(60)
        self.stream = self.socket.makefile('rwb')
        try:
            self.child = subprocess.Popen([sys.executable, __file__, str(child.fileno())],
                                          pass_fds=(child.fileno(),), env=environment)
        finally:
            child.close()
        try:
            self.request(options)
        except BaseException:
            self.close()
            raise

    def request(self, message):
        self.stream.write(json.dumps(message, allow_nan=False).encode() + b'\n')
        self.stream.flush()
        line = self.stream.readline()
        if not line:
            raise RuntimeError('ROS 规划进程已退出')
        result = json.loads(line)
        if 'error' in result:
            raise RuntimeError(result['error'])
        return result['result']

    def close(self):
        self.stream.close()
        self.socket.close()
        try:
            self.child.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.child.terminate()
            self.child.wait(timeout=10)


def serve(fd):
    from adapter.tad_ros_runtime import TadRosRuntime

    runtime = None
    with socket.socket(fileno=fd) as connection, connection.makefile('rwb') as stream:
        try:
            for line in stream:
                req = json.loads(line)
                if runtime is None:
                    runtime = TadRosRuntime(**req)
                    result = True
                else:
                    result = runtime.step(req['sim_ms'], req['traffic'], req.get('manual',[]),
                                          req.get('navigation',[]),req.get('patch'),req.get('tuning',[]),
                                          req.get('native_weather'))
                stream.write(json.dumps({'result': result}, allow_nan=False).encode() + b'\n')
                stream.flush()
        except Exception as exc:
            (Path(req['run_dir']) if runtime is None else runtime.run_dir).joinpath(
                'worker-error.log').write_text(traceback.format_exc())
            stream.write(json.dumps({'error': str(exc)}).encode() + b'\n')
            stream.flush()
        finally:
            if runtime:
                runtime.close()


if __name__ == '__main__':
    serve(int(sys.argv[1]))
