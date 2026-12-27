"""正式录制的有界单写线程。仍由 RunArchive/Diagnostics 逐块落盘再提交索引。"""
from collections import deque
import hashlib
import json
import threading
import time
import weakref

from evidence_blocks import Diagnostics, encode
from history import RunArchive

SDK_LIMITS = (512, 256 * 1024**2)
DIAG_LIMITS = (2048, 32 * 1024**2)
VERSION = 'ordered-full-v1'
LIVE = 'ordered-display-v1'
MANIFEST_TIMEOUT = 60


def _publish(path,raw):
    """与 history._save 的非持久实况格式一致。临时文件写完才切换可见版本。"""
    temp=path.with_suffix('.tmp')
    if temp.write_bytes(raw)!=len(raw):
        raise OSError('实况快照写入不完整')
    temp.replace(path)


class _Writer:
    """计入正在写入的条目。SDK 和协调器各自只有一个生产者，各保留自己的原始顺序。"""
    def __init__(self, factory, limits, *, diagnostic=False, latest=None):
        self.max_items, self.max_bytes = limits
        if self.max_items < 1 or self.max_bytes < 1:
            raise ValueError('录制队列容量须为正')
        self.diagnostic = diagnostic
        self.latest = latest
        self.live_count = 0
        self.stream_hash = hashlib.sha256() if diagnostic else None
        self.condition = threading.Condition()
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.queue = deque()
        self.size = self.count = 0
        self.error = self.reason = None
        self.outcome = None
        self.stats = dict(version=VERSION, max_items=self.max_items, max_bytes=self.max_bytes,
                          peak_items=0, peak_bytes=0, received=0, committed=0, blocked=0,
                          blocked_us=0, max_enqueue_us=0)
        if latest is not None:
            self.stats.update(live_frames=0, live_max_us=0, live_last_sha256=None)
        self.thread = threading.Thread(target=self._run, args=(factory,),
                                       name='formal-diagnostics' if diagnostic else 'formal-sdk',
                                       daemon=True)
        self.thread.start()
        self.ready.wait()
        self._check()

    def _check(self):
        if self.error:
            raise OSError('正式录制写入失败，保留已提交前缀：'+self.error)

    def send(self, method, *args, display=None):
        start = time.monotonic_ns()
        try:
            raw = encode(args)
            if (display is not None)!=(self.latest is not None and method=='append'):
                raise ValueError('正式帧与实况快照须同时提交')
            image = b''
            if display is not None:
                if (display['status']!='recording' or display['packet']['sample_ms']!=args[0]['sim_ms']
                        or display['count']!=self.live_count+1):
                    raise ValueError('实况快照帧号或时刻不一致')
                image = encode(display)+b'\n'
            size = len(raw)+len(image)
            if size > self.max_bytes:
                raise ValueError('单条录制超过字节容量')
        except Exception as exc:
            self.close(reason='录制快照失败：'+str(exc))
            raise
        with self.condition:
            if self.count >= self.max_items or self.size + size > self.max_bytes:
                wait = time.monotonic_ns()
                self.condition.wait_for(lambda: self.error or self.stop.is_set() or
                    (self.count < self.max_items and self.size + size <= self.max_bytes))
                self.stats['blocked'] += 1
                self.stats['blocked_us'] += (time.monotonic_ns()-wait)//1000
            self._check()
            if self.stop.is_set():
                raise OSError('录制已结束，拒绝追加')
            if self.diagnostic:
                self.stream_hash.update(_diagnostic_bytes(*args))
            self.queue.append((method,raw,image))
            self.count += 1
            self.size += size
            if image:
                self.live_count += 1
            self.stats['received'] += 1
            self.stats['peak_items'] = max(self.stats['peak_items'],self.count)
            self.stats['peak_bytes'] = max(self.stats['peak_bytes'],self.size)
            self.stats['max_enqueue_us'] = max(self.stats['max_enqueue_us'],(time.monotonic_ns()-start)//1000)
            self.condition.notify_all()

    def _run(self, factory):
        sink = None
        try:
            sink = factory()
            if self.diagnostic:
                sink.queued = True
            else:
                sink.db.execute('PRAGMA busy_timeout=60000')
            self.ready.set()
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.queue or self.stop.is_set())
                    if not self.queue:
                        break
                    method,raw,image = self.queue.popleft()
                if self.diagnostic:
                    # 协调器先于 SDK 启动。不能把积压挪到无界 pending 数组中。
                    # SDK 重置失败时不能让满队列的生产者持锁等到 close。
                    deadline = time.monotonic() + MANIFEST_TIMEOUT
                    while not (sink.path/'manifest.json').is_file():
                        if time.monotonic() >= deadline:
                            raise OSError('等待 SDK 录制清单超时')
                        if self.stop.wait(.02) and not (sink.path/'manifest.json').is_file():
                            raise OSError('协调器结束时缺少 SDK 录制清单')
                getattr(sink,method)(*json.loads(raw))
                if image:
                    # 实况与同一帧共用一个队列条目。先提交原档，再发布最新态。
                    then=time.monotonic_ns()
                    _publish(self.latest,image)
                    self.stats['live_frames']+=1
                    self.stats['live_last_sha256']=hashlib.sha256(image).hexdigest()
                    self.stats['live_max_us']=max(self.stats['live_max_us'],(time.monotonic_ns()-then)//1000)
                with self.condition:
                    self.stats['committed'] += 1
                    self.count -= 1
                    self.size -= len(raw)+len(image)
                    del raw,image
                    self.condition.notify_all()
            self.stats['drain_us'] = (time.monotonic_ns()-self.closing_ns)//1000
            if self.diagnostic:
                self.stats['packets_sha256'] = self.stream_hash.hexdigest()
                sink.close(self.reason or '')
            else:
                sink.manifest['write_queue'] = dict(self.stats)
                if self.reason is not None:
                    sink.interrupt(self.reason)
                elif self.stats['received'] != sink.frame_count + sink.event_count:
                    raise OSError('录制入队与落盘计数不符')
                elif self.latest is not None and self.stats['live_frames']!=sink.frame_count:
                    raise OSError('实况与正式录制帧数不符')
                else:
                    sink.finish(self.outcome)
        except BaseException as exc:
            with self.condition:
                self.error = f'{type(exc).__name__}: {exc}'
                self.stop.set()
                self.queue.clear()
                self.condition.notify_all()
            if sink is not None and not sink.lock.closed:
                try:
                    if self.diagnostic:
                        sink.failed = True
                        sink.close(self.error)
                    else:
                        sink.interrupt(self.error)
                except Exception as cleanup:
                    self.error += '；中断收尾失败：'+str(cleanup)
        finally:
            self.ready.set()

    def close(self, outcome=None, reason=None):
        with self.condition:
            if not self.stop.is_set():
                self.outcome, self.reason = outcome, reason
                self.closing_ns = time.monotonic_ns()
                self.stop.set()
                self.condition.notify_all()
        self.thread.join()
        self._check()
        if self.reason is not None and reason is None:
            raise OSError('录制已经中断：'+str(self.reason))

    def abandoned(self):
        # SDK 写回执或发送最后一条事件失败时也必须唤醒写线程并释放锁。
        try:
            self.close(reason='录制对象在确认完成前释放')
        except OSError:
            pass


class FormalArchive:
    def __init__(self, root, manifest, token, *, limits=SDK_LIMITS, latest=None):
        self.path = root/token
        if latest is not None:
            manifest=dict(manifest,live_publication=LIVE)
        self.manifest = dict(manifest)
        self.writer = _Writer(lambda: RunArchive(root,manifest,token),limits,latest=latest)
        self._abort = weakref.finalize(self,self.writer.abandoned)
        self._abort.atexit = False

    def append(self, frame, *, display=None):
        self.writer.send('append',frame,display=display)

    def event(self, *event):
        self.writer.send('event',*event)

    def _close(self, **kw):
        try:
            self.writer.close(**kw)
        finally:
            self._abort.detach()

    def finish(self, outcome):
        self._close(outcome=outcome)

    def interrupt(self, reason):
        self._close(reason=reason)


class FormalDiagnostics:
    def __init__(self, path, *, limits=DIAG_LIMITS):
        self.writer = _Writer(lambda: Diagnostics(path),limits,diagnostic=True)
        self._abort = weakref.finalize(self,self.writer.abandoned)
        self._abort.atexit = False

    def append(self, packet, stamp=None):
        self.writer.send('append',packet,stamp,time.monotonic_ns())

    def close(self, error):
        try:
            self.writer.close(reason=error)
        finally:
            self._abort.detach()


def verify_queue(manifest):
    receipt=manifest.get('write_queue',{})
    if not (receipt.get('version')==VERSION and
            (receipt.get('max_items'),receipt.get('max_bytes'))==SDK_LIMITS and
            receipt.get('committed')==receipt.get('received')==manifest['frame_count']+manifest['event_count']
            and 0<receipt['peak_items']<=SDK_LIMITS[0] and 0<receipt['peak_bytes']<=SDK_LIMITS[1]
            and all(type(receipt.get(k)) is int and receipt[k]>=0
                    for k in ('blocked','blocked_us','max_enqueue_us','drain_us'))):
        raise ValueError('正式录制队列版本、排空回执或计数不符')
    if 'live_publication' in manifest or {'live_frames','live_max_us','live_last_sha256'} & receipt.keys():
        last=receipt.get('live_last_sha256')
        if not (manifest.get('live_publication')==LIVE and type(receipt.get('live_frames')) is int
                and receipt['live_frames']==manifest['frame_count'] and type(receipt.get('live_max_us')) is int
                and receipt['live_max_us']>=0 and isinstance(last,str) and len(last)==64
                and all(c in '0123456789abcdef' for c in last)):
            raise ValueError('正式实况发布回执不符')
    return receipt



def _diagnostic_bytes(packet,stamp,received_ns):
    return encode([packet,None if stamp is None else float(stamp),received_ns])+b'\n'


def diagnostics_proof(run, receipt):
    """顺序比对包括同一时刻的多次回调、无时间戳的初始化包及健康结束包。"""
    import evidence_blocks as blocks
    if not (isinstance(receipt,dict) and receipt.get('version')==VERSION and
            (receipt.get('max_items'),receipt.get('max_bytes'))==DIAG_LIMITS and
            0<receipt.get('peak_items',0)<=DIAG_LIMITS[0] and 0<receipt.get('peak_bytes',0)<=DIAG_LIMITS[1]
            and all(type(receipt.get(k)) is int and receipt[k]>=0
                    for k in ('blocked','blocked_us','max_enqueue_us','drain_us'))):
        raise ValueError('诊断队列限额或排空回执有误')
    stream=hashlib.sha256()
    count=0
    end=False
    with run.connect() as db:
        for t,block in db.execute("SELECT t,id FROM blocks WHERE stream='diagnostics' ORDER BY id"):
            data,gaps=blocks.read(run.path,db,block,t)
            if end or gaps or 'diagnostics' not in data:
                raise ValueError('诊断包缺失或结束包后仍有追加')
            item=data['diagnostics']
            packet=item['packet']
            if packet.get('end') is True:
                if t!=-1 or packet.get('error')!='':
                    raise ValueError('协调器结束状态有误')
                end=True
            else:
                stream.update(_diagnostic_bytes(packet,None if t==-1 else t,item['monotonic_ns']))
                count+=1
    if not (end and count>0 and count==receipt.get('received')==receipt.get('committed')
            and stream.hexdigest()==receipt.get('packets_sha256')):
        raise ValueError('诊断包数量、顺序或内容不一致')


def completion(run, session=None):
    """正式批次在服务与双流成功收尾后才签发。恢复只能核验原件，不从录制推断收尾成功。"""
    from history import _save
    m=run.manifest
    marker=run.path/'formal-finished.json'
    if run.status!='complete' or not run.locked or not m.get('events_complete') or m['mode']!='formal':
        raise ValueError('未取得完整正式录制')
    record=dict(token=run.run_id,manifest_sha256=hashlib.sha256((run.path/'manifest.json').read_bytes()).hexdigest(),
                sdk=verify_queue(m))
    from representative_freeze import CID,validate
    frozen=(m.get('formal') or {}).get('condition_sha256')==CID
    if session is not None:
        if (session.token!=run.run_id or session.phase!='complete' or session.error or
                session.cancelled or session.diagnostics_error or not session.completed.is_set()):
            raise ValueError(f'正式运行未正常结束：{session.phase} {session.error} {session.diagnostics_error}')
        if m.get('live_publication')!=LIVE:
            raise ValueError('新签发须有逐帧实况发布回执')
        writer=getattr(getattr(session.diagnostics,'archive',None),'writer',None)
        if writer is None or writer.thread.is_alive() or writer.error or writer.reason:
            raise ValueError('协调器未正常关闭')
        record['diagnostics']=dict(writer.stats)
        diagnostics_proof(run,record['diagnostics'])
        if frozen:
            record['pause']=getattr(session,'formal_pause',None)
            validate(record['pause'],run.run_id)
        if marker.exists():
            raise ValueError('正式完成凭证已存在')
        _save(marker,record,durable=True)
    elif not marker.is_file():
        raise ValueError('缺少正式双流收尾凭证')
    actual=json.loads(marker.read_bytes())
    if session is None:
        record['diagnostics']=actual['diagnostics']
        diagnostics_proof(run,record['diagnostics'])
        if frozen:
            record['pause']=actual.get('pause')
            validate(record['pause'],run.run_id)
    if record!=actual:
        raise ValueError('正式双流收尾凭证与录制不匹配')
    return record
