"""Read-only binding from an isolated P2 campaign to S recording identifiers."""
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3

from history import read_run
from P2.adapters.simulation.scenarios import NAMES, SITE, digest


def read(path):
    return json.loads(path.read_bytes())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


# Closed lists prevent a report from selecting files outside its recording.
_ARCHIVE = ('manifest.json', 'sdk-members.json', 'sdk-execution.json', 'route.json',
            'history.db', 'sdk.blocks', 'diagnostics.blocks', 'audit.json')
_SESSION = ('planning-reset.json', 'control-reset.json', 'control-stop.json',
            'interval.json', 'native-pose.json')
_TIMERS = {'sessions/'+k+'-deadlines.json' for k in ('control', 'planning', 'dispatch')}
_ERRORS = (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError,
           RuntimeError, sqlite3.Error)


def check_route(run, reply):
    """Bind the map overlay to the vehicle and task in this recording."""
    context = run.manifest['p2_context']
    permission = reply['permission']
    require(permission['context'] == context, 'GP 授权与录制上下文不符')
    check = reply['check']
    route = reply.get('route')
    if route is None:
        require(check['ok'] is False and check.get('reason') and permission['move'] is False,
                '缺少路线或明确的拒绝回执')
        return
    header = route['header']
    require(check['ok'] is True and header['source'] == 'gp' and
            type(header.get('stamp_ms')) is int and header['stamp_ms'] >= 0 and
            header['context'] == context and header['instance'] == run.run_id,
            'GP 路线与录制上下文不符')
    points = route['samples']
    require(isinstance(points, list) and len(points) >= 2 and
            all(type(p['pose'][k]) in (int, float) and math.isfinite(p['pose'][k])
                for p in points for k in ('x', 'y')), 'GP 路线点不完整')


def interruption(run, listing):
    """Describe only the committed frame index and the observable loss range."""
    count = listing['frame_count']
    first, last = listing.get('first_ms'), listing.get('last_ms')
    step = run.manifest.get('step_ms')
    failed = run.manifest.get('failed_ms')
    notes = [str(run.outcome.get('reason') or '中断原因未记录'), f'已提交 {count} 帧']
    if count and first is not None and last is not None:
        notes.append(f'首末时刻 {first:g}–{last:g} ms')
        if step and (first > 0 or count != 1+last/step):
            # An interrupted writer may have no terminal manifest. Count holes
            # from stored frame keys only. No timeline is generated for them.
            with run.connect() as db:
                start = 0
                gaps = []
                for (stamp,) in db.execute('SELECT t FROM frames ORDER BY t'):
                    if stamp > start:
                        gaps.append(f'[{start:g}, {stamp:g})')
                    start = stamp+step
            if gaps:
                notes.append('索引缺帧区间（ms）'+'、'.join(gaps))
    if failed is not None:
        notes.append(f'写入失败时刻 {failed:g} ms')
    end = getattr(run, 'expected_last', -1)
    if step and end >= 0 and (not count or end > last):
        start = last+step if count else 0
        if start <= end:
            notes.append(f'缺少帧 {start:g}–{end:g} ms')
    notes.append('中断后的任务终点时刻未知')
    return ' · '.join(notes)


def dispatch_message(state, key, rep, token):
    """Only describe errors explicitly bound to a completed line in this log.

    A batch traceback is not an outcome. Never apply the last task's error to
    other unstarted tasks, or copy arbitrary exception text into the summary.
    """
    path = state/'progress.log'
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4_194_304:
            return None
        lines = path.read_text().splitlines(keepends=True)
    except (OSError, UnicodeError):
        return None
    if not lines or not lines[-1].endswith('\n'):
        return None
    error = lines[-1].strip()
    starts = [line for line in lines if line.startswith(('START ', 'END '))]
    if token is None:
        if not starts and error == 'ValueError: 运行期间候选版本变化':
            return '尚未派发，批次启动时发现候选版本变化', error
        return None
    event = dict(case_id=key, repeat=rep, run_id=token)
    if not starts or starts[-1].rstrip() != 'START '+str(event):
        return None
    failure = re.fullmatch(r'ValueError: TAD Sim run 调度失败 \(\d+\) '
                           r'Ego_001-P2MVP_(Planning|Control) \(\d+\) ([^\r\n]{1,240})', error)
    if failure:
        return '调度失败，'+failure[2]+'，未取得完整录制', error
    return None


