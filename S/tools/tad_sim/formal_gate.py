"""Q28 正式准入的历史证据。只读原档，触发复核不改写原始台账的待判定结论。"""
from collections import Counter
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import threading

from campaign_gate import COUNTS, review_platform, rule_issues
from editor_scenes import EditorScenes
from history import read_run
from module_binding import digest
from pilot import BUNDLE, CHECKS, INITIAL, PLAN, check_plan, geometry, selected, validate
from probes.pilot_stats import fingerprint
from release_store import digest_file
from retention import _writing
from site_map import SiteMap

# 锁定本次批准的原件及已逐档审计的字节清单，绝不接受由运行请求提交的新摘要。
ARCHIVE = 'e0e3abccb0e9b94fcde3cfe486566471433da291a564c3f006b1c9d9a9cacb56'
REVIEWS = '8d47c673ead39a3dc6cf60c97c5349357488fbdf65d33a1b290b1f1902537dac'
RULES = '5ca9f3692ec7ffc618563ebd9405d27280aebc54073106399a63a7b891d8faf6'
RETESTS = {28: 19, 29: 27}
FIRST = 'S/runs/s-q18-tohmrtp7/tad-sim'
PILOT = 'S/runs/s-q28-da05gwkj/tad-sim'
DOCS = 'openspec/changes/adapt-s-for-p1-baseline/evidence'
SOURCE = 'formal-source.json'
_cache = {}
_lock = threading.Lock()


def _require(ok, message):
    if not ok:
        raise ValueError('正式采集前置核验失败 · '+message)


def _load(path):
    return json.loads(path.read_bytes())


def configure(state, repo):
    """只在新隔离目录记录证据根路径，不能由 HTTP 上传审定结论。"""
    repo = Path(repo).resolve(strict=True)
    state = Path(state).resolve(strict=True)
    if state.is_relative_to(repo):
        _require(re.fullmatch(r'S/runs/s-q11-[a-z0-9_]{8}/S/runs/tad-sim',
                              str(state.relative_to(repo))), '禁止写入原运行库')
        before = state.parents[2]/'before.json'
        _require(before.is_file() and not before.is_symlink()
                 and not (state/'batches.sqlite').exists(), '必须是新建的正式隔离目录')
    with (state/SOURCE).open('x') as out:
        json.dump(dict(repo=str(repo)), out)


def _source(state):
    path = Path(state)/SOURCE
    _require(path.is_file() and not path.is_symlink(), '缺来源')
    repo = Path(_load(path)['repo'])
    _require(repo.is_absolute() and repo.resolve(strict=True)==repo, '来源路径')
    return repo


_Q18_CACHE=frozenset(('4f25a123028290078e61b94bc2979efe','58a6af75d8a2b31eb8becff34152b87e',
                      'b3eb446f42a8c3c423ff7fe7db533e4d'))
_CACHE_BYTES='fd4c9fda9cd3f9ae7c962b0ddf37232294d55580e1aa165aa06129b8549389eb'


def _checked_cache(file):
    # 只处理已核查的三个只读归档。时间戳可被 SQLite 的只读访问刷新，仍核验文件身份和全部字节。
    wal=file.with_name('history.db-wal')
    _require(not file.is_symlink() and file.stat().st_size==32768 and wal.is_file()
             and not wal.is_symlink() and wal.stat().st_size==0 and digest_file(file)==_CACHE_BYTES,
             '首测共享索引内容或 WAL 有变化')
    return _CACHE_BYTES


def _inventory(repo):
    # 只监视准入所依赖的原件。报告目录后续还要追加，不能把新正式记录算作漂移。
    roots = [repo/FIRST/k for k in ('runs','maps','sites','campaign-evidence','scene-snapshots')]
    roots += [repo/PILOT/k for k in ('runs','sites','scene-snapshots','batches.sqlite')]
    roots += [repo/DOCS/k for k in ('pilot/reviews','pilot/archive.json','pilot/plan.json',
             'pilot/thresholds-draft.json','pilot/thresholds-review.md','pilot/thresholds-review-data.json',
             'conditions/plan.json.gz','formal/rules.json','formal/thresholds-approval.json')]
    stats = []
    for root in roots:
        _require(root.resolve(strict=True)==root, '原件路径已改变')
        for f in [root, *sorted(root.rglob('*'))]:
            s = f.lstat()
            if f.is_symlink():
                _require(f.resolve(strict=True).is_relative_to(root), '归档链接越界')
            if (f.name=='history.db-shm' and f.parent.name in _Q18_CACHE and
                    f.parent.parent==repo/FIRST/'runs'):
                stats.append((str(f),s.st_dev,s.st_ino,s.st_size,'Q18 原字节',_checked_cache(f)))
            else:
                stats.append((str(f),s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns))
    _require(not any((repo/PILOT/('batches.sqlite'+suffix)).exists()
                     for suffix in ('-wal','-shm','-journal')), '试跑台账未关闭')
    return stats


