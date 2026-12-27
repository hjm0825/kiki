"""仅供全新隔离副本使用。全量账本不变，按代表集逐组重开，一车一次授权。"""
import argparse
from contextlib import contextmanager, nullcontext
from copy import deepcopy
import ctypes
import json
import os
from pathlib import Path
import shutil
import stat
import threading
import time
import traceback
from urllib.request import urlopen
import uuid

from campaign import Ledger
from control import Control, DesktopServer, Handler
from formal import APPROVAL, BATCH, GIB, INITIAL, approved, digest, implementation, options, register, require
from formal_gate import review
from formal_incident import recover_if_known
from formal_precheck import inspect
import formal_scene as scene
from formal_server import prepare_row, publish, restore_scenes, run_one
from formal_stage import check_writer
import formal_stop
from formal_transition import resume_monitor
from representative import ROOT, read
from representative_budget import Capacity, decision
from representative_guard import allowed, events, pending, permit, request_pause, revision, verify_job
import representative_stages as stages
from representative_transition import environments
from probes import representative_writer as writer


class Observer(Handler):
    def do_POST(self):
        # 桌面启动需要初始化示例场景，其余所有写操作均由本地驱动直接调用。
        if self.path == '/api/scenes/initialize' and not (ROOT.parent/'dispatch').exists():
            return super().do_POST()
        self.reply(403, dict(error='代表批次仅开放观察'))


class BeforeStart(Exception):
    """台账已分配编号，协调器还没收到启动请求。"""


class CatalogWatch:
    """只观察本副本模块目录及车型。捕获同一时间刻度内的复写，队列溢出一并拒绝。"""
    def __init__(self):
        self.fd = -1
        self.changed = False
        try:
            lib = ctypes.CDLL(None)
            self.add = lib.inotify_add_watch
            self.add.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
            self.fd = lib.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        except (AttributeError, OSError):
            pass

    def observe(self, path):
        # MODIFY, ATTRIB, CLOSE_WRITE, MOVED_FROM/TO, CREATE, DELETE, DELETE_SELF, MOVE_SELF。
        if self.fd >= 0 and self.add(self.fd, os.fsencode(path), 0xFCE) < 0:
            self.close()

    def check(self):
        if self.fd >= 0:
            try:
                os.read(self.fd, 4096)
            except BlockingIOError:
                pass
            else:
                self.changed = True
        require(not self.changed, '预检时模块或车型变化')

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


def catalog_stamp(store, vehicle, watch=None):
    """每次检查全部注册、源码、安装文件及车型，拒绝链接和非常规文件。"""
    rows = []
    def visit(path, st):
        require(stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode), '模块目录存在链接或特殊文件')
        if watch is not None:
            if stat.S_ISDIR(st.st_mode) or path == vehicle:
                watch.observe(path)
            elif st.st_nlink != 1:
                watch.close()
        rows.append((os.fspath(path), st.st_dev, st.st_ino, st.st_mode, st.st_size,
                     st.st_mtime_ns, st.st_ctime_ns, st.st_nlink))
        if stat.S_ISDIR(st.st_mode):
            with os.scandir(path) as items:
                for item in items:
                    visit(item.path, item.stat(follow_symlinks=False))
    visit(store, store.lstat())
    visit(vehicle, vehicle.lstat())
    return sorted(rows)


class ConfigurationRead:
    """一次原生配置读取内复用冻结参数。每次 read（含第二次 freeze）从完整验包开始。"""
    def __init__(self, service):
        self.service = service
        self.owner = threading.current_thread()
        self.entries = {}
        self.stamp = None
        self.watch = CatalogWatch()

    def check(self):
        current = catalog_stamp(self.service.modules.store, self.service.vehicle,
                                self.watch if self.stamp is None else None)
        self.watch.check()
        if self.stamp is None:
            self.stamp = current
        require(self.stamp == current, '预检时模块或车型变化')

    def get(self, version, load):
        if self.stamp is None:
            self.check()
        # 变更事件不可用时每次均走原始验包，不依赖时间戳判定内容未变。
        if self.watch.fd < 0 or version not in self.entries:
            value = load(version)
            require(value.identity['version'] == version and value.identity['frozen'] is True, '须冻结模块')
            self.entries[version] = value
        self.check()
        return deepcopy(self.entries[version])


