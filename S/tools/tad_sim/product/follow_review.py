"""Read-only Q22.3–6 engineering measurements for one closed, verified S recording.

The producer's response fields and verdict stay immutable. A continuing
deceleration can strengthen without crossing zero. Its trace is deliberately
kept separate from the original response metric.
"""
from contextlib import ExitStack, contextmanager
import fcntl
from pathlib import Path
import threading

from .archive import identity
from .contract import ensure, number, token

_BUSY = threading.Lock()
_STEP = 50
_MS = 90000
_FRAMES = _MS // _STEP + 1
_FIRST = {'Q22.3': 1891, 'Q22.4': 1930, 'Q22.5': 1954, 'Q22.6': 1981}


def eligible(case, row):
    """Only the fresh, in-memory engineering assessment can add a link."""
    if not isinstance(case, dict) or not isinstance(row, dict):
        return False
    first, rep = _FIRST.get(case.get('clause')), case.get('rep')
    items = row.get('obligations') or {}
    events = items.get('events') if isinstance(items, dict) else None
    return (first is not None and type(rep) is int and 1 <= rep <= 3 and
            type(case.get('slot')) is int and case['slot'] == first+rep-1 and
            case.get('category') == 'S04' and case.get('layer') == '核心' and
            case.get('supported') is True and not case.get('supplement') and
            row.get('complete') is True and row.get('recomputed') is True and
            row.get('passed') is False and not any(row.get(k) for k in
                ('scope_issue', 'condition_issue', 'receipt_issue')) and
            all(row.get(k) is not None and type(row[k]) is type(case.get(j)) and row[k] == case[j] for k,j in
                (('slot', 'slot'), ('repeat', 'rep'), ('case_id', 'case_id'), ('condition_hash', 'cid'))
                ) and
            isinstance(events, dict) and isinstance(events.get('timed_follow'), dict))


def _close(a, b):
    # Numerical identity of the stored command and the independent formula.
    # This is never a business tolerance or a new time allowance.
    return number(a) and number(b) and abs(a-b) <= 1e-8


def _motion(frame):
    c = frame['p2']['control']
    obj, = frame['objects']
    return dict(ms=frame['sim_ms'], lead_mps=obj['speed'], ego_mps=frame['speed'],
                gap_m=frame['clearance'], accel_mps2=frame['acceleration'],
                jerk_mps3=frame.get('jerk'), target_mps=c['target_speed'], brake=c['brake'],
                throttle=c['throttle'], grant=c['receipt']['grant'], seq=c['receipt']['header']['sequence'])


def _applied(frames, i):
    """The request at i must be accepted and applied at i+1, never inferred from acceleration."""
    now, after = frames[i:i+2]
    cmd, delivered = now['p2']['control'], after['control']
    ensure(now['sim_ms'] == i*_STEP and after['sim_ms'] == (i+1)*_STEP and
           delivered['source_ms'] == now['sim_ms'] and delivered['accepted'] is True and
           cmd['receipt']['accepted'] is True and cmd['state'] == 'tracking' and
           cmd['receipt']['header']['sequence'] == i+1 and
           cmd['diagnostics']['tracker_executed'] is True and
           all(number(cmd[k]) and number(delivered[k]) and cmd[k] == delivered[k]
               for k in ('throttle','brake','steer')) and
           _close(after['acceleration'], (after['speed']-now['speed'])*20),
           '变速段 C1 接受、下一拍施加或实测加速度不符')
    return dict(source_ms=delivered['source_ms'], received_ms=after['sim_ms'],
                brake=delivered['brake'], throttle=delivered['throttle'],
                request_sequence=cmd['receipt']['header']['sequence'])


