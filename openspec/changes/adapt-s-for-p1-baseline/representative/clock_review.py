"""复算 1698 发车前复核被拒时的时钟依据。只读已关闭的 33 段，不签发准入或修改判定。"""
import argparse
import json
import sqlite3
from contextlib import closing

from audit_capture import audit
from history import read_run
from review_index import EVIDENCE, HERE, check, digest, read, sha, source_directory, unique

SOURCE = 's-q11-8d6mcwwv'
# 10 ms 只用于在相邻旁路采样中筛出时钟差异，既不是运行门限也不参与判定。
DISPLAY_NS = 10_000_000
WINDOWS = {1555: (25800, 26400), 1576: (36800, 37200)}


def shifts(samples):
    check(all(b[0] > a[0] for a, b in zip(samples, samples[1:])), '单调时钟倒退或重复')
    for a,b in zip(samples,samples[1:]):
        delta = (b[1]-a[1]) - (b[0]-a[0])
        if abs(delta) > DISPLAY_NS:
            yield dict(start_ns=a[0], end_ns=b[0], delta_ns=delta)


def frames(d, rec, result, shift):
    n, token = rec['slot'], rec['token']
    run = read_run(d/'S/runs/tad-sim/runs',token)
    check(run.locked and run.manifest['campaign']['slot']==n and run.run_id==token==result['run_id']
          and sha((run.path/'manifest.json').read_bytes())==rec['manifest_sha256']
          and digest(result)==rec['result_digest'], '时钟复算录制与签发结果不符')
    data = list(run.frames({'control'}))
    stamps = [v['monotonic_ns'] for v in data]
    check(len(data)==run.manifest['frame_count'] and all(
        f['sim_ms']==f['sdk_ms']==50*i for i,f in enumerate(data))
        and all(b>a for a,b in zip(stamps,stamps[1:])), '原帧时序异常')
    cpu = [(f['resources']['cpu_pct'],f['sim_ms']) for f in data if 'cpu_pct' in f['resources']]
    metric = result['metrics']['cpu_pct']
    check(max(cpu)==(metric['value'],metric['ms']) and len(cpu)==metric['samples']==len(data)-1,
          'CPU 峰值、时刻或样本量不符')
    a,b = shift['start_ns'], shift['end_ns']
    inside = [v['sim_ms'] for v in data if a<=v['monotonic_ns']<=b]
    start,end = WINDOWS[n]
    proof = read(HERE/f'control-{n}-{start}-{end}.json')
    checks = proof['frames']
    check(proof['token']==token and proof['manifest']==rec['manifest_sha256']
          and [x['ms'] for x in checks]==list(range(start,end+1,50)), '原始控制窗口身份或采样不符')
    for row in checks:
        f=data[row['ms']//50]
        check(f['control']==row['control'] and f['speed']==row['speed'] and f['control']['accepted']
              and f['tracker_reason']==row['tracker'] and row['receipt']['ms']==row['ms'], '控制原件或回执不一致')
    if n==1555:
        check(stamps[start//50]<a<b<stamps[end//50] and inside
              and all(x['speed']==0 for x in checks) and end<metric['ms'], '停车窗口或 CPU 峰值位置变化')
    else:
        check(stamps[-1]<a and not inside and start<metric['ms']<end, '跳变或峰值的相对位置变化')
    return dict(slot=n, source=d.name, token=token, shift=shift, frames=len(data),
                first_ns=stamps[0],last_ns=stamps[-1],inside_sim_ms=inside,cpu_peak=metric,
                cpu_peak_ns=stamps[metric['ms']//50],control_window=[start,end],
                accepted=len(checks),control_digest=digest(proof))


def review():
    p=source_directory(SOURCE)
    ck=read(EVIDENCE/f'checkpoint-R1-{SOURCE}.json')
    before=read(p/'before.json')
    ticket=read(p/'prepare')
    log=[json.loads(x) for x in (p/'progress.jsonl').read_bytes().splitlines()]
    hold,response,stop=log[-3:]
    cold=read(HERE/f'writer-{SOURCE}-recheck.json')
    boot=cold['boot_rechecked']
    check(before==read(p/'after.json') and not before['services'] and not ck['pending_attempts']
          and ticket['boot']==cold['boot_initial'] and boot['id']==ticket['boot']['id']
          and boot['wall']==ticket['boot']['wall']+1 and stop['reason']=='写盘原地复核未通过'
          and hold['job']['slot']==cold['next']==1698 and response['rounds']==[]
          and read(p/('writer-'+hold['nonce']+'.json'))==dict(hold=digest(hold),rejected=True)
          and cold['rejected_hold']==response['hold']==digest(hold), '开机标识、停派或冷却复查凭证不符')
    events=list(shifts([(e['ns'],round(e['wall']*1e9),) for e in log]))
    chain=audit(SOURCE)
    entries=unique(ck['records'],'slot')
    results=[]
    dbfile=p/'S/runs/tad-sim/batches.sqlite'
    check(sha(dbfile.read_bytes())==ck['sha256']['S/runs/tad-sim/batches.sqlite'], '关闭库变化')
    with closing(sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        for segment in chain['segments']:
            d=source_directory(segment['source'])
            for car in segment['cars']:
                n,token=car['slot'],car['token']
                m=read(d/'pressure'/f'{n}-{token}.json')
                check(m['columns'][:2]==['mono_ns','wall_ns'] and len(m['samples'])==car['pressure']['samples'],
                      '旁路时钟列或数量异常')
                for shift in shifts(m['samples']):
                    check(n in WINDOWS, f'需要核对新增时钟跳变 {n}')
                    result,=db.execute('SELECT result FROM slots WHERE slot=?',(n,)).fetchone()
                    results.append(frames(d,entries[n],json.loads(result),shift))
    check(sorted(r['slot'] for r in results)==sorted(WINDOWS)
          and chain['segments'][-1]['used_ns']==ck['representative']['used_ns'], '跳变集合或预算累计不符')
    return dict(source=SOURCE,boot_initial=ticket['boot'],boot_rechecked=boot,
                ledger=ck['sha256']['S/runs/tad-sim/batches.sqlite'],segments=len(chain['segments']),
                cars=chain['executed'],used_ns=ck['representative']['used_ns'],
                display_threshold_ns=DISPLAY_NS,events_this_segment=events,pressure_changes=results)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    data=review()
    file=HERE/f'clock-{SOURCE}.json'
    if args.save and not file.exists():
        with file.open('x') as out:
            json.dump(data,out,ensure_ascii=False,indent=2,allow_nan=False)
            out.write('\n')
    check(read(file)==data,'时钟复算发生变化')
    print(data['cars'],data['used_ns'],[(v['slot'],v['inside_sim_ms'],v['cpu_peak']['ms']) for v in data['pressure_changes']])