class RestrictedControl(Control):
    """桌面只可观察，拒绝任何其它线程或运行编号发车。"""
    authorized = None
    _reader = None

    @contextmanager
    def preread(self):
        require(self._reader is None and self.authorized is None, '场景预检重入或派发中')
        self._reader = ConfigurationRead(self)
        try:
            yield
            self._reader.check()
        finally:
            watch = self._reader.watch
            self._reader = None
            watch.close()

    def scene_config(self, body):
        reader = self._reader
        if reader is not None and reader.owner is threading.current_thread():
            if body.get('action', 'read') == 'read':
                reader.entries.clear()
        return super().scene_config(body)

    def parameter_set(self, version):
        reader = self._reader
        if (reader is not None and reader.owner is threading.current_thread()
                and version in INITIAL.values()):
            require(self.authorized is None, '发车时禁止使用预检参数')
            return reader.get(version, super().parameter_set)
        return super().parameter_set(version)

    def start(self, body):
        require(self.authorized == (threading.get_ident(), body['token']), '非本轮授权')
        self.before_start()
        return super().start(body)


def preflight(service, log, ticket):
    state = service.state
    rows, candidates, _, rules = approved(state)
    log('复核准入', scope=APPROVAL, planned=4026)
    proof = review(state)
    log('准入来源已核对', evidence=proof['evidence'], pilot=proof['pilot'])
    for _ in range(120):
        try:
            with urlopen('http://127.0.0.1:9000/hadmaplist', timeout=3) as response:
                if json.load(response).get('data'):
                    break
        except OSError:
            pass
        time.sleep(.5)
    else:
        raise RuntimeError('原生地图服务未就绪')
    service.initialize_scenes({})
    restore_scenes(service, rows)
    checks = inspect(state)
    (state / 'precheck.json').write_text(json.dumps(checks, ensure_ascii=False))
    log('逐项预检', counts=checks['counts'], digest=checks['record_digest'])
    ledger = Ledger(state)
    key = ledger.save(options(), rows)
    require(not resume_monitor(ledger, proof), '断点监视发生变化')
    ledger.create(key, BATCH, stage='formal')
    require(ledger.progress(BATCH)['planned'] == 4026, '计划分母')
    with ledger.transaction() as db:
        stages.compare(stages.schedule(db, rows, candidates), ticket)
    scope = allowed(rows, candidates, ticket['stage_index'])
    maps = {}
    detached = {}
    preparing = True

    def reopen(row, bind=True):
        bundle = scene.hashes(row)[0]
        if bundle not in maps:
            maps[bundle] = publish(service, row)
        # 派车循环再次使用此闭包，届时按常规路径全量核验。
        with service.preread() if preparing else nullcontext():
            entry = prepare_row(service, None, maps[bundle], row)
        cid = digest(row)
        if cid in detached:
            require(entry==detached[cid], '发车前重新读取的场景与专项预检不符')
        if bind:
            register(ledger, BATCH, row, entry)
        return entry

    with ledger.transaction() as db:
        past = {r[0] for r in db.execute('SELECT cid FROM formal_scenes WHERE batch=?', (BATCH,))}
    for row in rows:
        if digest(row) in past:
            require(scene.representative_eligible(row, candidates), '历史条件未接入')
            log('原场景重开', entry=reopen(row))
            past.remove(digest(row))
        elif formal_stop.matches(row):
            log('禁借场地重开', entry=reopen(row, False))
        elif row['clause'] == 'Q19.4' and row['params']['road_m'] != 6 and scene.eligible(row, candidates):
            log('缩窄场地重开', entry=reopen(row, False))
    require(not past, '历史绑定不全')
    if ticket['stage_index']:
        for row in rows:
            cid = digest(row)
            if cid in ticket['reopen']:
                require(cid in scope and cid not in detached and scene.representative_eligible(row,candidates),
                        '重复、未接入或跨段的专项预检')
                detached[cid] = reopen(row,False)
                log('专项重开', entry=detached[cid])
        require(sorted(detached)==ticket['reopen'], '专项预检范围')
    log('重开核验', entry=reopen(rows[0]))
    preparing = False
    log('预检通过', batch=BATCH, plan=key, scope=APPROVAL, first=rows[0]['id'],
        count=1, version=rules['version'], positions=3)
    return ledger, scope, reopen


