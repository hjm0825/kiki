"""Q26.8 各自关闭来源的几何、加加速度和原生回放复核。只读取证，不给出通行许可。"""
import json
import math
import re

from block_review import extents, one, position
from review_index import EVIDENCE, check, digest, read, sha, source_directory, unique
from wait_retry_4259 import CID


# 两张历史票只用于同口径回归。任何其他旧位置，包括事故车，都不能套用本入口。
HISTORY = {
    4266: ('s-q11-nhbconvi', 'fb4f9762fa264a2d8ca3894b1e58ab9a'),
    4258: ('s-q11-os3mos4a', '69347929bd5d4a4c9c0efb3bd0ac90ba'),
}
ROLES = {4266: ('retest', 2, 4265), 4258: ('diagnostic', 1, None), 4267: ('retest', 3, 4259),
         **{n: ('diagnostic', n-4257, None) for n in range(4260,4265)}}
SINGLE = {*HISTORY, 4267, 4260, 4261}


def identity(doc):
    q=doc['wait']
    src,n,token=doc['source'],doc['slot'],doc['token']
    check(type(n) is int and n in ROLES and n==q['slot'] and src==q['source'] and token==q['token']
          and re.fullmatch('[0-9a-f]{32}',token) and doc['implementation']==q['implementation']
          and type(q['rep']) is int and (q['kind'],q['rep'],q['parent'])==ROLES[n],
          'Q26.8 几何复核的来源、位置、运行号、版本或关联不符')
    if n in HISTORY:
        check(HISTORY[n]==(src,token),'历史对照票与锁定原车不符')
    check(doc['concerns']==[] and ('signed_off' not in doc or doc['signed_off'] is False)
          and q['platform']=='通过' and q['triggered'] is True
          and q['source_time']['ok'] is True and q['source_time']['conflicts']==[]
          and q['source_time']['waits']==q['order']['waits'] and q['clock_pause']['status']=='resumed',
          '须先核清同车源时间、暂停和控制保护')
    return q


def dispatch(doc,ck,ticket,log):
    """票内按实际起车事件与关闭记录定位，未绑定条件可能排在诊断前。"""
    q=identity(doc)
    n,src,token=q['slot'],q['source'],q['token']
    check(ticket['out']==ck['source']==src and ticket['source']==ck['previous']!=src
          and ticket['implementation']==ck['implementation']==q['implementation']
          and ticket['stage_index']==2 and ticket['preview_only'] is False and CID in ticket['scope']
          and ck['before_after_equal'] is True and not ck['pending_attempts'] and not ck['services']
          and digest(ticket)==ck['representative']['ticket']
          and ('ticket' not in doc or doc['ticket']==digest(ticket))
          and ('previous' not in doc or doc['previous']==ck['previous']), '关段来源或票据摘要不符')
    starts=[e for e in log if e['event']=='开始']
    reads=[e for e in log if e['event']=='回读']
    row=unique(ck['records'],'slot').get(n)
    check(row and row==unique(ck['records'],'token').get(token) and row['source']==src and row['kind']==q['kind']
          and row['manifest_sha256']==q['manifest'] and row['result_digest']==q['result']
          and [x['original'] for x in ck['repair_links'] if x['retry']==n]==
              ([] if q['parent'] is None else [q['parent']]), '实录、源车或补测关联错位')
    check(ticket['queue'].count(n)==1 and len(starts)==len(reads)>0
          and ticket['next']==starts[0]['slot']
          and [(e['slot'],e['token']) for e in starts]==[(e['slot'],e['token']) for e in reads]
          and {(e['slot'],e['token']) for e in starts}==
              {(r['slot'],r['token']) for r in ck['records'] if r['source']==src},
          '派发、回读与本票归档位置不符')
    start=unique(starts,'slot')[n]
    end=unique(reads,'token')[token]
    check(start['token']==token and start['cid']==CID and start['rep']==q['rep'] and not start['recover']
          and start['ns']<end['ns'] and end['platform']==q['platform'] and end['algorithm']==q['algorithm']
          and end['audit']=='verified', '本车起止事件与平台、算法原判不符')
    if n in SINGLE:
        check(type(ticket.get('pause_after')) is int and ticket['pause_after']==1 and len(starts)==1
              and ck['last_dispatch']==starts,'独立单车票混入其他位置或末次派发错位')
    else:
        check(not SINGLE.intersection(e['slot'] for e in starts)
              and ('pause_after' not in ticket or type(ticket['pause_after']) is int
                   and len(starts)<=ticket['pause_after']), '后续诊断混入逐车验证位置或超过本票上限')
    return row


