"""S04 横穿。用锁定的外廓、速度和每帧位置分别求恢复运动、目标清空与整车通行时刻。"""
import argparse
from collections import Counter
from contextlib import closing
import json
import math
import sqlite3
from types import SimpleNamespace

from review_index import HERE, EVIDENCE, check, read, sha, digest, source_directory, unique


def movement(rows):
    """已起步后连续不超过 0.05 m/s 满一秒才算一次停稳。末尾可能未恢复。"""
    moving=False
    stops=[]
    start=None
    for index,row in enumerate(rows):
        t=row['ms']
        check(type(t) is int and t==50*index and math.isfinite(row['speed']),'时序或实速错误')
        if abs(row['speed'])>.05:
            moving=True
            if start is not None and t-start>1000:
                stops[-1]['resume_ms']=t
            start=None
        elif moving:
            start=t if start is None else start
            if t-start==1000:
                stops.append(dict(low_ms=start,confirmed_ms=t))
    return stops


def geometry(frame,axis,shape):
    from adapter.editable_world import box,ego_box
    ego=axis.local(SimpleNamespace(**{k:frame[k] for k in ('x','y','yaw','speed')}))
    actor,=frame['objects']
    target=axis.local(SimpleNamespace(**actor))
    polygon=box(dict(actor,x=target.x,y=target.y,yaw=target.yaw))
    body=ego_box(ego,shape)
    y=[b for a,b in polygon]
    distance=min(a for a,b in polygon)-max(a for a,b in body)
    rear=min(a for a,b in body)-max(a for a,b in polygon)
    check(all(math.isfinite(m) for m in (*y,distance,rear)),'外廓无效')
    return dict(ms=frame['sim_ms'],speed=frame['speed'],id=str(actor['id']),
                occupied=min(y)<=1.5 and max(y)>=-1.5,front=distance,rear=rear)