def dispatch_one(service, ledger, expected, log, gate):
    current = None

    def execute(job):
        nonlocal current
        verify_job(job, expected)
        current = job
        def before_start():
            stop = gate()
            if stop:
                raise BeforeStart(stop)
            log('开始', slot=job['slot'], cid=job['cid'], token=job['id'], rep=job['rep'], recover=False)
        service.before_start = before_start
        service.authorized = (threading.get_ident(), job['id'])
        try:
            value = run_one(service, job)
        finally:
            service.authorized = None
            service.before_start = None
        log('回读', slot=job['slot'], token=job['id'], platform=value['platform'],
            algorithm=value['algorithm'], audit=value['audit'])
        return value

    ident = uuid.uuid4().hex
    with service.lock:
        require(not service.active_token and not getattr(service, 'dispatching', None), '调度占用')
        service.dispatching = (BATCH, ident)
    try:
        result = ledger.dispatch(BATCH, ident, execute, limit=1, reserve=50*GIB, estimate=GIB)
    except BeforeStart as exc:
        require(current and not (service.runs/current['id']).exists(), '启动前已产生实录，待复核')
        ledger._commit(current, dict(platform='执行中断', algorithm='执行中断', run_id=current['id'],
                       executed=False, reason=str(exc)), retry=True)
        log('启动前取消', slot=current['slot'], token=current['id'], reason=str(exc))
        return str(exc)
    finally:
        with service.lock:
            service.dispatching = None
    if current is None and result['completed']==0 and result['warning'].startswith('剩余空间不足'):
        return result['warning']
    log('归档对账', result=result, progress=ledger.progress(BATCH))
    if result['warning'] and result['completed'] == 1 and current:
        retry = recover_if_known(service.state, ledger, current, log)
        if retry:
            log('复核后复测', slot=current['slot'], retry=retry)
            return
    require(result == dict(completed=1, warning=''), result.get('warning') or '未完成本车')


def wait_for_review(out, log, ticket, slot, gate):
    """上一车完成封存及拒控处置后再等独立复核，不与下一车的写盘检查或采样并行。"""
    from probes.representative_post import receipt
    end = next((e for e in reversed(events(out)) if e['event']=='回读'), None)
    require(end and end['slot']==slot and end['audit']=='verified', '前车回读缺失或错位')
    token = end['token']
    log('等待前车复核',slot=slot,token=token)
    path = out/'timing'/f'{slot}.ready'
    deadline = time.monotonic()+300
    while True:
        stop = gate()
        if stop:
            return stop
        require(time.monotonic()<deadline, '前车独立复核超时')
        if path.is_file():
            require(not path.is_symlink() and path.resolve(strict=True)==out.resolve()/'timing'/path.name,
                    '前车就绪凭证路径异常')
            proof = read(path)
            require(proof==receipt(out,log.capacity.evidence,ticket,slot,token), '前车复核摘要不符')
            doc = read(out/'verified'/f'position-{slot}.json')
            waiting = doc.get('result',{}).get('review',{}).get('details',{}).get('waiting',{})
            if 'after_frame' in waiting:
                from representative_wait_window import verify_after
                verify_after(out,slot,token,waiting)
            log('前车复核完成',slot=slot,token=token,proof=digest(proof))
            return gate()
        time.sleep(1)


def host_io():
    """与独立监测相同的内核计数，只用于选择何时开始发车前检查。"""
    try:
        line = next(s for s in Path('/proc/pressure/io').read_text().splitlines() if s.startswith('full '))
        values = dict(x.split('=', 1) for x in line.split()[1:])
        return float(values['avg10']), int(values['total'])
    except (OSError, KeyError, ValueError, StopIteration):
        return None


