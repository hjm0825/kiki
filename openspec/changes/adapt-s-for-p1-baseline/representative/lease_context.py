"""按实收序号核对跟车和月台停派的授权间隔与整机阻塞。原始判定保持不变。"""
import argparse
import json
from math import hypot

from review_index import EVIDENCE,HERE,check,digest,read,sha,source_directory

WINDOWS={1837:[(26400,27200)],4171:[(61400,65000),(65450,66050)]}
DOCK_WINDOWS={3501:[(81400,82050),(85950,87150)],3518:[(34100,34850),(149100,149900)]}


def controls(data):
    rows=data['frames']
    check(rows and all(a['ms']+50==b['ms'] for a,b in zip(rows,rows[1:])),'控制窗口错帧')
    stale,changes,denied=[],[],[]
    travel=0.
    for i,f in enumerate(rows):
        c=f['control']
        seq=c['sequence']
        check(f['receipt']['ms']==f['ms'],'执行回执与实测时刻不符')
        if not c['accepted']:
            check(i>0 and seq==c['throttle']==0 and c['brake']==1,'拒控期间缺少完整制动依据')
            denied.append(f['ms'])
            travel+=hypot(f['x']-rows[i-1]['x'],f['y']-rows[i-1]['y'])
            continue
        entry=data['requests'].get(str(seq))
        check(entry and entry['tracker'] and entry['command'],'缺少同号请求或跟踪状态')
        request,state=entry['command'],entry['tracker']
        check(all(request[k]==c[k] for k in ('throttle','brake','steer')) and
              request['ns']<=f['receipt']['ns'],'同号请求的控制量或接收次序有误')
        if state['reason']=='stale_trajectory':
            check(c['throttle']==0 and c['brake']==1,'过期轨迹制动不完整')
            stale.append(f['ms'])
        if state['reason']!=f['tracker']:
            changes.append(dict(ms=f['ms'],sequence=seq,summary=f['tracker'],matched=state['reason'],
                                status_at=state['ms'],throttle=c['throttle'],brake=c['brake']))
    keys=sorted(map(int,data['requests']))
    absent=sorted(set(range(keys[0],keys[-1]+1))-set(keys))
    return dict(start=rows[0]['ms'],end=rows[-1]['ms'],frames=len(rows),differences=changes,
                stale_braking_ms=stale,denied_ms=denied,denied_displacement_m=travel,
                not_observed_in_window=absent,digest=digest(data))


def bounds(data,start,end):
    # 每个读数有效时刻落在 [mono_ns, mono_ns+probe_ns]。取内外两窗，不插值。
    fields=data['columns']
    index=[fields.index(k) for k in ('io_full_us','cpu_some_us','mem_some_us')]
    rows=[(s[0],s[0]+s[fields.index('probe_ns')],tuple(s[k] for k in index)) for s in data['samples']]
    check(all(a<=b for a,b,_ in rows) and all(a[1]<b[0] and all(x<=y for x,y in zip(a[2],b[2]))
          for a,b in zip(rows,rows[1:])),'压力采样时序重叠或计数器倒退')
    inside=[v for v in rows if start<=v[0] and v[1]<=end]
    left=[v for v in rows if v[1]<=start]
    right=[v for v in rows if v[0]>=end]
    check(len(inside)>=2 and left and right,'未覆盖授权间隔，无法估计阻塞范围')
    return {fields[k]:[inside[-1][2][i]-inside[0][2][i],right[0][2][i]-left[-1][2][i]]
            for i,k in enumerate(index)}


def context(n,segment=0):
    lease=read(EVIDENCE/f'lease-review-{n}.json')
    d=source_directory(lease['source'])
    ck=read(EVIDENCE/f'checkpoint-R1-{d.name}.json')
    token=lease['original']
    check(digest(lease)==ck['recovery']['lease'] and ck['recovery']['slot']==n and
          ck['recovery']['original']==token and not ck['pending_attempts'],'停派凭据与关闭点不符')
    spans=lease['review']['intervals']
    check(len(spans)==(len(DOCK_WINDOWS[n]) if n in DOCK_WINDOWS else 1)
          and 0<=segment<len(spans),'授权段数或序号异常')
    span=spans[segment]
    (a,b),=[(a,b) for a,b in zip(span['grants'],span['grants'][1:])
            if b['monotonic_ns']-a['monotonic_ns']>500_000_000]
    elapsed=(b['monotonic_ns']-a['monotonic_ns'])/1e6
    check(a['enabled'] and b['enabled'] and elapsed==max(span['wall_intervals_ms']) and
          max(max(i['wall_intervals_ms']) for i in spans)==lease['review']['max_gap_ms'],'使能状态或间隔异常')
    p=d/f'pressure/{n}-{token}.json'
    pressure=read(p)
    timing=read(d/f'timing/{n}.json')
    check(pressure['token']==timing['token']==token and pressure['slot']==timing['slot']==n and
          pressure['stage']==timing['origin']==d.name and timing['manifest']==lease['entry']['manifest']
          and digest(timing)==read(d/f'timing/{n}.ready')['timing'],'性能样本身份错位')
    steps=[s for s in timing['trace'] if a['ms']<=s['at_ms']<=b['ms']]
    check(steps,'授权区间缺少时序记录')
    peak=max(steps,key=lambda s:s['total_ms'])
    check(peak['total_ms']>500 and (elapsed<lease['review']['max_gap_ms']
          or peak['at_ms']==timing['peaks']['total']['first_at']),'耗时峰值与使能间隔不同窗')
    parts=[]
    windows=[DOCK_WINDOWS[n][segment]] if n in DOCK_WINDOWS else WINDOWS[n]
    for start,end in windows:
        data=read(HERE/f'control-{n}-{start}-{end}.json')
        check(data['source']==d.name and data['slot']==n and data['token']==token and
              data['manifest']==timing['manifest'] and data['frames'][0]['ms']==start and
              data['frames'][-1]['ms']==end,'控制窗口身份或起止时刻错误')
        parts.append(controls(data))
    check([v for r in parts for v in r['denied_ms']]==[r['ms'] for r in span['frames']],'拒控步数不同')
    return dict(source=d.name,slot=n,token=token,windows=parts,grant_ms=[a['ms'],b['ms']],
                gap_ms=elapsed,pressure_sha256=sha(p.read_bytes()),
                pressure=bounds(pressure,a['monotonic_ns'],b['monotonic_ns']),step=peak)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--save',action='store_true')
    cli.add_argument('--dock',nargs='?',const=3501,type=int,choices=DOCK_WINDOWS,
                     help='复核指定月台位置两次授权超时，单独保存证据')
    args=cli.parse_args()
    document=dict(scope='按实收指令号核对跟踪状态。压力内外窗和模块耗时仅说明同窗，不推断因果。',cases=[])
    segments=[(args.dock,i) for i in range(len(DOCK_WINDOWS[args.dock]))] if args.dock else [(n,0) for n in WINDOWS]
    for n,segment in segments:
        result=context(n,segment)
        document['cases'].append(result)
        print(n,result['pressure'],[(len(s['stale_braking_ms']),s['denied_displacement_m'],
                                    s['differences']) for s in result['windows']])
    path=HERE/(f'lease-context-{args.dock}.json' if args.dock else 'lease-context.json')
    if path.exists():
        check(document==read(path),'停派时序或窗口复算变化')
    elif args.save:
        with path.open('x') as stream:
            json.dump(document,stream,ensure_ascii=False,indent=2,allow_nan=False)
            stream.write('\n')
