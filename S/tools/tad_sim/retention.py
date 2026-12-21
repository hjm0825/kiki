"""Retention metadata lives outside archives. All eligibility changes share one guard."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat


DEFAULT = dict(enabled=True,days=7,gb=20,revision=0)


@contextmanager
def guard(root):
    with (Path(root)/'.delete.lock').open('a') as file:
        fcntl.flock(file,fcntl.LOCK_EX)
        yield


def _get(root,key,default):
    file = Path(root)/'.retention.sqlite'
    if not file.exists():
        return default
    db = sqlite3.connect(file.resolve().as_uri()+'?mode=ro',uri=True)
    try:
        row = db.execute('SELECT value FROM metadata WHERE key=?',(key,)).fetchone()
        return json.loads(row[0]) if row else default
    finally:
        db.close()


def _save(root,values):
    db = sqlite3.connect(Path(root)/'.retention.sqlite')
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)')
            db.executemany('INSERT OR REPLACE INTO metadata VALUES(?,?)',
                           ((k,json.dumps(v,ensure_ascii=False,allow_nan=False)) for k,v in values.items()))
    finally:
        db.close()


def settings(root):
    return _get(root,'settings',DEFAULT.copy())


def _record(path):
    return _get(path.parent,'run/'+path.name,dict(revision=0,reason='',manual=None))


def anomaly(item):
    for flag in ('collision','failed','timeout','emergency_stop','severe','algorithm_exit'):
        if item.get(flag):
            return flag
    if item.get('status') in ('failed','timeout','emergency_stop','severe','algorithm_exit'):
        return item['status']
    if item.get('world',{}).get('script_contacts'):
        return 'script_collision'
    if item.get('control',{}).get('reason')=='timeout':
        return 'control_timeout'
    if item.get('safety_events'):
        return item['safety_events'][0]['reason']
    return ''


def protect(path,reason,ms=None):
    with guard(path.parent):
        row = _record(path)
        if not row['reason']:
            row.update(reason=reason,sim_ms=ms,manual=None,revision=row['revision']+1)
            _save(path.parent,{'run/'+path.name:row})


def state(run):
    row = _record(run.path)
    reason = row['reason']
    if run.schema==2:
        if run.manifest['status']=='recording' and run.status=='interrupted':
            reason = reason or 'writer_exit'
        if (run.sdk_error and (run.manifest.get('frame_count') or (run.path/'worker-error.log').exists())
                or 'failed_ms' in run.manifest):
            reason = reason or 'recording_error'
        if (run.path/'control-exit.json').is_file():
            reason = reason or 'control_exit'
        reason = reason or anomaly(run.outcome)
    if run.manifest.get('recording')=='locked':
        reason = reason or 'policy'
    locked = bool(reason) if row['manual'] is None else row['manual']
    return dict(locked=locked,lock_revision=row['revision'],lock_reason=reason,
                lock_ms=row.get('sim_ms'),manual_lock=row['manual'])


def _writing(run):
    from evidence_blocks import diagnostics_active
    return run.status=='recording' or diagnostics_active(run.path) or active(run.path)


def active(path):
    marker = path.parent/('.active-'+path.name)
    try:
        with marker.open('rb') as file:
            fcntl.flock(file,fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def begin(root,token):
    with guard(root):
        marker = (root/('.active-'+token)).open('xb')
        fcntl.flock(marker,fcntl.LOCK_EX)
        return marker


def end(marker,path,error):
    try:
        if error and (path/'manifest.json').is_file():
            protect(path,error)
    finally:
        marker.close()
        Path(marker.name).unlink(missing_ok=True)


def _usage(path):
    # Never follow links to shared scenes, maps, ROS logs or release packages.
    total = 0
    def fail(exc):
        raise exc
    for directory,_,files in os.walk(path,onerror=fail):
        for name in files:
            info = (Path(directory)/name).lstat()
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total


def references(root):
    refs = set()
    for folder in root.iterdir():
        if folder.is_symlink() or not re.fullmatch(r'[A-Za-z0-9_-]+',folder.name):
            continue
        try:
            m = json.loads((folder/'manifest.json').read_bytes())
        except (FileNotFoundError,NotADirectoryError):
            continue
        if not isinstance(m,dict) or m.get('run_id')!=folder.name:
            raise ValueError('无法核对录制标识及引用：'+folder.name)
        for key in ('baseline_id','parent_run_id','source_run_id'):
            if m.get(key):
                if not isinstance(m[key],str):
                    raise ValueError('录制引用无效：'+folder.name)
                refs.add(m[key])
    return refs


def clean(root,now=None):
    with guard(root):
        return _clean(Path(root),now or datetime.now(timezone.utc))


def _clean(root,now):
    from history import list_runs,read_run,_delete_guarded
    limits = settings(root)
    removed = []
    if not limits['enabled']:
        return removed
    entries = []
    for item in list_runs(root):
        if (item.get('schema')!=2 or item.get('recording') not in ('auto','locked')
                or item['locked'] or item['status'] not in ('interrupted','complete')):
            continue
        run = read_run(root,item['run_id'])
        if not run.manifest.get('retention_managed') or _writing(run):
            continue
        created = datetime.fromisoformat(item['created_utc'])
        if not created.tzinfo:
            raise ValueError('录制缺少时区')
        entries.append((created,run.run_id,_usage(run.path)))
    size = sum(row[2] for row in entries)
    entries.sort()
    while entries:
        refs = references(root)
        eligible = next((row for row in entries if row[1] not in refs),None)
        if not eligible:
            break
        created,ident,weight = eligible
        if (now-created).total_seconds()<=limits['days']*86400 and size<=limits['gb']*10**9:
            break
        entries.remove(eligible)
        run = read_run(root,ident)
        if run.locked or _writing(run):
            continue
        _delete_guarded(root,ident)
        size -= weight
        removed.append(ident)
    return removed


def change(root,body):
    from history import read_run
    root = Path(root)
    request = body.get('request_id')
    if not isinstance(request,str) or not request or len(request)>128 or type(body.get('revision')) is not int:
        raise ValueError('缺少请求编号或修订号')
    key = 'request/'+request
    with guard(root):
        prior = _get(root,key,None)
        if prior:
            if prior['body']!=body:
                raise ValueError('请求编号冲突')
            if 'reply' in prior:
                return prior['reply']
            _clean(root,datetime.now(timezone.utc))
            reply = dict(revision=body['revision']+1)
            _save(root,{key:dict(body=body,reply=reply)})
            return reply
        if set(body)=={'request_id','revision','days','gb','enabled'}:
            if type(body['enabled']) is not bool or any(type(body[k]) not in (int,float)
                    or not math.isfinite(body[k]) or body[k]<=0 for k in ('days','gb')):
                raise ValueError('保留天数和容量必须是正数')
            current = settings(root)
            name = 'settings'
            updated = dict(enabled=body['enabled'],days=body['days'],gb=body['gb'])
        elif set(body)=={'request_id','revision','run_id','locked'} and type(body['locked']) is bool:
            run = read_run(root,body['run_id'])
            if run.path.is_symlink() or run.run_id!=run.path.name:
                raise ValueError('录制标识与目录不一致')
            if not body['locked'] and run.manifest.get('campaign'):
                raise ValueError('批量录制须保持锁定')
            if not body['locked'] and _writing(run):
                raise ValueError('录制仍在写入，结束后可解锁')
            current = _record(run.path)
            name = 'run/'+run.run_id
            updated = dict(current,manual=body['locked'])
        else:
            raise ValueError('无效的留存操作')
        if current['revision']!=body['revision']:
            raise ValueError('留存修订冲突，请刷新')
        updated['revision'] = current['revision']+1
        reply = dict(revision=updated['revision'])
        cleanup = name=='settings' or not body['locked']
        _save(root,{name:updated,key:dict(body=body) if cleanup else dict(body=body,reply=reply)})
        if cleanup:
            _clean(root,datetime.now(timezone.utc))
            _save(root,{key:dict(body=body,reply=reply)})
        return reply