def dirty_bytes():
    """只读内核整机累计脏页计数。仅用于安排首车的写盘检查时刻。"""
    try:
        pages = next(line.split()[1] for line in Path('/proc/vmstat').read_text().splitlines()
                     if line.startswith('nr_dirtied '))
        total = int(pages) * os.sysconf('SC_PAGE_SIZE')
        return total if total >= 0 else None
    except (OSError, ValueError, StopIteration, IndexError, AttributeError):
        return None


def wait_for_pressure(gate, start, history):
    """只在原 180 秒用尽时调用。PSI full 为整机累计微秒，不作为发车授权。"""
    window = 15_000_000_000
    elapsed, total = history[-1]
    if elapsed < 180_000_000_000 or any(
            a[0]>=b[0] or a[1]>b[1] for a,b in zip(history,history[1:])):
        return None, None
    # 只用完全落在最近 15 秒内的样本计算下界。采样间隔不能扩大触发窗口。
    first = next(i for i,(at,_) in enumerate(history) if elapsed-at<=window)
    blocked = total-history[first][1]
    if blocked<=200_000:
        return None, None
    samples = [list(v) for v in history[max(0,first-1):]]
    proof = dict(begin_ns=elapsed, full_us=blocked, samples=samples, end='到时', sleep_ns=0)
    # 固定首次等待起点。监测、预算和暂停检查自身的用时也占用额度，不能续期。
    while (remaining := 300 - (time.monotonic()-start)) > 0:
        delay = min(1_000_000_000, int(remaining*1e9), 120_000_000_000-proof['sleep_ns'])
        if delay<=0:
            break
        proof['sleep_ns'] += delay
        time.sleep(delay/1e9)
        stop = gate()
        if stop:
            return stop, None
        sample = host_io()
        elapsed = round((time.monotonic()-start)*1e9)
        if sample is None or sample[1]<samples[-1][1] or elapsed<=samples[-1][0]:
            proof['end'] = '计数不可用'
            break
        samples.append([elapsed,sample[1]])
        if elapsed>=300_000_000_000:
            break
        # 退出用覆盖整窗的上界。没有完整读数时不能声称已回落。
        prior = next((v for at,v in reversed(samples) if elapsed-at>=window),None)
        if prior is not None and sample[1]-prior<=50_000:
            proof['end'] = '阻塞回落'
            break
    proof['end_ns'] = round((time.monotonic()-start)*1e9)
    return None, proof


def quiet_window(samples):
    """仅安排真检时刻。计数不可靠或新脏页集中增长时沿用原等待。"""
    second = 1_000_000_000
    elapsed, full, dirty = samples[-1]
    if not 15*second <= elapsed < 180*second:
        return None
    if any(not second <= b[0]-a[0] <= 2*second or b[1]<a[1] or b[2]<a[2]
           for a,b in zip(samples,samples[1:])):
        return None
    # 取覆盖完整 15 秒的最短外窗。两项累计增量都用外窗上界，不用部分窗平均值。
    start = max(i for i,v in enumerate(samples) if v[0] <= elapsed-15*second)
    window = samples[start:]
    blocked = full-window[0][1]
    added = dirty-window[0][2]
    if blocked > 50_000 or added >= 15*(48<<20):
        return None
    bursts = [(b[2]-a[2])*second >= (16<<20)*(b[0]-a[0]) for a,b in zip(window,window[1:])]
    if sum(bursts)<2 or any(bursts[-2:]):
        return None
    return dict(samples=samples, start=start, full_us=blocked, dirty_bytes=added, bursts=sum(bursts))


