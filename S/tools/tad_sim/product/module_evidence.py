"""Read-only SDK loading evidence and inspection of a previously scanned .tadmod."""
from contextlib import ExitStack
import fcntl
import math
import json
import re
import threading

from .archive import FinalCatalog, identity
from .contract import ensure, stamp, token

_ROLES = {'planning': ('P2Product_Planning', 'version'), 'control': ('C1Product_Control', 'control')}
_BUSY = threading.Lock()


def candidate(registry, key):
    """Do not unpack, import or execute here. S owns the verified scan and the installation."""
    from release_store import FROZEN, digest_file, identity as resolve
    ensure(token(key), '请重新扫描模块包')
    with registry.lock:
        entry = registry.candidates.get(key)
    ensure(entry is not None, '候选已失效，请重新扫描模块包')
    path, checksum, record = entry
    try:
        before = identity(path)
        resolved = resolve(record)
        ensure(resolved['version'] and resolved['role'] in _ROLES and path.suffix == '.tadmod'
               and digest_file(path) == checksum and identity(path) == before, '候选文件变化或没有具体版本')
        if resolved['frozen']:
            ensure(checksum == FROZEN[record['id']]['archive'], '原包摘要与冻结交付物不符')
    except (OSError, KeyError, TypeError) as exc:
        raise ValueError('原包或登记内容缺失，请重新扫描') from exc
    with registry.lock:
        ensure(registry.candidates.get(key) is entry, '扫描结果已改变，请重新扫描')
    return dict(identity=resolved, sha256=checksum)


def _bind(manifest, versions, inputs, members, resets):
    """Compare the actual Reset for each process against the received sidecar and freeze."""
    from p2_product.catalog import digest
    from p2_product.receipt_audit import C1_DIGEST
    from p2_product.edited import verified_control
    ident = manifest['run_id']
    if 'module_profile' in manifest['condition']:
        from p2_product.editor_origin import verify_reset
        verify_reset(manifest, inputs)
    ensure(set(members) == set(resets) == set(_ROLES) and token(ident) and
           inputs['request_id'] == ident and inputs['record'] is True and
           inputs['binding']['ego'] == inputs['p2_context']['ego'] == 'Ego_001' and
           inputs['p2_context']['task'] == ident and inputs['step_ms'] == 50 and
           set(('snapshot','scheme_id','version','control','loaded_inputs','condition')) <= inputs.keys()
           and digest(inputs) == digest({k:manifest[k] for k in inputs}), 'SDK 输入与本车的录制不符')
    expected = digest(inputs)
    for role, (registration, field) in _ROLES.items():
        sdk = members[role]
        actual = versions[role]
        ensure(stamp(sdk['pid']) and sdk['pid'] > 0 and sdk['token'] == ident and
               sdk['role'] == actual['role'] == role and sdk['registration'] == registration and
               sdk['scheme_id'] == manifest['scheme_id'] and sdk['manifest_digest'] == expected and
               digest(sdk) == digest(resets[role]) and
               digest(actual) == digest(sdk['identity']) == digest(manifest['binding'][role]['identity']) and
               digest(manifest[field]) == digest(dict(actual, id=registration)),
               role+' 的载入回执、进程、输入或版本不符')
    plan = versions['planning']
    ensure(members['planning']['pid'] != members['control']['pid'] and
           verified_control(manifest['condition'],versions,versions['control'],C1_DIGEST) and
           plan['version'] == 'P2.0.0' and
           plan['registration'] == _ROLES['planning'][0] and plan['candidate'] is True and
           re.fullmatch('[0-9a-f]{64}',plan['build_sha256']), '缺少相互独立的 P2 和冻结 C1 进程凭证')
    return expected


def _witness(frame, ms, ident, members, service):
    from p2_product.catalog import digest
    p = frame['p2']
    ctl = p['control']
    z = ctl['diagnostics']
    head = ctl['receipt']['header']
    ensure(frame['sim_ms'] == ms and p['origin'] == 'S/TAD Sim SDK + T100 simulation' and
           p['context']['task'] == head['instance'] == ident and p['context']['ego'] == 'Ego_001' and
           p['context'] == head['context'] and head['source'] == 'c1' and
           head['stamp_ms'] == z['measurement_stamp_ms'] == ms and
           head['sequence'] == z['measurement_sequence'] == z['request_seq'] == ms//50+1 and
           stamp(p['planner_pid']) and p['planner_pid'] > 0 and
           p['planner_pid'] not in {m['pid'] for m in members.values()} and
           z['origin'] == 'c1_simulation_adapter' and z['controller_pid'] == members['control']['pid'] and
           digest(z['controller']) == digest(members['control']['identity']) and
           ('engineering_edit' not in z['controller'] or
            digest(z.get('tracker_parameters')) == digest(z['controller']['effective_parameters'])) and
           z['ros_domain'] == service['domain'] and z['service'] == service['path'] and
           z['wire_version'] == service['wire_version'] and type(z['tracker_executed']) is bool and
           type(ctl['receipt']['accepted']) is bool, '实录帧的模块进程、控制参数、时钟或反馈不符')
    return dict(ms=ms, planner_pid=p['planner_pid'], controller_pid=z['controller_pid'],
                tracker_executed=z['tracker_executed'], receipt=ctl['receipt'])