def _braking(frames, start):
    """Inspect just the first interval after a measured reduction in lead speed.

    The comparison keeps the *observed* ego state, PI memory and target-speed
    branch. It changes only the lead displacement over a single 50 ms interval.
    It is not a second drive and cannot establish a counterfactual plan.
    """
    from p2_product.scenarios import SPEC
    prev, onset, point, next_frame = frames[start-1:start+3]
    pre, a, b, c = map(_motion, (prev, onset, point, next_frame))
    if not (pre['lead_mps'] > a['lead_mps'] > b['lead_mps'] and
            pre['accel_mps2'] < 0 and a['accel_mps2'] < 0 and b['accel_mps2'] < 0 and
            0 < a['brake'] <= pre['brake'] < b['brake'] < 1 and
            a['throttle'] == b['throttle'] == 0 and b['target_mps'] < a['target_mps'] and
            c['accel_mps2'] < b['accel_mps2'] and c['ego_mps'] < b['ego_mps']):
        return None
    delivery = _applied(frames, start+1)
    _applied(frames, start)
    left, right = [f['p2']['control']['diagnostics']['controller']['effective_parameters']
                   for f in (onset, point)]
    kp, ki, dt = right['speed_kp'], right['speed_ki'], _STEP/1000
    # Restrict this diagnostic to a straight road with the observed terminal
    # ramp in path.cpp and an unsaturated tracker. Never extrapolate to a
    # different controller, cap, steering path or transmission mode.
    if not (left == right and (kp,ki) == (0.55,0.25) and
            SPEC['kinematics']['brake_deceleration_mps2'] == 3.0 and
            a['grant'] == b['grant'] and
            _close(point['objects'][0]['x']-onset['objects'][0]['x'], a['lead_mps']*dt)):
        return None
    for f, m in ((onset,a), (point,b)):
        pts = f['p2']['decision']['trajectory']['points']
        first, last = pts[0], pts[-1]
        if not (_close(f['yaw'], 0.) and _close(first['pose']['x'], f['x']) and
                _close(first['pose']['y'], f['y']) and _close(first['speed'], m['target_mps']) and
                _close(last['speed'], 0.) and _close(last['pose']['x']-f['x'], m['gap_m']-1.) and
                _close(m['target_mps'], 0.6*(m['gap_m']-1.05))):
            return None
    prior = (-a['brake']/2 - kp*(a['target_mps']-a['ego_mps']))/ki
    delta = dt*(a['lead_mps']-pre['lead_mps'])
    reference = b['target_mps']-0.6*delta
    def prediction(target):
        error = target-b['ego_mps']
        integral = prior+dt*error
        return integral, -2*(kp*error + ki*integral)
    actual_i, actual_b = prediction(b['target_mps'])
    ref_i, ref_b = prediction(reference)
    if not (all(-.3 < v < .3 for v in (prior,actual_i,ref_i)) and
            0 < ref_b < actual_b < 1 and _close(actual_b, b['brake']) and
            _close(c['accel_mps2'], -3*actual_b) and _close(c['ego_mps'], b['ego_mps']-3*actual_b*dt)):
        return None
    return dict(scope='observed_brake_increase', before=pre, onset=a, command=b, observed=c,
                delivery=delivery, measured_lag_ms=c['ms']-a['ms'],
                comparison=dict(scope='same_terminal_ramp_one_step', kp=kp, ki=ki, integral=prior,
                                lead_displacement_delta_m=delta, target_reference_mps=reference,
                                brake_reference=ref_b, accel_reference_mps2=-3*ref_b,
                                speed_reference_mps=b['ego_mps']-3*ref_b*dt,
                                target_delta_mps=b['target_mps']-reference,
                                accel_delta_mps2=c['accel_mps2']+3*ref_b,
                                speed_delta_mps=c['ego_mps']-(b['ego_mps']-3*ref_b*dt)))


def _segments(case, frames, window):
    result = []
    for change in window['changes']:
        first = change['ms']//_STEP
        before, at = frames[first-1:first+1]
        at_speed = at['objects'][0]['speed']
        ensure(before['objects'][0]['speed'] == change['from_mps'] and
               change['sign']*(at_speed-change['from_mps']) > 0 and
               at['sim_ms'] == change['ms'], '脚本起点与同一前车首次实测变速不符')
        row = dict(onset=_motion(at), prior=_motion(before), command=None,
                   observed=None, delivery=None, strengthening=None)
        if change['response_ms'] is not None:
            i = change['response_ms']//_STEP
            ensure(first <= i and change['applied_ms'] == (i+1)*_STEP < change['until_exclusive_ms'],
                   '施加时刻超出本次变化区间')
            row.update(command=_motion(frames[i]), observed=_motion(frames[i+1]),
                       delivery=_applied(frames,i))
        elif case['clause'] in ('Q22.3','Q22.4') and change['already'] and change['sign'] == -1:
            row['strengthening'] = _braking(frames,first)
        result.append(row)
    return result


