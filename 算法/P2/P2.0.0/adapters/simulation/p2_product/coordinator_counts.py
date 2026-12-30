"""Read-only, run-level TAD counters. Never synthesize per-cycle timeout flags."""
from hashlib import sha256
import json
from pathlib import Path
import re

LOG = 'native-profile/log/txsim-local-service.INFO'
ROLES = {'planning': 'P2Product_Planning', 'control': 'C1Product_Control'}
MODULES = {'Ego_001-' + name for name in ROLES.values()} | {'Enviroment', 'Traffic'}
STEP = 50


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _unique(items):
    obj = dict(items)
    _require(len(items) == len(obj), 'JSON 键重复')
    return obj


def _read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=_unique)


def _bindings(root, rows):
    plan = _read(root / 'freeze.json')
    cases = plan['cases']
    _require(len({c['slot'] for c in cases}) == len(cases), '重复位置')
    slots = [(c,c['rep']) for c in cases if c['supported']]
    dispatch = (root / 'dispatch.jsonl').read_bytes()
    lines = dispatch.splitlines()
    _require(plan['step_ms'] == STEP and slots and dispatch.endswith(b'\n')
             and len(slots) == len(lines) == len(rows), '派发范围或步长不符')
    seen = set()
    for (case, rep), raw, row in zip(slots, lines, rows):
        item = json.loads(raw, object_pairs_hook=_unique)
        token = item['run_id']
        expected = dict(run_id=token, case_id=case['case_id'], repeat=rep, slot=case['slot'], cid=case['cid'])
        _require(re.fullmatch('[0-9a-f]{32}', token) and token not in seen
                 and re.fullmatch('S0[1-9]-[0-9a-f]{16}', case['case_id']) and rep == (case['slot']-1)%3+1
                 and type(item['repeat']) is int and item == expected
                 and all(row[k] == v for k, v in expected.items()), '派发身份或顺序不符')
        seen.add(token)
        run, session = root / 'runs' / token, root / 'sessions' / token
        manifest = _read(run / 'manifest.json')
        meta = manifest['snapshot']['p2_product']
        n = row['frames']
        _require(type(n) is int and n > 0 and manifest['frame_count'] == n
                 and manifest['run_id'] == manifest['request_id'] == token
                 and manifest['status'] == 'complete' and manifest['condition'] == case
                 and manifest['step_ms'] == STEP and manifest['binding']['ego'] == 'Ego_001'
                 and (meta['case_id'], meta['repeat'], meta['slot'], meta['condition_hash']) ==
                     (case['case_id'], rep,case['slot'],case['cid']),
                 '实录与场景不符 ' + token)
        members = _read(run / 'sdk-members.json')
        _require(members.keys() == ROLES.keys(), 'SDK 成员不符')
        for role, name in ROLES.items():
            member = members[role]
            version = manifest['version' if role == 'planning' else 'control']
            _require(member == _read(session / (role + '-reset.json'))
                     and member['role'] == role and member['token'] == token
                     and member['registration'] == version['id'] == name
                     and member['identity'] == plan['versions'][role], '模块重置或版本不符 ' + token)
        for path in (run / 'sdk-execution.json', session / 'control-stop.json'):
            clock = _read(path)
            _require(clock['first_sdk_ms'] == 0 and clock['steps'] == n
                     and clock['last_sdk_ms'] == STEP * (n - 1), 'SDK 步数或独立时钟不符 ' + token)
        if case['clause']=='Q26.8' and case['condition']['params'].get('freeze_clock'):
            window=_read(session/'freeze-window.json')
            clock=_read(session/'dispatch-deadlines.json')
            _require(window.get('cid')==case['cid'] and window.get('token')==token and
                     window==clock.get('clock_pause') and type(window['count']) is int
                     and 0<window['count']<n and window['at_ms']==(window['count']-1)*STEP
                     and window['end_ns']-window['begin_ns']>=2000000000,
                     '暂停条件与原生回读时钟不符')
            expected['pause_count']=window['count']
        yield dict(expected, frames=n)