def _tracker_readback(frames, n, ident, members, service, planner_pid):
    """For saved parameters, compare every C1 tracker readback including non-tracking ticks."""
    from p2_product.catalog import digest
    actual = members['control']['identity']
    parameters = actual['effective_parameters']
    ensure('engineering_edit' in actual and len(parameters) == 7 and
           actual['engineering_edit']['parameters_sha256'] == digest(parameters),
           '缺少本次编辑的 C1 七项参数摘要')
    count = executed = accepted = 0
    first_rejected = None
    for frame in frames:
        sample = _witness(frame, count*50, ident, members, service)
        ensure(sample['planner_pid'] == planner_pid, '工程实录中途更换了规划进程')
        count += 1
        executed += int(sample['tracker_executed'])
        accepted += int(sample['receipt']['accepted'])
        if not sample['receipt']['accepted'] and first_rejected is None:
            control = frame['p2']['control']
            reason = control.get('reason')
            gap = control['diagnostics'].get('lease_gap_s')
            ensure(isinstance(reason,str) and bool(reason.strip()) and
                   (gap is None or type(gap) in (int,float) and math.isfinite(gap) and gap > 0),
                   '控制拒绝原因或续期间隔无效')
            first_rejected = dict(ms=sample['ms'],reason=reason,lease_gap_s=gap)
    ensure(count == n > 0, '实装参数回读帧数不符')
    return dict(frames=count, tracker_frames=executed, accepted_frames=accepted, first_rejected=first_rejected,
                planner_pid=planner_pid, controller_pid=members['control']['pid'],
                parameters_sha256=digest(parameters))