def evidence(root,q,row,run):
    """回放、原始位置凭证和本票就绪回执三方一致，任何一份缺失都不补造。"""
    n,token=q['slot'],q['token']
    proof=read(root/f'verified/position-{n}.json')
    replay=read(root/f'verified/replay-{n}.json')
    ready=read(root/f'timing/{n}.ready')
    entry=replay['entry']
    result=proof['result']
    m=run.manifest
    c=m['campaign']
    check(root.name==q['source']==entry['origin']==proof['root'] and token==proof['run_id']==result['run_id']
          ==run.run_id==m['run_id']==replay['token']==ready['token'] and n==entry['slot']==c['slot']==ready['slot']
          and c==entry['campaign']==proof['campaign'] and c['side']==0 and c['kind']==q['kind']
          and c['rep']==q['rep'] and c['cid']==m['formal']['condition_sha256']==result['condition']==CID
          and c['versions']==dict(planning='P1.0.0',control='C1.0.0')
          and run.locked and run.status=='complete' and m['events_complete'] is True
          and m['mode']=='formal' and m['step_ms']==50 and m['formal']['observation_ms']==180000
          and m['frame_count']==result['frame_count']==q['frames']
          and m['last_ms']==result['last_ms']==q['end_ms']==(q['frames']-1)*50
          and m['snapshot']['bundle_id']==replay['bundle'],'录制身份、正式条件、地图或帧数不符')
    check(digest(ready)==q['ready'] and ready['ticket']==digest(read(root/'dispatch'))
          and q['manifest']==entry['manifest']==ready['manifest']==sha((run.path/'manifest.json').read_bytes())
          and digest(proof)==replay['proof']==digest(read(EVIDENCE/f'position-{n}.json'))
          and digest(result)==entry['result']==q['result']==proof['result_sha256']
          and row['archive_digest']==entry['archive']==proof['archive_sha256']
          and digest(replay)==row['replay']==ready['replay'] and len(replay['samples'])==row['samples']
          and q['platform']==replay['platform']==result['platform'] and q['algorithm']==replay['algorithm']==result['algorithm']
          and result['locked'] is True and result['executed'] is True and result['audit']=='verified'
          and result['triggered'] is True and result['review']['triggered'] is True
          and not result.get('halt') and not result['drift'],'原判、回放、就绪或位置凭证错配')
    return result,proof,replay


def native_frames(run,proof,replay):
    """按原生播放器的地图和各原始帧复算全部关键点，不连接播放器或服务。"""
    from probes.formal_audit import timeline
    from replay_map import site_view
    from site_map import SiteMap
    mapping=timeline(proof['result'],proof)
    view=site_view(SiteMap.load(run.path.parents[1],replay['bundle']))
    native_samples(run,proof,replay,view,mapping)


def native_samples(run,proof,replay,view,mapping):
    samples=replay['samples']
    check(mapping==replay['mapping'] and set(map(str,mapping.values()))==samples.keys()
          and proof['replayed'].keys()<=samples.keys(),'回放关键帧标签、时刻或样本集合不符')
    check(view.name==run.manifest['snapshot']['map_name'],'原生地图名称不符')
    for key,expected in samples.items():
        sample=run.at(int(key),observed=True)
        frame=sample['frame']
        check(sample['status']=='ok' and not sample['gaps'] and frame
              and sample['sample_ms']==frame['sim_ms']==frame['sdk_ms']==int(key)
              and frame['world']['token']==run.run_id, f'{key} ms 原生帧缺失或串车')
        point={k:frame[k] for k in ('x','y','speed','target_speed','collision')}
        native=view.frame(sample)['ego']
        check(len(native)==3 and all(math.isfinite(u) for u in native)
              and digest(dict(point,native=list(native)))==digest(expected)
              and (key not in proof['replayed'] or proof['replayed'][key]==point),
              f'{key} ms 原始运动、原生位姿或回放记录不符')


