"""Validate Q28 storage on disposable copies. Print a JSON report, never update the evidence."""
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
from statistics import mean
import sys
import tempfile
import time

from campaign_gate import COUNTS
from campaign_metrics import from_run
from history import read_run
from pilot_stats import observations
from recording_storage import restore, seal
from retention import _usage

ROOT = Path(__file__).resolve().parents[4]
EVIDENCE = ROOT/'openspec/changes/adapt-s-for-p1-baseline/evidence/pilot'
RUNS = ROOT/'S/runs/s-q28-da05gwkj/tad-sim/runs'
DETAILED = (6, 14, 17, 22, 29)


def manifest(path):
    result = {}
    for f in path.rglob('*'):
        if f.is_symlink():
            result[f.relative_to(path)] = f.readlink()
        elif f.is_file():
            h = hashlib.sha256()
            with f.open('rb') as reader:
                for chunk in iter(lambda: reader.read(2**20), b''):
                    h.update(chunk)
            result[f.relative_to(path)] = h.hexdigest()
    return result


def check(row):
    token = row['run_id']
    source = RUNS/token
    with tempfile.TemporaryDirectory(prefix='s-storage-') as tmp:
        root = Path(tmp)
        path = root/token
        shutil.copytree(source,path,symlinks=True)
        run = read_run(root,token)
        review = json.loads((EVIDENCE/'reviews'/(token+'.json')).read_bytes())
        listing, events = run.listing(), run.events
        original = manifest(source)
        before = _usage(path)
        start = time.monotonic()
        result = seal(run,50*2**30)
        elapsed = time.monotonic()-start
        now = _usage(path)
        assert not (path/'sdk.blocks').exists()
        archived = read_run(root,token)
        assert archived.events==events and archived.listing()==listing
        for ms,expected in reversed(list(review['samples'].items())):
            packet = archived.at(int(ms),observed=True)
            assert packet['status']=='ok' and not packet['gaps'] and packet['sample_ms']==int(ms)
            assert packet['frame']['speed']==expected['speed']
        if row['slot'] in DETAILED:
            plan = json.loads((EVIDENCE/'plan.json').read_bytes())
            entry = plan['conditions'][(row['original'] or row['slot'])-1]
            assert archived.audit()['status']=='verified'
            assert {k:item['value'] for k,item in from_run(archived).items()}==row['metrics']
            assert observations(archived,entry)==row['observations']
        dest = root/'restored'/token
        dest.parent.mkdir()
        restore(path,dest)
        assert manifest(dest)==original
        return dict(slot=row['slot'],category=row['category'],run=token,bytes_before=before,
                    bytes_after=now,seconds=round(elapsed,3),samples=len(review['samples']),
                    files=len(original),**result)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('验证时请勿关闭断言')
    stats = json.loads((EVIDENCE/'statistics.json').read_bytes())
    selected = [r for r in stats['rows'] if r['slot'] in stats['verified_slots']
                and (len(sys.argv)==1 or str(r['slot']) in sys.argv[1:])]
    if not selected:
        raise ValueError('未选中审计完整的试跑位置')
    with ProcessPoolExecutor(3) as pool:
        results = list(pool.map(check,selected))
    forecast = None
    if len(results)==27:
        forecast = sum(3*n*mean(r['bytes_after'] for r in results if r['category']==cat)
                       for cat,n in COUNTS.items())
    report = dict(runs=results,estimated_runs_bytes=forecast,
                  verified_samples=sum(r['samples'] for r in results),
                  audit_and_metrics=[r['slot'] for r in results if r['slot'] in DETAILED])
    print(json.dumps(report,indent=2))