def settle_io(gate, before, first_car=False):
    """覆盖预算核对期间的新阻塞。只调整唯一一次正式写盘检查前的等待。"""
    first = host_io()
    delta = None if first is None or before is None else first[1]-before[1]
    observation = dict(avg10=first[0] if first else None, budget_io_us=delta)
    previous = dirty_bytes() if first_car and first else None
    if previous is None and (first is None or
            (first[0] < .5 and (before is None or before[0] < .5 and delta < 50000))):
        return None, dict(observation, waited_ms=0)
    start = quiet = last = time.monotonic()
    base = first[1]
    history = [(0,base)]
    samples = [[0,base,previous]] if previous is not None else []
    limit = 25
    if previous is not None:
        # 预检后的集中写入可以在全阻塞计数仍低时持续。等整机写入和阻塞同时回落。
        # 这是检查前的被动等待，超时仍执行原来的唯一一次 200 帧同步写检查。
        limit = 180
        observation.update(peak_dirty_mib_s=0., last_dirty_mib_s=None, quiet_ms=0)
    while (remaining := limit - (time.monotonic() - start)) > 0:
        time.sleep(min(1,remaining))
        stop = gate()
        if stop:
            return stop, None
        sample = host_io()
        if sample is None or sample[1] < base:
            break
        now = time.monotonic()
        busy = sample[1] - base >= 50000
        if previous is not None:
            history.append((round((now-start)*1e9),sample[1]))
            current = dirty_bytes()
            if current is None or current < previous or now <= last:
                # 读数中断时沿用原先的阻塞观察，不凭不可用的计数断言已平静。
                previous = None
                quiet, base = now, sample[1]
                limit = 25
                observation['dirty_unavailable'] = True
                continue
            rate = (current - previous) / (now - last) / (1 << 20)
            samples.append([history[-1][0], sample[1], current])
            previous, last = current, now
            observation['last_dirty_mib_s'] = round(rate, 3)
            observation['peak_dirty_mib_s'] = max(observation['peak_dirty_mib_s'], round(rate, 3))
            busy |= rate >= 16
            observation['quiet_ms'] = 0 if busy else round((now-quiet)*1000)
        if busy:
            base,quiet = sample[1],now
        elif now-quiet >= (5 if previous is not None else 4):
            break
        if previous is not None:
            proof = quiet_window(samples)
            if proof:
                observation['quiet_window'] = proof
                break
    # 安静期恰在第 180 秒结束时也要检查。提前完成的等待不延长。
    if limit==180 and previous is not None and history[-1][0]>=180_000_000_000:
        stop, proof = wait_for_pressure(gate,start,history)
        if stop:
            return stop, None
        if proof:
            observation['pressure_wait'] = proof
    return None, dict(observation, waited_ms=round((time.monotonic()-start)*1000))


def collect(service, out, log, ticket, ledger, scope, reopen):
    used = ticket['used_ns']
    capacity = Capacity(out.parents[1], ticket, out)
    require(capacity.last == ticket['budget'], '副本前预算已变化')
    log.capacity = capacity
    initial = completed = capacity.previous['completed']
    reserve = None
    def gate():
        capacity.verify()
        stop = permit(out, ticket, used)
        if stop or not reserve:
            return stop
        return decision(used, reserve['bytes'], shutil.disk_usage(out).free,
                        reserve['required_bytes'], first=completed == initial, ticket=ticket)
    first = True
    while True:
        stop = gate()
        if stop:
            return stop
        with ledger.transaction() as db:
            if first and ticket.get('new_rechecks'):
                from representative_recheck import issue
                require(not pending(db,scope,bound_only=False) and read(out/'dispatch')==ticket,
                        '普通补测必须在原段结束且正式准入后分配')
                issue(db,scope,ticket['new_rechecks'])
            queue = pending(db, scope)
            if first and ticket.get('new_rechecks'):
                require([v['slot'] for v in queue]==ticket['queue'],'普通补测分配后位置不符')
            if not queue:
                queue = pending(db, scope, bound_only=False)
                if not queue:
                    return None
                bind = True
            else:
                bind = False
        job = queue[0]
        if first:
            require(ticket['next'] == job['slot'], '首个代表位置变化')
            if ticket.get('new_rechecks'):
                log('同条件补测登记',records=ticket['new_rechecks'])
            first = False
        if bind:
            log('重开核验', entry=reopen(scope[job['cid']]['condition']))
            continue
        before_budget = host_io()
        reserve = capacity.check('派发前', used, job['slot'], first=completed==initial)
        log('派发预算', slot=job['slot'], head=capacity.last, completed=completed, io_before=before_budget)
        if reserve['stop']:
            return reserve['stop']
        stop, scheduling = settle_io(gate, before_budget, first_car=completed==initial)
        if stop:
            return stop
        if shutil.disk_usage(out).free < 80*GIB:
            log('磁盘预警')
        try:
            probe = check_writer(service.state, 200)
        except ValueError as exc:
            if str(exc).endswith('单次录制空间不足'):
                return str(exc)
            raise
        if ticket.get('writer_review') and writer.peak(probe)>=50:
            stop, reserve = writer.recover(service,out,log,ticket,job,scope,reopen,gate,
                                           used,completed,completed==initial,probe,scheduling,
                                           settle_io,check_writer)
            if stop:
                return stop
        else:
            log('发车写盘检查', ok=probe['ok'], frames=len(probe['sync_ms']), max_ms=max(probe['sync_ms']),
                scheduling=scheduling)
            if not probe['ok']:
                return '写盘延迟超限'
        stop = gate()
        if stop:
            return stop
        stopped = dispatch_one(service, ledger, job, log, gate)
        if stopped:
            return stopped
        used += log.elapsed
        completed += 1
        if completed % 10 == 0:
            update = capacity.check('每十次', used, job['slot'])
            require(update['completed']==completed, '预算次数和实录不符')
            log('容量预测', completed=completed, forecast=update['forecast'], head=capacity.last)
        if completed-initial == ticket.get('pause_after'):
            request_pause(out,'指定归档次数')
        stop = wait_for_review(out,log,ticket,job['slot'],gate)
        if stop:
            return stop


