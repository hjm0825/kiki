"""Latest SDK sample for a live desktop, with optional persistent or session replay."""
from collections import deque
import hashlib
import json
from pathlib import Path

from history import RunArchive, _save
import view_messages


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
        self.view_inputs = {}
        self.interventions = []
        self.archive = None
        self.ordered_display = False
        self.constraints = None
        persistent = persistent_recording(manifest)
        if manifest.get('binding'):
            from decision_status import Constraints
            self.constraints = Constraints(manifest)
        root = Path(state) / 'runs' if persistent else self.session / 'work'
        self.path = root / self.run_id
        if persistent or (manifest.get('baseline_id') and 'binding' not in manifest):
            if manifest.get('mode')=='formal':
                from formal_writer import FormalArchive
                self.archive = FormalArchive(root,manifest,self.run_id,latest=self.latest)
                self.ordered_display = True
            else:
                self.archive = RunArchive(root, manifest, self.run_id)
        else:
            self.path.mkdir(parents=True)
        self.report('recording', {})

    def _report(self, status, outcome):
        return dict(status=status, outcome=outcome, count=self.count, packet=self.packet,
                    interventions=self.interventions)

    def report(self, status, outcome):
        if not self.ordered_display or status=='recording':
            _save(self.latest, self._report(status,outcome))
            return
        # 写线程已退出。只发布它真正写完的最后一帧，队尾失败时不能显示生产者进度。
        writer=self.archive.writer
        if writer.thread.is_alive():
            raise RuntimeError('实况仍在发布，禁止写入终态')
        n=writer.stats['live_frames']
        if n:
            raw=self.latest.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=writer.stats['live_last_sha256']:
                raise ValueError('最终实况与已提交快照不符')
            saved=json.loads(raw)
            if (saved.get('status')!='recording' or saved['packet']['sample_ms']!=
                    (n-1)*self.archive.manifest['step_ms']):
                raise ValueError('最后实况帧号或时刻不符')
        else:
            saved=dict(count=0,packet=None,interventions=[])
        if saved['count']!=n or (status=='complete' and (not n or n!=self.count)):
            raise ValueError('结束时实况计数不一致')
        _save(self.latest, dict(saved,status=status,outcome=outcome))

    def _on_failure(self, exc):
        try:
            self.report('interrupted',dict(reason=str(exc)))
        except Exception as cleanup:
            raise exc from cleanup

    def event(self, *args):
        ms, _, action, data = args
        if (action in ('navigation','tuning','manual_unprocessed')
                or action=='manual_request' and data.keys() & {'undo','trigger','event_edit'}
                or action in ('barrier','script_actor','perception','weather') and data.get('origin')=='manual'):
            self.interventions.append(dict(ms=ms, action=action, data=data))
        if self.archive:
            self.archive.event(*args)

    def append(self, frame):
        if self.constraints and 'outputs' in frame and 'navigation' in frame:
            frame['constraints'] = self.constraints.update(frame)
        original = frame
        if self.archive and not self.ordered_display:
            self.archive.append(frame)
        self.view_inputs = view_messages.latest(self.view_inputs,frame)
        if 'wire' in frame:
            frame = {k:v for k,v in frame.items() if k not in ('wire','native_messages')}
        xy = (frame['x'], frame['y'])
        if not self.trail or self.trail[-1] != xy:
            self.trail.append(xy)
        self.count += 1
        self.packet = dict(status='ok', sample_ms=frame['sim_ms'], frame=frame, actual_path=list(self.trail),
                           plan_status=frame.get('plan_status'), plan_ms=frame.get('plan_ms'))
        self.packet['view_inputs'] = dict(self.view_inputs)
        if self.view_inputs.get('previous') is frame.get('observation'):
            self.packet['view_inputs'].pop('previous',None)
        if self.ordered_display:
            self.archive.append(original,display=self._report('recording',{}))
        else:
            self.report('recording', {})

    def finish(self, outcome):
        if self.archive:
            try:
                self.archive.finish(outcome)
            except Exception as exc:
                self._on_failure(exc)
                raise
        self.report('complete', outcome)

    def interrupt(self, reason):
        if self.archive:
            try:
                self.archive.interrupt(reason)
            except Exception as exc:
                if self.ordered_display:
                    self._on_failure(exc)
                raise
        self.report('interrupted', dict(reason=reason))