def _stamp(repo):
    return digest([ARCHIVE, REVIEWS, RULES, PLAN, CHECKS, _inventory(repo)])


def check_stamp(state, evidence):
    """SDK 启动时与已核验的活动批次凭据对照，绝不重新签发凭据。"""
    try:
        _require(_stamp(_source(state))==evidence, '准入原件已变化')
    except (OSError, TypeError, KeyError) as exc:
        raise ValueError('准入原件缺失') from exc


def _rules(docs):
    rules = _load(docs/'formal/rules.json')
    issues = rule_issues(rules.get('metrics'))
    _require(not issues and digest(rules)==RULES, '门限不符 '+', '.join(issues))
    auth = docs/'formal/thresholds-approval.json'
    _require(rules['approval']==dict(file=auth.name, sha256=digest_file(auth)), '门限审定摘要')
    record = _load(auth)
    _require(record['approved'] is True and record['user_confirmation'] and record['reviewed_at']
             and record['metrics_digest']==digest(rules['metrics'])
             and record['version']==rules['version'], '用户审定记录')
    for name, sha in record['sources'].items():
        _require(digest_file(docs/'pilot'/name)==sha, '审定原稿 '+name)
    return dict(rules, pilot=record['pilot'])


def _platform(src):
    # 原首测归档保留 SQLite WAL 与共享内存文件。所有 SQLite 操作均在临时副本内。
    with tempfile.TemporaryDirectory(prefix='q18-review-') as temp:
        for key in ('runs','maps','sites','campaign-evidence','scene-snapshots'):
            shutil.copytree(src/key, Path(temp)/key, symlinks=True)
        _require(review_platform(Path(temp))==CHECKS, '首测七项')


def _trigger(run, report, condition):
    """对照逐帧报告与原始关键帧，仅认定条件实际发生，不认定算法合格。"""
    marks = report['frames']
    cat, p = condition['category'], condition['params']

    def sample(ms):
        packet = run.at(ms, observed=True)
        _require(packet['status']=='ok' and not packet['gaps'] and packet['sample_ms']==ms
                 and packet['frame']['sdk_ms']==ms, '关键帧 '+str(ms))
        return packet['frame']

    _require(report['triggered'] is True and marks['last']==run.manifest['last_ms']
             and marks['dispatch']==sample(marks['dispatch'])['task_start_ms'], '任务派发或触发')
    if cat in ('S01','S02','S03'):
        actors = {o['native_id']:o for o in sample(0)['objects']}
        barriers = [b['command'] for b in run.manifest['snapshot']['barriers']]
        ok = (barriers and len(actors)==len(barriers)
              and all(actors[b['id']][k]==b[k] for b in barriers
                      for k in ('x','y','yaw','length','width','height'))
              and sample(marks['visible'])['observation']['capture']['ids'])
    elif cat=='S04':
        front, = sample(0)['objects']
        ok = (front['kind']=='vehicle' and abs(front['speed']-p['front_mps'])<1e-6
              and abs(report['gap_initial_m']-p['gap_m'])<.001 and marks['last']==90000)
    elif cat=='S05':
        start = marks['entered']
        visit = sample(start)['world']['permits']['visits']['A']
        times = [] if p['mode']=='none' else [start+p['delay_s']*1000]
        ok = (visit['entry']=='entry1' and visit['stop']=='A1' and visit['entered_ms']==start
              and [v['sent_ms'] for v in report['sends']]==times
              and all(sample(t)['world']['permits']['sends']==report['sends'] for t in times))
    elif cat=='S06':
        b = sample(marks['parallel'])['pilot_business']
        ok = b['parallel'] and b['input_m']==p['clearance_m']
    elif cat=='S07':
        b = sample(marks['target'])['pilot_business']
        ok = b['active'] and b['target'] and abs(b['measured_m']-p['clearance_m'])<.001
    elif cat=='S08':
        t = marks['removed']
        frame = sample(t)
        clock = frame['world']['clearances']['q26_clear']
        ok = (clock['confirmed_ms']+p['clear_after_ms']==t==clock['trigger_ms']
              and sample(t-50)['objects'] and not frame['objects']
              and sample(marks['empty'])['observation']['state']=='empty')
    elif cat=='S09':
        start, end = marks['interrupted'], marks['recovered']
        ok = (end-start==round(p['duration_s']*1000)
              and all(sample(t)['observation']['state']=='interrupted' for t in range(start,end,50))
              and sample(end)['observation']['recovered_delivery_ms']==end)
    else:
        ok = False
    _require(ok, '触发证据 '+cat)