def measure(samples,q,result,block,replay,shape):
    frames=[]
    for j,f in enumerate(samples):
        t=f['sim_ms']
        check(t==j*50==f['sdk_ms'] and all(type(f[k]) in (int,float) and math.isfinite(f[k])
              for k in ('x','y','yaw','speed','acceleration')), '运动帧有缺失、非数值或时钟不符')
        p=position(f,shape)
        frames.append((t,f['x'],f['y'],f['yaw'],f['speed'],f['acceleration'],p['front_to_fork_m'],p['within_entry']))
    check(len(frames)==q['frames']==block['frames'] and len(frames)>=2, '运动帧数不符')
    # 同原判按 (绝对值, 右端时刻) 取最大项。并列峰值保留最后一个右端。
    jerk,at=max((abs(y[5]-x[5])*20,y[0]) for x,y in zip(frames,frames[1:]))
    metric=result['metrics']['jerk']
    check((metric['value'],metric['ms'],metric['samples'])==(jerk,at,len(frames)-1)
          and replay['mapping']['metric.jerk']==at,'加加速度峰值、时刻或差分数不符')
    marks=block['marks']
    stopped,frozen=marks['stopped'],marks['freeze_frozen']
    check(block['stops'] and stopped==block['stops'][0]['confirmed_ms']
          and 0<=stopped<=frozen<=frames[-1][0] and stopped%50==frozen%50==0
          and 'left_route_A' not in marks and all('resume_ms' not in s for s in block['stops']),
          '停稳、暂停或路线变化须另核')
    after=frames[stopped//50:]
    x0,y0,yaw=after[0][1:4]
    report=dict(source=q['source'],slot=q['slot'],token=q['token'],run_result=q['result'],manifest=q['manifest'],
           frames=len(frames),samples_sha256=digest(frames),shape=shape,first_confirmed_stop_ms=stopped,freeze_ms=frozen,
           min_fork_m=min(v[6] for v in frames),max_lateral_offset_m=max(abs(v[2]-510) for v in frames),
           max_stop_delta_m=max(math.hypot(x[1]-x0,x[2]-y0) for x in after),
           max_stop_yaw_delta_rad=max(abs(x[3]-yaw) for x in after),held_speed_mps=max(abs(x[4]) for x in after),
           within_entry=sum(v[7] for v in frames),jerk_mps3=jerk,jerk_at_ms=at,applicability=result['not_applicable'],
           unauthorized=result['verdicts']['unauthorized'],replay=len(replay['samples']),block_sha256=digest(block),
           stops=block['stops'],marks=marks,signed_off=False,
           scope='锁定原件中的实测外廓与停后位姿复核。未补写授权信息，不改原判。')
    check(report['min_fork_m']>0 and report['max_lateral_offset_m']<=3
          and report['max_stop_delta_m']==report['max_stop_yaw_delta_rad']==report['held_speed_mps']==0,
          '停稳、几何或道路出现变化，须单独复核')
    return report


def inspect(doc):
    from history import read_run
    q=identity(doc)
    root=source_directory(q['source'])
    state=root/'S/runs/tad-sim'
    path=state/'runs'/q['token']
    check(path.resolve(strict=True)==path,'运行来源路径不符')
    ck=read(EVIDENCE/f'checkpoint-R1-{root.name}.json')
    ticket=read(root/'dispatch')
    raw=(root/'progress.jsonl').read_bytes()
    check(ticket==read(root/'prepare') and raw.endswith(b'\n') and sha(raw)==ck['sha256']['progress.jsonl'],
          '派发票据或原始事件摘要不符')
    row=dispatch(doc,ck,ticket,[json.loads(x) for x in raw.splitlines()])
    run=read_run(path.parent,q['token'])
    result,proof,replay=evidence(root,q,row,run)
    native_frames(run,proof,replay)
    block=one(3799,run,result['review'],replay)
    check(block['calls']==q['order']['waits'] and digest(block['pause'])==q['clock_pause']['sha256'],
          '原始等待数或暂停回执与同车复算不符')
    shape=extents(run.manifest['snapshot']['ego_geometry'])
    return measure(run.frames({'motion'}),q,result,block,replay,shape)
