"""两张正常关闭的 Q26.8 单车票专用。逐帧复算几何、停车后位姿和加加速度。"""
import argparse
import json
import math

from block_review import position, extents, one
from review_index import HERE, EVIDENCE, source_directory, read, sha, digest, check


def inspect(src):
    from history import read_run
    root = source_directory(src)
    doc=read(HERE/f'wait-car-{src}.json')
    q=doc['wait']
    n=doc['slot']
    check({4266: 's-q11-nhbconvi', 4258: 's-q11-os3mos4a'}.get(n) == src == doc['source'] == q['source']
          and n == q['slot'] and q['triggered'] is True and q['source_time']['ok'] and not doc['concerns'],
          '只复核具备完整时序回执的两张正常单车票')
    token=doc['token']
    proof=read(EVIDENCE/f'position-{n}.json')
    replay=read(root/f'verified/replay-{n}.json')
    r=proof['result']
    check(proof==read(root/f'verified/position-{n}.json') and q['result']==digest(r) and n==doc['slot'] and r['run_id']==token==replay['token'], '逐帧复算与锁定凭证、帧序或加加速度不符')
    run=read_run(root/'S/runs/tad-sim/runs',token)
    check(run.locked and sha((run.path/'manifest.json').read_bytes())==q['manifest'], '逐帧复算与锁定凭证、帧序或加加速度不符')
    shape=extents(run.manifest['snapshot']['ego_geometry'])
    v=one(3799,run,r['review'],replay)
    check(v['frames']==q['frames'] and v['calls']==q['order']['waits'], '逐帧复算与锁定凭证、帧序或加加速度不符')
    frames=[]
    for j,f in enumerate(run.frames({'motion'})):
        t=f['sim_ms']
        check(t==j*50==f['sdk_ms'], '逐帧复算与锁定凭证、帧序或加加速度不符')
        p=position(f,shape)
        frames.append((t,f['x'],f['y'],f['yaw'],f['speed'],f['acceleration'],p['front_to_fork_m'],p['within_entry']))
    check(len(frames)==q['frames'] and all(math.isfinite(v) for r0 in frames for v in r0), '逐帧复算与锁定凭证、帧序或加加速度不符')
    jerk,at=max((abs(y[5]-x[5])*20,y[0]) for x,y in zip(frames,frames[1:]))
    metric=r['metrics']['jerk']
    check((metric['value'],metric['ms'],metric['samples'])==(jerk,at,len(frames)-1), '逐帧复算与锁定凭证、帧序或加加速度不符')
    stopped=v['marks']['stopped']
    frozen=v['marks']['freeze_frozen']
    x0,y0,yaw=frames[stopped//50][1:4]
    after=frames[stopped//50:]
    a=dict(source=src,slot=n,token=token,run_result=q['result'],manifest=q['manifest'],frames=len(frames),
           samples_sha256=digest(frames),shape=shape,first_confirmed_stop_ms=stopped,freeze_ms=frozen,
           min_fork_m=min(v[6] for v in frames),max_lateral_offset_m=max(abs(v[2]-510) for v in frames),
           max_stop_delta_m=max(math.hypot(x[1]-x0,x[2]-y0) for x in after),max_stop_yaw_delta_rad=max(abs(x[3]-yaw) for x in after),
           held_speed_mps=max(abs(x[4]) for x in after),within_entry=sum(q[7] for q in frames),
           jerk_mps3=jerk,jerk_at_ms=at,applicability=r['not_applicable'],unauthorized=r['verdicts']['unauthorized'],
           replay=len(replay['samples']),block_sha256=digest(v),stops=v['stops'],marks=v['marks'],signed_off=False,
           scope='锁定原件中的实测外廓与停后位姿复核。未补写授权信息，不改原判。')
    check(a['min_fork_m']>0 and a['max_lateral_offset_m']<=3
          and a['max_stop_delta_m']==a['max_stop_yaw_delta_rad']==a['held_speed_mps']==0
          and 'left_route_A' not in v['marks'] and all('resume_ms' not in s for s in v['stops']),
          '停稳、几何或道路出现变化，须单独复核')
    return a


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('--check', action='store_true')
    args = p.parse_args()
    d = inspect(args.source)
    if args.check:
        check(digest(d) == digest(read(HERE/f'wait-geometry-{args.source}.json')), '几何复算不一致')
        print(d['source'], d['slot'], d['frames'], digest(d))
    else:
        print(json.dumps(d, ensure_ascii=False, indent=2, allow_nan=False))