class Catalog:
    def __init__(self, state):
        self.state = Path(state)
        self.freeze = read(self.state/'freeze.json')
        require(self.freeze['site'] == SITE, '场地版本不符')
        self.conditions = {c['case_id']: c for c in self.freeze['cases']}
        self.slots = [(key, rep) for key in self.conditions
                      for rep in range(1, self.freeze['repetitions']+1)]
        self._verified = {}

    def _current_hash(self, path):
        # Same-size writes can share a filesystem clock tick. Re-read the bytes
        # for every new review instead of using metadata as a content hash.
        require(not path.is_symlink() and path.is_file() and
                path.resolve().is_relative_to(self.state.resolve()),'证据路径无效 '+path.name)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def deadline_issue(self, report, item, run):
        proof=item.get('deadline_evidence')
        if not proof or proof.get('verified') is not True:
            return ''
        try:
            token=run.run_id
            summary=proof['summary']
            require(summary['run_id']==token and summary['steps']==run.manifest['frame_count']
                    and summary['source']=='linux_timerfd_sdk_and_dispatch_v1','实录身份、分母或来源失配')
            native=report['native_counters']
            log=Path(native['log'])
            matching=[r for r in native['runs'] if r['run_id']==token]
            require(len(matching)==1 and native['stable_instances'] is True and
                    digest(matching[0])==summary['counts_sha256'] and log.parent==Path('native-profile/log')
                    and self._current_hash(self.state/log)==native['sha256'],'原始调度日志或实例计数变化')
            session=self.state/'sessions'/token
            source={k:session/k for k in ('control-deadlines.json','planning-deadlines.json',
                    'dispatch-deadlines.json','control-stop.json','interval.json','service-ready.json',
                    'resume.json')}
            source['sdk-members.json']=run.path/'sdk-members.json'
            source['local_service.config']=self.state/'native-profile/sys/local_service.config'
            require(set(source)==set(summary['sha256']),'时限证据清单不完整')
            for name,path in source.items():
                require(self._current_hash(path)==summary['sha256'][name],'时限证据变化 '+name)
            for name in ('planning-reset.json','control-reset.json'):
                require(self._current_hash(session/name)==item['raw_sha256']['sessions/'+name],
                        '模块身份文件变化 '+name)
        except (OSError,KeyError,TypeError,ValueError,RuntimeError,AttributeError) as exc:
            return '时限回执须重新核对 · '+str(exc)
        return ''

    def _dispatch(self):
        path = self.state/'dispatch.jsonl'
        if not path.exists():
            return {}, '', None
        require(not path.is_symlink() and path.is_file(), '派发文件无效')
        data = path.read_bytes()
        ids = {}
        truncated = ''
        for line in data.splitlines(keepends=True):
            if not line.endswith(b'\n'):
                truncated = '末条派发中断，未确认该位置是否执行'
                break
            item = json.loads(line)
            slot = item['case_id'], item['repeat']
            token = item['run_id']
            require(type(slot[1]) is int and isinstance(token, str) and
                    re.fullmatch('[0-9a-f]{32}', token) and slot in self.slots and
                    slot not in ids and token not in ids.values(), '派发身份重复或不属于计划')
            ids[slot] = token
        return ids, truncated, hashlib.sha256(data).hexdigest()

    def dispatched(self):
        return self._dispatch()[0]

    def get(self, token):
        ids = self.dispatched()
        slot = next((slot for slot, t in ids.items() if t == token),None)
        require(slot is not None, '运行不在当前批次')
        run = read_run(self.state/'runs',token)
        m = run.manifest
        meta = m['snapshot']['p2_mvp']
        require(m['p2_context']['task'] == token == m['request_id'] == run.run_id and
                (meta['case_id'],meta['repeat']) == slot and
                m['condition'] == self.conditions[slot[0]] and
                m['binding']['ego'] == 'Ego_001' and m['snapshot']['bundle_id'] == SITE and
                all(m['binding'][r]['identity'] == self.freeze['versions'][r]
                    for r in ('planning','control')), '录制与派发的车辆、场景或版本不符')
        return run

    def verify(self, run):
        """Do not infer a valid playback from a final status or a previous run."""
        if run.status != 'complete':
            return False, {'recording':'录制中','interrupted':'录制中断'}.get(run.status,run.status)
        paths = [run.path/p for p in ('manifest.json','sdk-members.json','sdk-execution.json',
                 'history.db','sdk.blocks','diagnostics.blocks','route.json')]
        require(all(not q.is_symlink() and q.resolve().is_relative_to(self.state.resolve())
                    for q in paths), '录制文件路径不符')
        check_route(run, read(run.path/'route.json')['reply'])
        stamp = tuple((s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
                      for s in (q.stat() for q in paths))
        if (old := self._verified.get(run.run_id)) and stamp == old[0]:
            return old[1]
        audit = run.audit()
        listing = run.listing()
        result = (True, '') if (audit['status']=='verified' and listing['frame_count']>0
                and set(listing['sdk_members']) == {'planning','control'}) else (
                    False,'档案或双模块回执不完整 '+str(audit.get('gaps',[])[:2]))
        self._verified[run.run_id] = stamp, result
        return result

    def _report(self, ids, dispatch_sha):
        """Check an existing assessment separately from admission to playback."""
        path = self.state/'assessment.json'
        if not path.exists():
            return {}, {}, ''
        try:
            require(path.is_file() and not path.is_symlink(), '报告路径无效')
            payload = read(path)
            require(payload['campaign'] == self.state.name and
                    payload['freeze_digest'] == digest(self.freeze) and
                    read(self.state/'freeze.json') == self.freeze, '报告与批次冻结条件不符')
            require(payload['dispatch_sha256'] == dispatch_sha, '报告与当前派发摘要不符')
            rows = payload['runs']
            require([(r['case_id'], r['repeat'], r.get('run_id')) for r in rows] ==
                    [(k, i, ids.get((k, i))) for k, i in self.slots],
                    '报告与派发顺序或身份不符')
            return payload, {r['run_id']:r for r in rows if r.get('run_id')}, ''
        except _ERRORS as exc:
            return {}, {}, '验收报告须重新核对 · '+str(exc)

    def _check_record(self, run, result):
        r = result
        require(r['complete'] is True and r['outcome'] == run.outcome and
                r['frames'] == run.manifest['frame_count'] and
                r['last_ms'] == run.manifest['last_ms'], '报告与当前终态或录制范围不符')
        raw = r['raw_sha256']
        require(r['evidence']['archive'] == raw, '报告中的逐次原件摘要不一致')
        names = list(_SESSION)
        if self.freeze['versions']['planning'].get('interface') in ('p2-simulation-v2', 'p2-simulation-v3'):
            names.extend(('resume.json','service-ready.json'))
        session = self.state/'sessions'/run.run_id
        sources = {n:run.path/n for n in _ARCHIVE}
        sources.update({'sessions/'+n:session/n for n in names})
        require(set(raw) - _TIMERS == set(sources), '报告中的原件清单不完整')
        if 'adapters/simulation/deadline.py' not in self.freeze['versions']['sources']:
            # An older probe can have timer artifacts without a service proof.
            for name in _TIMERS.intersection(raw):
                sources[name] = session/name.split('/')[1]
        for name, path in sources.items():
            require(self._current_hash(path) == raw[name], '原件与报告摘要不符 · '+name)
        metrics = r['metrics']
        require(metrics['case_id'] == r['case_id'] and metrics['frame_count'] == r['frames'] and
                metrics['rules_sha256'] == self.freeze['gates']['rules'], '指标与场景、帧数或判据不符')
        require(r['verdict'] in ('功能符合','功能符合 · 指标缺证','功能符合 · 指标超限',
                                 '失败','未触发','缺证'), '报告判词未识别')
        if r['verdict'].startswith('功能符合'):
            require(r['expected'] is True and r['functional']['ok'] is True and
                    r['functional']['triggered'] is True and r['safety']['known'] is True and
                    r['safety']['observed'] is False and r['audit']['ok'] is True and
                    run.outcome.get('status') != 'failed', '报告判定与触发、终态或安全证据不符')

    def _present(self, item, run, result, payload):
        self._check_record(run, result)
        # Build a fresh view. Do not leak any old verdict, metrics or links if
        # the current files disagree with the report halfway through validation.
        view = dict(item)
        for key in ('verdict','reason','at_ms','evidence','deadline_evidence'):
            if key in result:
                view[key] = result[key]
        metrics = result['metrics']
        view['metrics'] = {**metrics['metrics'], **metrics['service_metrics']}
        issue = self.deadline_issue(payload, result, run)
        if 'adapters/simulation/deadline.py' in self.freeze['versions']['sources']:
            proof = result.get('deadline_evidence') or {}
            if proof.get('verified') is not True:
                issue = '独立时限回执缺证 · '+str(proof.get('error') or '无有效核验记录')
            elif proof != metrics.get('supplementary',{}).get('deadline_evidence'):
                issue = '时限回执与指标附件不符'
            elif not issue:
                hashes = proof['summary']['sha256']
                if any(result['raw_sha256'].get(k) != hashes[k.split('/')[1]] for k in _TIMERS):
                    issue = '逐次时限回执摘要与原件清单不符'
        if issue:
            view['deadline_evidence'] = dict(verified=False, error=issue,
                native_flags=(result.get('deadline_evidence') or {}).get('native_flags'))
            view['reason'] += ' · '+issue
            view['verdict'] += ' · 时限缺证'
            for key in ('planning.timeout','control.timeout'):
                mark = view['metrics'].get(key)
                if mark and mark['verdict'] == '通过':
                    view['metrics'][key] = dict(mark, value=None, verdict='缺证', reason=issue)
        if result.get('functional',{}).get('triggered') is False:
            view['reason'] = '未触发预定事件 · '+str(run.outcome.get('reason'))+' · '+view['reason']
        elif run.outcome.get('status') == 'failed':
            view['verdict'] = '失败'
            view['reason'] = str(run.outcome.get('reason'))+' · '+view['reason']
        elif result.get('safety',{}).get('observed'):
            view['reason'] = '存在安全违规 · '+view['reason']
        return view

    def _complete(self, item, run, listing, result, payload, report_issue):
        outcome = run.outcome
        failed = outcome.get('status') == 'failed'
        status = '工程实录' if self.state.name.startswith('p2-probe-') else '待核验'
        focus = {'M02':21500, 'M04':33000, 'M05':15000, 'M06':18000, 'M07':5050,
                 'M08':10000, 'M09':10000, 'M10':5000, 'M11':5000, 'M12':5000}
        end = listing['last_ms']
        item.update(complete=True, verdict='失败' if failed else status,
                    reason=outcome.get('reason') or '终态原因缺失',
                    at_ms=int(end if failed else min(focus.get(item['case_id'],3000), end)))
        if result is not None:
            try:
                return self._present(item, run, result, payload)
            except _ERRORS as exc:
                report_issue = '本次判定须重新核对 · '+str(exc)
        if report_issue:
            item['verdict'] = '失败 · 缺证' if failed else '缺证'
            item['reason'] += ' · '+report_issue
        return item

    def rows(self, *, use_assessment=True):
        try:
            ids, gap, dispatch_sha = self._dispatch()
        except _ERRORS as exc:
            # The interactive view must still explain why the list is empty.
            # Strict consumers call dispatched() and reject an ambiguous index.
            ids, gap, dispatch_sha = {}, '派发清单无法核对 · '+str(exc), None
        payload, assessed, issue = self._report(ids, dispatch_sha) if use_assessment else ({},{},'')
        if not gap and len(ids) < len(self.slots):
            recorded = self.state/'runs'
            if any(p.is_dir() and re.fullmatch('[a-f0-9]{32}',p.name) and p.name not in ids.values()
                   for p in recorded.glob('*')):
                gap = '存在未绑定的录制目录，不能确认该位置是否执行'
            elif issue:
                gap = issue
        for key, rep in self.slots:
            token = ids.get((key, rep))
            item = dict(case_id=key, repeat=rep, label=NAMES.get(key, '未知场景'), run_id=token,
                        complete=False, verdict='未执行', reason='尚未派发', at_ms=None)
            listing = None
            if key not in NAMES:
                item.update(verdict='不支持', reason='当前 P2 MVP 不支持此场景')
            elif token is None:
                if gap:
                    item.update(verdict='派发缺证', reason=gap)
                elif not ids and (message := dispatch_message(self.state, key, rep, None)):
                    item.update(reason=message[0], dispatch_error=message[1])
            else:
                try:
                    run = self.get(token)
                    listing = run.listing()
                    ok, reason = self.verify(run)
                    if ok:
                        item = self._complete(item, run, listing, assessed.get(token), payload, issue)
                    elif run.status == 'interrupted':
                        item.update(verdict='录制中断', reason=interruption(run, listing))
                    else:
                        item.update(verdict='录制缺证' if run.status != 'recording' else '录制中',
                                    reason=reason)
                except _ERRORS as exc:
                    message = dispatch_message(self.state, key, rep, token)
                    if message:
                        reason, item['dispatch_error'] = message
                    elif isinstance(exc, FileNotFoundError):
                        reason = '缺少录制清单' if Path(exc.filename or '').name == 'manifest.json' else '缺少录制文件'
                    elif isinstance(exc, (OSError, sqlite3.Error)):
                        reason = '录制文件或索引无法读取'
                    elif isinstance(exc, ValueError):
                        reason = '录制核对未通过 · '+str(exc)
                    else:
                        reason = '录制结构不完整'
                    item.update(complete=False, verdict='无完整录制', reason=reason,
                                recording_error=str(exc), at_ms=None)
                    listing = None
            if listing:
                listing['snapshot']['p2_mvp']['complete'] = item['complete']
            yield item, listing