class Journal:
    def __init__(self, out):
        self.out = out

    def __call__(self, event, **fields):
        ns = time.monotonic_ns()
        if event == '开始':
            self.start = ns
        elif event in ('归档对账','拒控留档'):
            self.elapsed = ns-self.start
        data = dict(event=event, wall=time.time(), ns=ns, free=shutil.disk_usage(self.out).free, **fields)
        with (self.out / 'progress.jsonl').open('a') as stream:
            print(json.dumps(data, ensure_ascii=False), file=stream)


def drive(service, out):
    log = Journal(out)
    try:
        ticket = read(out / 'prepare')
        if ticket.get('writer_review'):
            writer.pinned(ROOT,ticket)
        require(ticket['revision'] == revision() and ticket['out'] == out.name and
                ticket['approval'] == APPROVAL and ticket['preview_only'] is False
                and ticket['implementation']==implementation() and ticket['environments']==environments(ROOT)[0],
                '隔离副本或启动版本')
        context = preflight(service, log, ticket)
        while not (out / 'dispatch').exists():
            if (out / 'pause').exists():
                log('暂停', reason='准入前暂停')
                return
            time.sleep(.5)
        reason = collect(service, out, log, ticket, *context)
        request_pause(out,reason or '本段结束')
        log.capacity.verify()
        log('暂停' if reason else '本段结束', reason=reason, budget=log.capacity.last)
    except Exception:
        request_pause(out,'本机服务异常')
        log('异常', error=traceback.format_exc())
        traceback.print_exc()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--data', type=Path, required=True)
    args = parser.parse_args()
    out = ROOT.parent
    require(out.name.startswith('s-q11-') and args.state.resolve() == ROOT/'runs/tad-sim'
            and os.environ.get('HOME') == str(out/'home') and os.environ.get('ROS_DOMAIN_ID') == '71'
            and os.environ.get('ROS_LOCALHOST_ONLY') == '1' and (out / 'prepare').is_file()
            and not any((out / k).exists() for k in ('progress.jsonl', 'dispatch', 'pause', 'after.json')),
            '须新建隔离副本')
    with DesktopServer(('127.0.0.1', 8786), Observer) as server:
        server.control = RestrictedControl(ROOT, args.state, args.data, 'http://127.0.0.1:8302')
        threading.Thread(target=drive, args=(server.control, out), daemon=True).start()
        server.serve_forever()
