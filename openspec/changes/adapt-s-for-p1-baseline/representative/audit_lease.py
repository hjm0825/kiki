"""只读扫描整段控制。区分处于运动的拒控、一步制停和已经停稳的拒控。"""
import argparse
from collections import Counter
from math import hypot, isfinite
import json

from review_index import HERE, EVIDENCE, check, digest, read, sha, source_directory


def windows(samples, count):
    previous = current = None
    spans = []
    stale = []
    n = 0
    for f in samples:
        t, speed, c = f['sim_ms'], f['speed'], f['control']
        check(t == f['sdk_ms'] == 50*n and all(isfinite(f[k]) for k in ('speed','x','y','acceleration')),
              '控制窗口错帧或无有效运动记录')
        n += 1
        age = c.get('lease_age') or {}
        point = dict(ms=t, x=f['x'], y=f['y'], speed=speed, accel=f['acceleration'], control=c,
                     tracker=f.get('tracker_reason'))
        if point['tracker']=='stale_state':
            if not stale or stale[-1]['last']+50!=t:
                stale.append(dict(first=t, last=t, moving=False))
            stale[-1].update(last=t, moving=stale[-1]['moving'] or
                             max(abs(speed),abs(previous['speed']) if previous else 0)>.05)
        if c['accepted']:
            if current is not None:
                current['after'] = point
                current = None
        elif current is not None or (previous is not None and
                (age.get('wall_only_expired') or age.get('confirming_renewal')
                 or max(abs(previous['speed']),abs(speed))>.05)):
            if current is None:
                current = dict(before=previous, denied=[], moving=[], braked=[], after=None)
                spans.append(current)
            current['denied'].append(point)
            if abs(speed)>.05:
                current['moving'].append(t)
            elif abs(previous['speed'])>.05:
                current['braked'].append(dict(ms=t,travel_m=hypot(f['x']-previous['x'],f['y']-previous['y'])))
        previous = point
    check(n == count and n>0, '录制帧数和控制窗口不一致')
    return spans, stale


def inspect(rec, result):
    from history import read_run
    d, token, n = source_directory(rec['source']), rec['token'], rec['slot']
    root = d/'S/runs/tad-sim/runs'
    run = read_run(root, token)
    path = EVIDENCE/f'position-{n}.json'
    if not path.is_file():
        path = d/'verified'/path.name
    entry = read(path)
    m = run.manifest
    check(run.locked and m['campaign']['slot']==n
          and entry.get('run_id',entry.get('original'))==m['run_id']==result['run_id']==token
          and m['step_ms']==50 and sha((root/token/'manifest.json').read_bytes())==rec['manifest_sha256']
          and digest(result)==entry['result_sha256']==rec['result_digest']
          and entry['archive_sha256']==rec['archive_digest'], f'{n} 运行身份、结果或归档不符')
    count = m['frame_count']
    spans, stale = windows(run.frames({'control'}), count)
    extra = []
    for span in spans:
        if not (span['moving'] or span['braked']):
            continue
        pts = [span['before'],*span['denied']]
        if span['after']:
            pts.append(span['after'])
        for pt in pts:
            v = run.at(pt['ms'], observed=True)
            f = v['frame']
            check(v['status']=='ok' and not v['gaps'] and v['sample_ms']==pt['ms']
                  and pt['control']==f['control'] and pt['speed']==f['speed'], f'{n} 拒控原帧回读')
            pt['task']=f['outputs']['applied_task']
        extra.append(span)
    return dict(slot=n, token=token, source=d.name, kind=rec['kind'], frames=count,
                platform=result['platform'], algorithm=result['algorithm'], halt=result.get('halt'),
                result=rec['result_digest'], archive=rec['archive_digest'], spans=len(spans),
                digest=digest(spans), motion=extra, stale=stale)


def audit(source, previous=None):
    from formal_archive import ReadLedger
    receipt=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    check(source_directory(source).name==receipt['source'] and not receipt['pending_attempts'], '来源未闭合')
    priors={}
    if previous:
        earlier=read(previous)
        old=read(EVIDENCE/f"checkpoint-R1-{earlier['source']}.json")
        check(earlier['records']==digest(old['records']) and len(earlier['runs'])==len(old['records']),
              '旧检查位置不完整')
        priors={r['slot']:r for r in earlier['runs']}
    with ReadLedger(source_directory(source)/'S/runs/tad-sim').transaction() as db:
        raw={n:json.loads(v) for n,v in db.execute('SELECT slot,result FROM slots WHERE result IS NOT NULL')}
    rows=[]
    for rec in receipt['records']:
        earlier=priors.pop(rec['slot'],None)
        if earlier:
            check(all(earlier[k]==rec[k] for k in ('slot','token','source','kind'))
                  and earlier['result']==rec['result_digest'] and earlier['archive']==rec['archive_digest'],
                  '拒控复核来源变化')
        rows.append(earlier or inspect(rec,raw[rec['slot']]))
        if len(rows)%50==0:
            print('已核对', len(rows), flush=True)
    check(not priors and len(rows)==len({r['slot'] for r in rows}), '旧位置缺失或重复')
    return dict(source=source,records=digest(receipt['records']), frames=sum(r['frames'] for r in rows),
                kinds=dict(Counter(r['kind'] for r in rows)),runs=rows,
                moving=[r['slot'] for r in rows if any(s['moving'] for s in r['motion'])],
                braked=[r['slot'] for r in rows if any(s['braked'] for s in r['motion'])],
                stale_motion=[r['slot'] for r in rows if any(s['moving'] for s in r['stale'])],
                investigate=[r['slot'] for r in rows if not r['halt'] and
                             (r['motion'] or any(s['moving'] for s in r['stale']))])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--previous')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    target=HERE/f'lease-{args.source}.json'
    result=audit(args.source,HERE/args.previous if args.previous else None)
    print({k:v for k,v in result.items() if k!='runs'})
    if args.save:
        if target.exists():
            check(read(target)==result,'已有核验与这次逐帧读取不同')
        else:
            with target.open('x',encoding='utf-8') as out:
                json.dump(result,out,ensure_ascii=False,allow_nan=False,indent=2)
                out.write('\n')