@contextmanager
def _closed_engineering(catalog,ident,*,restart=False):
    '''Bind the immutable archive, manifest and evaluator before and after reading.'''
    from p2_product.catalog import Catalog, RECORD_FILES, hash_file, secure, read, digest
    from p2_product.scenarios import S
    from .diagnose import Probe, sources

    ensure(type(catalog) is Probe and type(catalog.inner) is Catalog and
           catalog.diagnostics is True and catalog.freeze['acceptance'] is False,
           '仅支持已结束并独立复算的 P2 工程录制')
    base, root = catalog.inner, catalog.state
    with ExitStack() as locks:
        def hold(path, parent):
            fd = locks.enter_context(secure(path,parent).open('rb'))
            fcntl.flock(fd,fcntl.LOCK_SH | fcntl.LOCK_NB)

        hold(S/'runs/.p2-performance.lock', S/'runs')
        hold(S/'runs/.p2-mvp.lock', S/'runs')
        path = root/'runs'/ident
        ensure(root.parent == S/'runs' and root.resolve(strict=True) == root and
               path.resolve(strict=True) == path, '批次或实录位置不符')
        hold(path/'.writer',root)
        ensure(not list((root/'runs').glob('.diagnostics-*')), '诊断写入未关闭')
        files = [root/k for k in ('active.json','dispatch.jsonl','freeze.json')]
        files += [path/k for k in (*RECORD_FILES,'audit.json','permits.json')]
        def signatures():
            return tuple(identity(secure(f,root)) for f in files)
        before = signatures()
        catalog.verify()
        ensure(read(files[0])['token'] is None and sources() == catalog.evaluator and
               digest(read(base.file)) == digest(base.freeze), '批次活动中或复核来源改变')
        assessment = catalog.entries[ident]
        case = base.cases[assessment['slot']]
        layer = '核心'
        if restart:
            from p2_product.restart_bound import bound
            ensure(restart is True and bound(case) and case['layer'] in ('核心','扩展'),
                   '非原始前车起步档或层次不符')
            layer = case['layer']
        ensure(base.dispatched()[case['slot']] == ident and assessment['run_id'] == ident and
               assessment['complete'] is True and assessment['passed'] is False and
               assessment['case_id'] == case['case_id'] and assessment['cid'] == case['cid'] and
               assessment['repeat'] == case['rep'],
               '非完整跟车工程录制')
        run = catalog.get(ident)
        meta = run.manifest['snapshot']['p2_product']
        ensure(run.path == path and run.status == 'complete' and not run.sdk_error and
               base.verify(run)[0] and run.manifest['step_ms'] == _STEP and
               digest(case) == digest(run.manifest['condition']) and
               digest(run.outcome) == digest(assessment['outcome']) and
               meta['acceptance'] is False and meta['version'] == 'P2.0.0' and
               meta['controller_version'] == 'C1.0.0' and meta['ego'] == 'Ego_001' and
               meta['variant'] == 'S04' and meta['layer'] == layer and
               meta['slot'] == case['slot'] and meta['condition_hash'] == case['cid'] and
               meta['case_id'] == case['case_id'] and meta['repeat'] == case['rep'],
               '运行号、车辆、实装、归档状态或条件不符')
        archive = {k:hash_file(secure(path/k,root)) for k in (*RECORD_FILES,'audit.json')}
        ensure(archive == assessment['archive'] and
               hash_file(secure(path/'permits.json',root)) == assessment['permit_sha256'],
               '原始索引、双流、触发、授权或运行回执已改变')
        yield assessment,case,run,meta,archive
        catalog.verify()
        ensure(signatures()==before and sources()==catalog.evaluator,'复核期间原件或评估器变化')


def _read(catalog, ident):
    from p2_product.catalog import hash_file, read, digest
    from p2_product.traffic_window import verify_follow
    from .ledger import BINDINGS

    with _closed_engineering(catalog,ident) as data:
        assessment,case,run,meta,archive=data
        root,base,path=catalog.state,catalog.inner,run.path
        ensure(assessment['frames']==_FRAMES and assessment['last_ms']==_MS
               and case['clause'] in _FIRST,'非完整变速跟车工程录制')
        ack = assessment['audit']
        ensure(ack['ok'] is True and not ack['issues'] and
               ack['native_frames'] == ack['accepted_frames'] == ack['checked_frames'] == _FRAMES and
               ack['tracking_frames'] == ack['applied_pairs'] == _FRAMES-1 and
               ack['unconfirmed_frames'] == 0, '没有逐拍实收与施加回执')
        rows = list(run.frames())
        window = verify_follow(case, rows, run.outcome, read(path/'trigger.json'))
        events = assessment['obligations']['events']
        ensure(digest(events['timed_follow']) == digest(window) and
               digest(events['speed_changes']) == digest(window['changes']) and
               events['distance_trigger_ms'] == window['distance_trigger_ms'] and
               events['leader'] == window['leader'], '原评估与同一前车的实测变速不符')
        segments = _segments(case,rows,window)
        samples = [[f['objects'][0]['speed'], f['speed'], f['clearance'], f['acceleration']] for f in rows]
        ensure(all(all(map(number,s)) for s in samples), '速度、纵向净距或加速度无效')
        return dict(scope='engineering_follow_only', acceptance=False, passed=False,
                    run_id=ident, **{k:meta[k] for k in BINDINGS if k != 'run_id'},
                    clause=case['clause'], step_ms=_STEP, last_ms=_MS, ego=meta['ego'],
                    build=meta['build'], verdict=assessment['verdict'], reason=assessment['reason'],
                    at_ms=assessment['focus_ms'], outcome=run.outcome, window=window,
                    samples=samples, segments=segments, audit=ack,
                    proof=dict(campaign=root.name, freeze=base.header_hash, archive=archive,
                               permit=assessment['permit_sha256'], dispatch=catalog.report['dispatch_sha256'],
                               case=case['case_sha256'], reviewer=catalog.evaluator['traffic_window.py'],
                               presentation=hash_file(Path(__file__))))


def read_follow(catalog, ident):
    ensure(token(ident) and getattr(catalog,'diagnostics',False) is True,
           '请用 --diagnose 打开唯一的工程实录')
    ensure(_BUSY.acquire(blocking=False), '正在核验另一份变速跟车记录')
    try:
        return _read(catalog,ident)
    except BlockingIOError as exc:
        raise ValueError('采样或写入中，不开放跟车明细') from exc
    except (OSError,AttributeError,KeyError,IndexError,ImportError,TypeError,ArithmeticError) as exc:
        raise ValueError('跟车原件、评估或控制回执缺证') from exc
    finally:
        _BUSY.release()