def _verify_run(root, plan, job, original, report, site):
    from batch_runtime import reference
    row = plan['conditions'][original-1]
    result, token = job['result'], job['result']['run_id']
    run = read_run(root/'runs', token)
    m = run.manifest
    ref = dict(reference(dict(job,versions=INITIAL)),scene_id=row['id'],revision=row['revision'],
               defaults_revision=row['defaults_revision'])
    _require(job['data']==row and job['cid']==digest(row) and job['rep']==1 and job['side']==0
             and job['kind']==('original' if original==job['slot'] else 'retest')
             and report['run_id']==token==m['request_id'] and report['slot']==job['slot']
             and report['cid']==job['cid'] and report['kind']==job['kind']
             and m['mode']=='pilot' and m['campaign']==ref and 'q18' not in m, '试跑位置或身份')
    snap = dict(m['snapshot'])
    sealed = snap['scene_digest']
    snap['scene_digest'] = snap.pop('native_scene_digest')
    scene = EditorScenes(root/'desktop/userdata',root/'scene-snapshots').restore(sealed)
    _require(report['scene']==sealed and scene.configuration==dict(schema=2,snapshot=snap,binding=m['binding'])
             and row['checked']==[digest([m['binding'],snap])], '归档场景与绑定')
    geometry(site,row['condition'])
    cfg = validate(snap,m['binding'],row['condition'])
    _require(m['pilot']==report['config']==dict(cfg,plan=digest(plan),admission=CHECKS), '试跑条件')
    listing = run.listing()
    params = _load(run.path/'module-readback.json')
    _require(params['token']==token and not params['differences']
             and all(params['parameters'][k]==v for role in INITIAL for k,v in m['binding'][role]['values'].items())
             and listing['selected']==INITIAL and set(listing['sdk_members'])==set(INITIAL), '实际模块与参数')
    _require(run.locked and run.status=='complete' and not _writing(run) and m['recording']=='locked'
             and m['record'] and m['events_complete'] and result['locked'] and result['executed']
             and m['frame_count']==report['count']==result['frame_count'], '录制或审计')
    if job['slot'] in RETESTS.values():
        _require(result['audit']==report['audit']=='missing' and report['gaps']==result['gaps']
                 and result['gaps'] and all(g['channel']=='diagnostics' for g in result['gaps']), '原始缺步')
        return False
    _require(result['audit']==report['audit']=='verified' and not report['gaps']
             and not result.get('gaps') and not result.get('halt'), '完整试跑证据')
    _trigger(run,report,row['condition'])
    return True


def _trials(root, docs, batch):
    from campaign import Ledger
    archive = docs/'pilot/archive.json'
    _require(digest_file(archive)==ARCHIVE, '试跑档案清单')
    checks = _load(archive)
    table = root/'batches.sqlite'
    _require(digest_file(table)==checks['ledger_sha256'], '试跑台账')
    with closing(sqlite3.connect(table.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.row_factory = sqlite3.Row
        b = db.execute('SELECT * FROM batches WHERE id=? AND stage="pilot"',(batch,)).fetchone()
        _require(b and json.loads(b['rules'])==dict(evidence=CHECKS,plan=b['config']), '试跑准入')
        plan = Ledger._read(db,b['config'])
        jobs = Ledger._positions(db,batch)
        _require(dict(db.execute('SELECT slot,original FROM retests'))==RETESTS, '同条件复测')
    check_plan(plan)
    _require(plan==_load(docs/'pilot/plan.json') and selected(docs/'conditions/plan.json.gz')
             ==[r['condition'] for r in plan['conditions']], '冻结试跑计划')
    reports = {p.stem:_load(p) for p in (docs/'pilot/reviews').glob('*.json')}
    _require(digest(reports)==REVIEWS and len(jobs)==len(reports)==29, '逐帧复核报告')
    site = SiteMap.load(root,BUNDLE)
    valid = {}
    for job in jobs:
        token = job['result']['run_id']
        slot = job['slot']
        original = RETESTS.get(slot,slot)
        # 归档清单绑定已全量审计的原始字节。校验通过后才相信对应的逐帧复核与缺帧报告。
        _require(fingerprint(root/'runs'/token)==checks['fingerprints'][token], '试跑录制摘要 '+token)
        if _verify_run(root,plan,job,original,reports[token],site):
            valid[job['data']['frozen_cid']] = job['data']['category']
    _require(Counter(valid.values())==dict.fromkeys(COUNTS,3), '每类须有三个独立有效条件')
    return len(valid)


def review(state):
    """每进程首次准入复核原件，续派只接受未改变的原件。同一批次不得热换依据。"""
    with _lock:
        try:
            repo = _source(state)
            stamp = _stamp(repo)
            if repo not in _cache:
                docs = repo/DOCS
                rules = _rules(docs)
                verified = _trials(repo/PILOT,docs,rules['pilot'])
                _platform(repo/FIRST)
                check_stamp(state,stamp)
                _cache[repo] = dict(rules, evidence=stamp, platform=CHECKS, plan_sha256=PLAN,
                                    verified=verified, retests=len(RETESTS))
            _require(_cache[repo]['evidence']==stamp,'前置依据漂移')
            return deepcopy(_cache[repo])
        except (KeyError, IndexError, TypeError, OSError, sqlite3.Error) as exc:
            raise ValueError('缺少正式采集前置依据或文件损坏') from exc
