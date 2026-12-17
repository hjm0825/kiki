"""Latest SDK sample for a live desktop, with optional persistent or session replay."""
from collections import deque
from pathlib import Path

from history import RunArchive, _save


def recording_policy(body):
    mode = body.get('mode')
    if mode not in ('manual','platform_check','batch','baseline','pilot','formal'):
        raise ValueError('未知运行模式')
    required = mode != 'manual'
    policy = body.get('recording','locked' if required else 'auto')
    if policy not in ('auto','locked','off'):
        raise ValueError('录制策略无效')
    if required and policy!='locked':
        raise ValueError('平台检查、批量及基线必须录制并锁定')
    return policy


def persistent_recording(manifest):
    if manifest.keys() & {'binding','mode','recording','batch_id','baseline'}:
        binding = manifest.get('binding')
        if not isinstance(binding,dict) or not all(binding.get(k) for k in ('planning','control')):
            raise ValueError('新版录制缺少主车模块绑定')
        expected = recording_policy(manifest)!='off'
        if 'recording' not in manifest or manifest.get('record') is not expected:
            raise ValueError('录制策略与落盘开关不一致')
    return manifest.get('record') is True


class LiveSession:
    def __init__(self, state, manifest):
        self.run_id = manifest['request_id']
        self.session = Path(state) / 'sessions' / self.run_id
        self.latest = self.session / 'latest.json'
        self.trail = deque(maxlen=1024)
        self.count = 0
        self.packet = None
        self.interventions = []
        self.archive = None
        persistent = persistent_recording(manifest)
        root = Path(state) / 'runs' if persistent else self.session / 'work'
        self.path = root / self.run_id
        if persistent or (manifest.get('baseline_id') and 'binding' not in manifest):
            self.archive = RunArchive(root, manifest, self.run_id)
        else:
            self.path.mkdir(parents=True)
        self.report('recording', {})

    def report(self, status, outcome):
        _save(self.latest, dict(status=status, outcome=outcome, count=self.count, packet=self.packet,
                                interventions=self.interventions))

    def event(self, *args):
        ms, _, action, data = args
        if (action in ('navigation','tuning','manual_unprocessed')
                or action=='manual_request' and data.keys() & {'undo','trigger','event_edit'}
                or action in ('barrier','script_actor','perception') and data.get('origin')=='manual'):
            self.interventions.append(dict(ms=ms, action=action, data=data))
        if self.archive:
            self.archive.event(*args)

    def append(self, frame):
        if self.archive:
            self.archive.append(frame)
        if 'wire' in frame:
            frame = {k:v for k,v in frame.items() if k not in ('wire','native_messages')}
        xy = (frame['x'], frame['y'])
        if not self.trail or self.trail[-1] != xy:
            self.trail.append(xy)
        self.count += 1
        self.packet = dict(status='ok', sample_ms=frame['sim_ms'], frame=frame, actual_path=list(self.trail),
                           plan_status=frame.get('plan_status'), plan_ms=frame.get('plan_ms'))
        self.report('recording', {})

    def finish(self, outcome):
        if self.archive:
            self.archive.finish(outcome)
        self.report('complete', outcome)

    def interrupt(self, reason):
        if self.archive:
            self.archive.interrupt(reason)
        self.report('interrupted', dict(reason=reason))