def times(rows,details):
    check(len(rows)==details['observed_frames'] and rows and
          {v['id'] for v in rows}=={details['interaction']['leader']},'帧数或目标不符')
    def first(test):
        return next((v['ms'] for v in rows if test(v)),None)
    enter=first(lambda v:v['occupied'])
    free=first(lambda v:v['ms']>=enter and not v['occupied']) if enter is not None else None
    front=first(lambda v:v['front']<=0)
    rear=first(lambda v:v['rear']>0)
    conflict=first(lambda v:v['occupied'] and v['front']<=0 and v['rear']<=0)
    observed=dict(first_conflict=enter,first_free=free,first_ego_cross=front,
                  first_rear_clear=rear,crossing_occupied=conflict)
    check(all(t==details['interaction'][k] for k,t in observed.items()),'几何复算与回读不同')
    stops=movement(rows)
    check(stops==[{k:v for k,v in m.items() if k in ('low_ms','confirmed_ms','resume_ms')}
                   for m in details['stops']],'停稳或恢复时刻与录制不同')
    trigger=details['trigger_ms']
    relevant=[]
    for stop in stops:
        if trigger is None or free is None or stop['confirmed_ms']<trigger or stop['low_ms']>free:
            continue
        t=stop.get('resume_ms')
        value=dict(stop)
        if t is not None:
            sample=rows[t//50]
            value.update(resume_minus_clear_ms=t-free,front_gap_m=sample['front'],speed=sample['speed'],
                         occupied_at_resume=sample['occupied'])
        relevant.append(value)
    return dict(observed,trigger=trigger,stops=stops,related=relevant,
                enter_minus_clear_ms=front-free if front is not None and free is not None else None,
                series=digest(rows))


def drive_window(window, start, end):
    """按执行帧查正油门。另列命令源戳、跟踪回执和实际速度，避免把三者当成同一时刻。"""
    frames=window['frames']
    check([f['ms'] for f in frames]==list(range(start,end+1,50)) and 0<=start<end
          and start%50==end%50==0,'漏检或清空窗口缺帧')
    drives=[]
    for f in frames:
        c=f['control']
        check(c['accepted'] and all(math.isfinite(v) for v in
              (f['x'],f['y'],f['speed'],c['throttle'],c['brake'],c['steer'])),'窗口有拒控或非有限值')
        if c['throttle']<=0:
            continue
        pair=window['requests'].get(str(c['sequence'])) or {}
        command,tracker=pair.get('command'),pair.get('tracker')
        check(command and tracker and command['stamp_ms']==c['source_ms']<=f['ms']
              and all(c[k]==command[k] for k in ('throttle','brake','steer'))
              and tracker['reason']=='tracking' and math.isfinite(tracker['target_speed']),
              '正油门缺少同号请求、跟踪状态或实际控制不符')
        drives.append(dict(ms=f['ms'],sequence=c['sequence'],source_ms=c['source_ms'],
                           tracker_ms=tracker['ms'],target_mps=tracker['target_speed'],speed=f['speed']))
    check(drives and frames[0]['control']['throttle']==0,'未观测到从无驱动到驱动的切换')
    return dict(start=start,end=end,drives=drives,peak_mps=max(abs(f['speed']) for f in frames),
                above_ms=next((f['ms'] for f in frames if abs(f['speed'])>.05),None),
                displacement_mm=1000*math.hypot(frames[-1]['x']-frames[0]['x'],frames[-1]['y']-frames[0]['y']))


def intervention(item,details):
    from control_window import decode_window
    release=item['first_free']
    restore=details['recovered_after_drop']
    drop=details['drop']
    check(restore is not None and release is not None and drop['released_ms']==[restore]
          and drop['active_ms']==details['missed_ms']==list(range(restore-500,restore,50))
          and not drop['absent_ms'] and item['first_conflict']<restore-500<restore<release,
          '十帧干预和撤销时刻不符')
    result=dict(restore_ms=restore,missed_ms=drop['active_ms'])
    for name,a,b in [('restored',restore-750,restore+350),('cleared',release-350,release+400)]:
        n=item['slot']
        file=f'control-{n}-{a}-{b}.json'
        window=decode_window(item['source'],n,a,b)
        check(window==read(HERE/file) and window['token']==item['token'],'实收控制与窗口记录不一致')
        result[name]=dict(drive_window(window,a,b),file=file,sha256=sha((HERE/file).read_bytes()))
    stop,=item['related']
    check(result['cleared']['above_ms']==stop['resume_ms'],'恢复运动与全程速度复算不一致')
    return result


def inspect(source):
    from history import read_run
    from formal_native_inputs import frozen_car
    from representative_s04 import roads
    checkpoint=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    check(checkpoint['source']==source and not checkpoint['pending_attempts']
          and checkpoint['before_after_equal'] and not checkpoint['services'],'未关闭来源')
    key='S/runs/tad-sim/batches.sqlite'
    ledger=source_directory(source)/key
    check(sha(ledger.read_bytes())==checkpoint['sha256'][key] and
          not any(ledger.with_name(ledger.name+tail).exists() for tail in ('-wal','-journal')),
          '关闭库变化')
    records=unique(checkpoint['records'],'slot')
    groups=[g for g in read(HERE/'selection.json')['groups'] if g['first'] in (2983,3004)]
    check([g['first'] for g in groups]==[2983,3004],'横穿选样变化')
    shape=frozen_car()['envelope_m']
    runs=[]
    with closing(sqlite3.connect(ledger.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        for group in groups:
            condition=group['condition']
            cid=digest(condition)
            check(cid==group['cid'] and condition['clause']=='Q22.23','横穿条件编号变化')
            axis=roads.axis(condition)
            entries=list(db.execute('SELECT slot,kind,result FROM slots WHERE cid=? ORDER BY slot',(cid,)))
            check([n for n,k,r in entries if k=='original']==group['slots'] and all(r for n,k,r in entries),
                  '原始或附加位置尚未全部关闭')
            for n,kind,raw in entries:
                record=records[n]
                value=json.loads(raw)
                token=record['token']
                folder=source_directory(record['source'])/'S/runs/tad-sim/runs'
                run=read_run(folder,token)
                check(value['executed'] and value['locked'] and value['audit']=='verified'
                      and digest(value)==record['result_digest'] and kind==record['kind']
                      and sha((run.path/'manifest.json').read_bytes())==record['manifest_sha256']
                      and token==value['run_id']==run.run_id and run.locked and run.status=='complete'
                      and run.manifest['campaign']['cid']==cid and run.manifest['campaign']['slot']==n,
                      '横穿原始录制身份不符')
                item=dict(first=group['first'],slot=n,kind=kind,token=token,source=record['source'],
                          platform=value['platform'],algorithm=value['algorithm'],result=digest(value))
                if value['platform']=='通过':
                    review=value['review']
                    rows=[geometry(f,axis,shape) for f in run.frames({'motion','world','observation','control','decision','plan'})]
                    check(len(rows)==run.manifest['frame_count'],'运动采样不完整')
                    item.update(times(rows,review['details']),triggered=value['triggered'],
                                release_verified=review['checks'].get('stop_release_verified'),
                                waited=review['checks']['waited_for_clearance'])
                    for k in ('first_conflict','first_free','first_ego_cross','first_rear_clear'):
                        check(item[k]==review['frames'].get(k),'回放关键帧错位')
                    if group['first']==3004 and kind=='original':
                        item['intervention']=intervention(item,review['details'])
                runs.append(item)
    return dict(source=source,ledger=checkpoint['sha256'][key],runs=runs,
                counts=dict(Counter(x['kind'] for x in runs)))


def render(report):
    def ms(t):
        return '—' if t is None else str(t)
    runs=report['runs']
    actual=[r for r in runs if r['platform']=='通过']
    text=['# S04 横穿时序核对','',
          f"[关闭记录](../evidence/formal/checkpoint-R1-{report['source']}.json)中两组共 {len(runs)} 次实跑，"
          f"{len(actual)} 次平台有效。下表按平台状态保留全部原始、诊断和补测位置。"
          '逐步外廓与速度按 50 毫秒采样。依据和各次停稳记录见[复算明细](crossing-review.json)。','',
          '清空取横穿目标外廓离开车道的第一帧。越线取主车车头抵达目标纵向近端的第一帧。'
          '恢复取停稳一秒后实速首次超过 0.05 m/s 的时刻，仅列与触发至清空区间相交的停稳。'
          '差值均减去清空时刻，负数表示更早。恢复时车头余距为正，表示车头尚未进入冲突区。'
          '越线和恢复按运动判断，放行按原判定中的目标及决策回执判断。'
          '平台缺证、无对应停稳或时刻缺失均用横线表示，不能当作零。','',
          '| 组首 | 位置 | 类型 | 算法判定 | 目标进入 / ms | 清空 / ms | 恢复相差 / ms | 恢复时车头余距 / m | 越线相差 / ms | 车尾通过 / ms | 放行核验 |',
          '|---:|---|---|---|---:|---:|---:|---:|---:|---:|---|']
    for r in runs:
        n=r['slot']
        kind={'original':'原始','retest':'补测','diagnostic':'诊断'}[r['kind']]
        times='、'.join(ms(v.get('resume_minus_clear_ms')) for v in r.get('related',[])) or '—'
        distance='、'.join(f"{v['front_gap_m']:.3f}" if 'front_gap_m' in v else '—'
                          for v in r.get('related',[])) or '—'
        decision={None:'—',False:'未通过',True:'通过'}[r.get('release_verified')]
        text.append(f"| {r['first']} | [{n}](review.html#slot={n}) | {kind} | {r['algorithm']} | "
                    f"{ms(r.get('first_conflict'))} | {ms(r.get('first_free'))} | {times} | {distance} | "
                    f"{ms(r.get('enter_minus_clear_ms'))} | {ms(r.get('first_rear_clear'))} | {decision} |")
    text+=['','## 行人停留与十帧漏检','',
           '恢复感知指撤销漏检后再次观测到该目标。取恢复前 750 毫秒至恢复后 350 毫秒，'
           '从锁定录制逐帧核对实际正油门、同号请求和跟踪状态。净位移取窗口两端后轴位置的平面距离。'
           '另取清空前 350 毫秒至清空后 400 毫秒，核对驱动与实速超过 0.05 m/s 的时差。'
           '这两个窗口分别计算，实际执行时刻不沿用请求源戳。正油门本身不能证明收到了同目标放行决策。','',
           '| 原始位置 | 感知恢复 / ms | 恢复附近驱动源戳 → 执行 / ms | 峰值实速 / (m/s) | 净位移 / mm | 清空附近首次驱动 / ms | 目标清空 / ms | 实速超过门限 / ms |',
           '|---:|---:|---|---:|---:|---:|---:|---:|']
    for r in runs:
        if 'intervention' not in r:
            continue
        evt=r['intervention']
        a,b=evt['restored'],evt['cleared']
        pairs='、'.join(f"{v['source_ms']:g} → {v['ms']}" for v in a['drives'])
        text.append(f"| {r['slot']} | {evt['restore_ms']} | [{pairs}]({a['file']}) | {a['peak_mps']:.5f} | "
                    f"{a['displacement_mm']:.3f} | [{b['drives'][0]['ms']}]({b['file']}) | "
                    f"{r['first_free']} | {ms(b['above_ms'])} |")
    return '\n'.join(text)+'\n'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('--save',action='store_true')
    args=p.parse_args()
    report=inspect(args.source)
    for name,body in [('json',json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n'),
                      ('md',render(report))]:
        target=HERE/f'crossing-review.{name}'
        if args.save:
            target.write_text(body,encoding='utf-8')
        check(target.read_text()==body,'横穿核对与原件不同')
    print(args.source,report['counts'],Counter(v.get('waited') for v in report['runs']))