def _read(catalog, ident):
    from p2_product.catalog import Catalog, RECORD_FILES, digest, hash_file, read, secure
    from p2_product.scenarios import S
    from p2_product.assessment import service_proof
    from .live import LiveCatalog
    base = catalog.inner if type(catalog) is FinalCatalog else catalog
    if type(catalog) is LiveCatalog:
        with catalog.activity:
            base = catalog.bindings.get(ident)
    ensure(type(base) is Catalog and not getattr(catalog,'diagnostics',False),
           '请选择本工作台的 P2 工程实录或独立正式批次')
    root = base.state
    runs = (S/'runs').resolve(strict=True)
    formal = base.freeze['acceptance']
    kind = 'batch' if formal else 'probe'
    ensure(type(formal) is bool and root.parent == runs and root.resolve(strict=True) == root and
           re.fullmatch('p2-product-'+kind+'-[a-zA-Z0-9_-]+', root.name), '批次范围与实录类型不一致')
    path = root/'runs'/ident
    session = root/'sessions'/ident
    with ExitStack() as stack:
        for lock, scope in ((runs/'.p2-performance.lock',runs),(runs/'.p2-mvp.lock',runs),
                            (path/'.writer',root)):
            fd = stack.enter_context(secure(lock,scope).open('rb'))
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        scene = session/'data/scenario/scene'
        ensure(scene.resolve(strict=True) == scene and path.resolve(strict=True) == path, '目录被替换')
        sidecars = list(scene.glob('*.t100.json'))
        ensure(len(sidecars) == 1, '无唯一的 SDK 输入原件')
        sidecar, = sidecars
        files = [root/k for k in ('active.json','freeze.json','dispatch.jsonl')]
        evidence = [path/k for k in (*RECORD_FILES,'audit.json')]
        files += evidence + [sidecar] + [session/k for k in ('planning-reset.json','control-reset.json',
                                                             'service-ready.json','interval.json',
                                                             'resume.json','control-stop.json')]
        if formal:
            files.append(root/'assessment.json')
        def signatures():
            return tuple(identity(secure(f,root)) for f in files)
        before = signatures()
        ensure(read(root/'active.json')['token'] is None and hash_file(base.file) == base.header_hash and
               digest(read(base.file)) == digest(base.freeze), '批次未结束或冻结信息已变化')
        run = catalog.get(ident)
        m = run.manifest
        origin = None
        if 'module_profile' in m['condition']:
            from p2_product.editor_origin import verify as verify_origin
            origin = verify_origin(base.freeze,root.name,ident,m)
        meta = m['snapshot']['p2_product']
        n = m['frame_count']
        ensure(run.status == 'complete' and not run.sdk_error and stamp(n) and n > 0 and
               m['last_ms'] == (n-1)*50 and run.path == path and base.verify(run)[0],
               '仅支持已核对的完整双模块实录')
        members = read(path/'sdk-members.json')
        resets = {role:read(session/(role+'-reset.json')) for role in _ROLES}
        inputs = _bind(m, base.freeze['versions'], read(sidecar), members, resets)
        hashes = {file.name:hash_file(file) for file in evidence}
        if formal:
            matches = [r for r in read(root/'assessment.json')['runs'] if r.get('run_id') == ident]
            ensure(len(matches) == 1 and matches[0]['slot'] == meta['slot'] and
                   matches[0]['complete'] is True and matches[0]['archive'] == hashes,
                   '本次实录与原评估的原件摘要不一致')
        sdk = read(path/'sdk-execution.json')
        stop = read(session/'control-stop.json')
        audit = read(path/'audit.json')
        first = sdk['first_sdk_ms']
        timing = dict(steps=n,first_sdk_ms=first,last_sdk_ms=first+m['last_ms'])
        ensure(stamp(first) and sdk['sdk'] == 'v1.0.0' and sdk['task_start_ms'] == 0 and
               sdk['native_reset']['loaded_inputs'] == m['loaded_inputs'] and
               all(sdk[k] == stop[k] == v for k,v in timing.items()) and
               stop['pid'] == members['control']['pid'] and stop['service_error'] is None and
               stop['ros_requests'] == n and stop == audit['control_sdk'] and audit['frames'] == n and
               audit['status'] == 'complete' and audit['audit']['status'] == 'verified', 'SDK 调度或控制服务缺证')
        ticks = sorted({0,min(50,m['last_ms']),m['last_ms']})
        frames = [run.at(t)['frame'] for t in ticks]
        ready = service_proof(base,run,frames)
        witnesses = [_witness(f,t,ident,members,ready) for f,t in zip(frames,ticks)]
        ensure(len({x['planner_pid'] for x in witnesses}) == 1, '首尾规划进程不一致')
        proof = dict(campaign=root.name,freeze=base.header_hash,archive=hashes,input_digest=inputs,
                     resets={role:hash_file(session/(role+'-reset.json')) for role in _ROLES},
                     service=ready,control_stop=stop)
        if origin is not None:
            proof['module_receipt'] = origin
            proof['tracker_readback'] = _tracker_readback(
                run.frames(), n, ident, members, ready, witnesses[0]['planner_pid'])
        result = dict(run_id=ident,**{k:meta[k] for k in ('slot','repeat','case_id','condition_hash',
                    'build','ego','acceptance')}, members=members, proof=proof,
                    sdk=sdk['sdk'],frames=n,last_ms=m['last_ms'],witnesses=witnesses,
                    **({'module_profile':m['condition']['module_profile']} if 'module_profile' in m['condition'] else {}))
        if origin is not None and not formal:
            # Independent timing evidence cannot change either the load proof or the verdict.
            try:
                from .storage_audit import inspect_run
                proof['storage'] = inspect_run(run, result)
            except (ValueError, ImportError) as exc:
                proof['storage'] = dict(scope='engineering_storage_only', unavailable=str(exc))
        catalog.get(ident)
        ensure(signatures() == before and list(scene.glob('*.t100.json')) == sidecars,
               '核验期间原件变化，请重新打开')
        return result


def loaded(catalog, ident):
    ensure(token(ident), '无效的运行号')
    ensure(_BUSY.acquire(blocking=False), '正在核对模块载入，请稍后重试')
    try:
        return _read(catalog, ident)
    except BlockingIOError as exc:
        raise ValueError('采样或写入期间无法复核模块载入') from exc
    except (OSError, AttributeError, KeyError, IndexError, ImportError, TypeError, ArithmeticError) as exc:
        raise ValueError('SDK 载入或原始帧证据缺失，无法确认实际版本') from exc
    finally:
        _BUSY.release()