def _events(text):
    """Only accept the native coordinator's own messages, not HTTP/SDK log text."""
    lines = iter(enumerate(text.splitlines(), 1))
    for line, raw in lines:
        match = re.fullmatch(r'I\d{4} [\d:.]+ +\d+ (coordinator|module_mgr)\.cc:\d+\] (.*)', raw)
        if not match:
            continue
        source, msg = match.groups()
        if source == 'module_mgr':
            if 'module status: ' in msg:
                yield line, 'member', msg
        elif msg.startswith('module status: '):
            block = [msg.removeprefix('module status: ')]
            for _, part in lines:
                block.append(part)
                if part == '}':
                    break
            yield line, 'counts', json.loads('\n'.join(block), object_pairs_hook=_unique)
        elif msg.startswith(('coordinator constructed', 'coordinator destructed',
                             '===> coordinator executing command', '<=== coordinator executing command',
                             'reseting scenario ', 'setup finish module name: ', 'total sim time: ')):
            yield line, 'command', msg.split(' >>> took ')[0]


def _delta(row, name, ids, totals, counts):
    value = counts[name]
    steps, out = value['stepCount'], value['timeOut']
    before, previous = totals.get(name, (0, 0))
    n = steps - before
    # Both ego callbacks run on the stop step. Traffic and Enviroment do not.
    _require(type(steps) is type(out) is int and value['executePeriod'] == STEP
             and n == row['frames'] - int(not name.startswith('Ego_001-'))
             and 0 <= out - previous <= n, f"{name} 计数不符，行 {row['status_line']}")
    totals[name] = steps, out
    return dict(module=name, instance=ids[name], step_count=n, time_out=out - previous,
                cumulative_steps=steps, cumulative_time_out=out)


def _parse(text, root, bindings):
    events = iter(_events(text))
    ids, totals, used, result = {}, {}, set(), []

    def take(kind, expected=None):
        line, key, value = next(events, (None, None, None))
        _require(key == kind and (expected is None or expected == value),
                 f'协调器记录缺失或顺序错误，行 {line}，预期 {expected or kind}')
        return line, value

    take('command', 'coordinator constructed.')
    for row in bindings:
        row['setup_line'], _ = take('command', '===> coordinator executing command CMD_SETUP ...')
        members = set()
        for _ in MODULES:
            line, msg = take('member')
            match = re.fullmatch(r'(added new|reuse) module status: (\S+)\(([a-f0-9-]{36})\)\.', msg)
            _require(match, f'模块注册记录不符，行 {line}')
            kind, name, instance = match.groups()
            _require(name in MODULES and name not in members, f'模块重复或未知，行 {line}')
            members.add(name)
            if kind == 'added new':
                _require(instance not in used, f'重置标识被复用，行 {line}')
                used.add(instance)
                ids[name] = instance
                totals.pop(name, None)  # Only this newly registered module starts at zero.
            else:
                _require(ids.get(name) == instance, f'复用模块身份不符，行 {line}')
        suffix = Path('sessions') / row['run_id'] / 'data/scenario/scene' / (row['case_id'] + '.sim')
        row['reset_line'], msg = take('command')
        # A build worktree may use a symlink to the same S/runs directory.
        path = msg.removeprefix('reseting scenario ').removesuffix(' ...')
        _require(msg == f'reseting scenario {path} ...' and path.endswith('/' + str(suffix))
                 and Path(path).is_absolute() and Path(path).resolve() == root / suffix,
                 f"场景或批次路径不符，行 {row['reset_line']}")
        ready = {take('command')[1] for _ in MODULES}
        _require(ready == {'setup finish module name: ' + n for n in MODULES}, '模块未全部重置')
        take('command', '<=== coordinator executing command CMD_SETUP finished: CMD_SUCCEED.')
        take('command', '===> coordinator executing command CMD_RUN ...')
        if 'pause_count' in row:
            row['pause_line'], _ = take('command', '===> coordinator executing command CMD_PAUSE ...')
            take('command', 'total sim time: ' + str(row['pause_count'] * STEP))
            take('command', '<=== coordinator executing command CMD_RUN finished: CMD_SUCCEED.')
            take('command', '<=== coordinator executing command CMD_PAUSE finished: CMD_SUCCEED.')
            row['resume_line'], _ = take('command', '===> coordinator executing command CMD_RUN ...')
        row['status_line'], counts = take('counts')
        _require(counts.keys() == MODULES, '统计模块集合不符')
        deltas = {k: _delta(row, k, ids, totals, counts) for k in sorted(MODULES)}
        row.update({role: deltas['Ego_001-' + name] for role, name in ROLES.items()})
        take('command', 'total sim time: ' + str(row['frames'] * STEP))
        take('command', '<=== coordinator executing command CMD_RUN finished: CMD_SCENARIO_STOPPED.')
        result.append(row)
    take('command', 'coordinator destructed.')
    _require(next(events, None) is None, '出现额外协调器记录')
    return result


_UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')


def _stable_instances(text, runs):
    """Require one registration per module, and one address receipt per setup.

    This is independent of the cumulative timeOut deltas. A module replacement
    can legitimately restart its counters, but cannot prove a single instance.
    """
    if not runs or not text.endswith('\n'):
        return False
    ids = {}
    observed = [{name: [] for name in MODULES} for _ in runs]
    slot = 0
    for number, raw in enumerate(text.splitlines(), 1):
        line = re.fullmatch(r'([IWEF])\d{4} [\d:.]+ +\d+ (module_mgr|registry)\.cc:\d+\] (.*)', raw)
        if not line:
            continue
        level, source, msg = line.groups()
        if 'register' not in msg and 'module status:' not in msg:
            continue
        if level != 'I':
            return False
        if source == 'module_mgr':
            match = re.fullmatch(r'(added new|reuse) module status: (\S+)\((\S+)\)\.', msg)
            if match:
                kind, name, instance = match.groups()
            else:
                match = re.fullmatch(r'got registered module (\S+) address: (\S+)', msg)
                if not match:
                    return False
                name, instance = match.groups()
                kind = 'address'
        else:
            match = re.fullmatch(r'registering module (\S+)<(\S+)> \.\.\.', msg)
            if match:
                kind = 'request'
            else:
                match = re.fullmatch(r'module (\S+)<(\S+)> registered\.', msg)
                if not match:
                    return False
                kind = 'registered'
            name, instance = match.groups()
        while slot < len(runs) and number >= runs[slot]['reset_line']:
            slot += 1
        if (slot == len(runs) or number <= runs[slot]['setup_line'] or name not in MODULES
                or not _UUID.fullmatch(instance) or instance == '00000000-0000-0000-0000-000000000000'):
            return False
        if kind == 'added new':
            if name in ids or instance in ids.values():
                return False
            ids[name] = instance
        elif ids.get(name) != instance:
            return False
        observed[slot][name].append(kind)
    for index, members in enumerate(observed):
        expected = ['reuse', 'address'] if index else ['added new', 'request', 'registered', 'address']
        if any(events != expected for events in members.values()):
            return False
    return all(row[role]['instance'] == ids['Ego_001-' + name]
               for row in runs for role, name in ROLES.items())


def summarize(state, rows):
    """Validate one complete campaign. A broken chain cannot authorize any inferred counts."""
    report = dict(status='缺证', reason='', log=LOG, sha256=None, runs=[], stable_instances=False)
    try:
        root = Path(state).resolve(strict=True)
        log = (root / LOG).resolve(strict=True)
        _require(log.parent == root / 'native-profile/log' and log.is_file(), '日志指向批次外')
        data = log.read_bytes()
        report.update(log=str(log.relative_to(root)), sha256=sha256(data).hexdigest())
        text = data.decode()
        runs = _parse(text, root, _bindings(root, rows))
        report['stable_instances'] = _stable_instances(text, runs)
        report.update(status='仅旁证', reason='协调器累计计数差分，不提供逐周期超时标志，不参与达标判定', runs=runs)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError, OverflowError) as exc:
        report['reason'] = '无法核实原生累计计数 ' + str(exc)
    return report
