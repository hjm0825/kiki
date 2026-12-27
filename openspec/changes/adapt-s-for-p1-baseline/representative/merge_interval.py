"""Q22.22 已有两组。只读 motion、world、control，保留全部原判。"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys

SLOTS={2740:(2740,2741,2742,*range(4182,4194)),2833:(2833,2834,2835,4209,4210)}
HALTED={2740,2741,4182,4184,4186,4209}
ACTOR=3221225473
MODEL='1305ec956a6f51af3725b7817833f71d55985bd5986afc2d86c7bd12c7d2e365'
KIND={'original':'原始','retest':'补测','diagnostic':'诊断'}


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def read(p):
    return json.loads(p.read_bytes())


def digest(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def close(a,b):
    return number(a) and number(b) and abs(a-b)<=1e-8


def outline(x,y,yaw,front,rear,left,right):
    """S04 同向直路向东。在以 (150,400) 为原点的局部坐标中从非对称外廓求四角。"""
    c=math.cos(yaw)
    s=math.sin(yaw)
    dx,dy=(front-rear)/2,(left-right)/2
    cx,cy=x+dx*c-dy*s,y+dx*s+dy*c
    a,b=(front+rear)/2,(left+right)/2
    return [(cx+c*u-s*v,cy+s*u+c*v) for u in (-a,a) for v in (-b,b)]


def geometry(f,o,shape):
    ego=outline(f['x']-150,f['y']-400,math.remainder(f['yaw'],math.tau),**shape)
    a,b=o['length']/2,o['width']/2
    lead=outline(o['x']-150,o['y']-400,math.remainder(o['yaw'],math.tau),a,a,b,b)
    near=min(x for x,y in lead)
    head=max(x for x,y in ego)
    lo,hi=min(y for x,y in lead),max(y for x,y in lead)
    return dict(ms=f['sim_ms'],ego_x=f['x']-150,head=head,lead_x=o['x']-150,lead_y=o['y']-400,
                near=near,gap=near-head,ego_speed=f['speed'],entered=lo<=1.5 and hi>=-1.5,
                overlap=lo<=max(y for x,y in ego) and hi>=min(y for x,y in ego))


def scan(frames,shape,dims,token,cid,threshold,*,count=1801,samples=None):
    """从第一帧检查首次缩距，另计派发后的交互统计。触发前的脚本纵距与旋转外廓分别留证。"""
    rows=[]
    issues={}
    rejected=[]
    epoch=dispatch=previous=hit=reported=shift=entered=overlap=moving=None
    matched=set()
    def issue(condition,why,t):
        if not condition:
            issues.setdefault(why,t)
    for i,f in enumerate(frames):
        t=i*50
        w=f['world']
        z=w['s04']
        check(f['sim_ms']==f['sdk_ms']==w['ms']==w['observed_ms']==t and
              all(number(f[k]) for k in ('x','y','yaw','speed')),f'{t} 主车或逐帧时钟错误')
        if i==0:
            epoch=w['epoch']
            check(number(epoch) and math.hypot(f['x']-160,f['y']-400)<.03 and f['speed']==0
                  and abs(math.remainder(f['yaw'],math.tau))<=.002,'初态或场景代次错误')
        check(w['token']==token and w['epoch']==epoch and z['cid']==cid and
              len(f['objects'])==1 and f['objects']==w['entities'],f'{t} 运行、条件、实体不符')
        if dispatch is None and f['task_start_ms'] is not None:
            dispatch=t
        check(f['task_start_ms']==dispatch,f'{t} 派发时刻跳变')
        o,=f['objects']
        check(o['id']==ACTOR and o['script_id']==1 and o['source']=='S' and o['kind']=='vehicle'
              and o['source_ms']==t and o['created_ms']==0 and
              all(number(o[k]) for k in ('x','y','yaw','speed')) and
              close(o['width'],dims['width_m']) and close(o['length'],dims['length_m']),
              f'{t} 邻车来源、时刻、位置或尺寸不符')
        q=geometry(f,o,shape)
        if samples is not None and str(t) in samples:
            p=samples[str(t)]
            check(all(f[k]==p[k] for k in ('x','y','speed')),f'{t} 主车实测与回放关键帧不同')
            matched.add(str(t))
        c=f['control']
        check(type(c['accepted']) is bool,f'{t} 执行采纳位无效')
        if abs(f['speed'])>.05:
            if moving is None:
                moving=t
            if not c['accepted']:
                rejected.append(t)
                issue(c['throttle']==0 and c['brake']==1,'运动中拒控未全制动',t)
        # 先判断再横移。与 Merge.step 同一计算次序，避免地图平移的舍入改动等号边界。
        nominal=10+shape['front']+15+dims['length_m']/2+t*.8/1000
        q['trigger_gap']=nominal-dims['length_m']/2-q['head']
        issue(close(q['lead_x'],nominal),'邻车中心偏离纵向脚本',t)
        issue(close(z['gap_m'],q['gap']),'外廓净距与脚本回读不符',t)
        if hit is None:
            issue(close(q['trigger_gap'],q['gap']),'触发前外廓与判定间距不符',t)
            if previous is not None and previous>threshold>=q['trigger_gap']:
                hit=t
        previous=q['trigger_gap']
        if reported is None and z['trigger_ms'] is not None:
            reported=t
        issue((z['trigger_ms'] is None and z['trigger_gap_m'] is None) if hit is None else
              (number(z['trigger_ms']) and z['trigger_ms']==hit and
               close(z['trigger_gap_m'],q['trigger_gap'] if t==hit else rows[hit//50]['trigger_gap'])),
              '首次触发时刻或锁存纵距与回读不同',t)
        if hit is None or t<=hit:
            issue(close(q['lead_y'],3) and close(o['yaw'],0) and close(o['speed'],.8),
                  '触发前或触发当帧出现偏移、转向或变速',t)
        if shift is None and rows and abs(q['lead_y']-rows[0]['lead_y'])>1e-8:
            shift=t
        if entered is None and q['entered']:
            entered=t
        if overlap is None and q['overlap']:
            overlap=t
        rows.append(q)
    check(len(rows)==count and dispatch is not None,'全程帧数不足或未见派发')
    check(samples is None or set(samples)==matched,'关键帧未覆盖')
    current=rows[dispatch//50:]
    minimum=min(rows,key=lambda q:q['gap'])
    low=min(current,key=lambda q:q['gap'])
    high=max(current,key=lambda q:q['gap'])
    # 既有 20 份是未触发或平台缺证。发生反例时保留证据，禁止把它写作未触发。
    for at,why in ((hit,'达到触发阈值'),(reported,'脚本报出触发'),(shift,'发生横移'),
                   (entered,'触及主车道'),(overlap,'两车横向投影重叠')):
        if at is not None:
            issues.setdefault(why,at)
    if minimum['gap']<=threshold:
        issues.setdefault('实际外廓最小纵距不大于阈值',minimum['ms'])
    return dict(frames=len(rows),timeline=digest(rows),epoch=epoch,threshold=threshold,
                dispatch_ms=dispatch,started_ms=moving,all_min=minimum,after_min=low,after_max=high,
                after_count=len(current),last=rows[-1],first=rows[0],
                hit=rows[hit//50] if hit is not None else None,
                prior=rows[hit//50-1] if hit is not None else None,reported_ms=reported,
                shift_ms=shift,entered_ms=entered,overlap_ms=overlap,rejected_ms=rejected,issues=issues)


def shape_of(geo,car):
    d,c=geo['dimensions'],geo['boundingBoxCenter']
    a,b=d['length']/2,d['width']/2
    actual=dict(front=a+c['x'],rear=a-c['x'],left=b+c['y'],right=b-c['y'])
    check(all(close(v,car['envelope_m'][k]) and v>0 for k,v in actual.items()),'T100 外伸量与冻结模型不同')
    # 使用已核对的冻结尺寸，避免中心与半长换算产生末位舍入差。
    return car['envelope_m']


def cross(item,value):
    """14 份只比较已有正式几何口径，不用补充复算填充空缺的原判。"""
    a=value['review']
    d=a['details']
    inter=d['interaction']
    gap=inter['stats']['gap']
    low=item['after_min']
    high=item['after_max']
    event=item['hit']
    checks={
        '交互统计区间':(item['dispatch_ms']==inter['first_ms']==d['dispatch_ms']
                    and item['after_count']==gap['n'] and item['frames']==inter['samples']==d['observed_frames']),
        '最小纵向净距':close(low['gap'],gap['minimum']) and low['ms']==gap['min_ms'],
        '最大纵向净距':close(high['gap'],gap['maximum']) and high['ms']==gap['max_ms'],
        '任务与目标':(item['epoch']==a['configuration']['epoch'] and item['started_ms']==d['started_ms']
                     and inter['leader']==str(ACTOR)),
        '触发时刻':(d['trigger_ms']==(event['ms'] if event else None)==item['reported_ms']),
        '横移与占道':(item['shift_ms']==inter['first_shift'] and item['overlap_ms']==inter['first_overlap']
                     and inter['entered_lane'] is (item['entered_ms'] is not None)
                     and close(item['last']['lead_y'],inter['final_y'])),
        '拒控记录':not item['rejected_ms'],
        '触发原判':a['triggered'] is value['triggered'] is False}
    item['formal_comparison']=checks
    for k,ok in checks.items():
        if not ok:
            item['issues']['原判对照不符，'+k]=None


def inspect(root,source,*,halted=False):
    import yaml
    workspace=root.parents[3]
    sys.path.insert(0,str(workspace/'S/tools/tad_sim'))
    from history import read_run
    e=root.parent/'evidence/formal'
    check(re.fullmatch('s-q11-[a-z0-9_]{8}',source),'关闭来源名称异常')
    checkpoint=read(e/f'checkpoint-R1-{source}.json')
    selected=read(root/'selection.json')
    records={v['slot']:v for v in checkpoint['records']}
    check(len(records)==len(checkpoint['records']) and checkpoint['source']==source
          and checkpoint['before_after_equal'] is True and not checkpoint['services']
          and not checkpoint['pending_attempts'] and checkpoint['batch']==selected['batch'],'检查点或批次未核实')
    model=(workspace/'S/vehicle/t100.yaml').read_bytes()
    check(hashlib.sha256(model).hexdigest()==MODEL,'冻结车型文件变化')
    car=yaml.safe_load(model)
    runs=[]
    for first,slots in SLOTS.items():
        g,=[g for g in selected['groups'] if g['first']==first]
        row=g['condition']
        p=row['params']
        cid=digest(row)
        limit=2 if first==2740 else 5
        check(cid==g['cid'] and row['clause']=='Q22.22' and row['category']=='S04'
              and g['slots']==list(slots[:3]) and p['lane_m']==3 and p['side']=='左'
              and p['ego_start_m']==10 and p['gap_m']==15 and p['speed_mps']==.8
              and p['trigger_gap_m']==limit and p['observe_s']==90 and p['overtake'] is False
              and ((p.get('shift_length_m')==12 and p['shift_m']==3) if first==2740 else
                   (p.get('out_back_m')==[8,8] and p['shift_m']==.5)),f'{first} 触发条件错配')
        for n in slots:
            if halted and n not in HALTED:
                continue
            print(f'核对 {n}',flush=True)
            record=records[n]
            token=record['token']
            origin=record['source']
            check(re.fullmatch('s-q11-[a-z0-9_]{8}',origin),f'{n} 原始来源错配')
            replay=read(workspace/'S/runs'/source/'verified'/f'replay-{n}.json')
            entry=replay['entry']
            doc=read(e/f'position-{n}.json')
            result=doc.get('result')
            run=read_run(workspace/'S/runs'/origin/'S/runs/tad-sim/runs',token)
            m=run.manifest
            snap=m['snapshot']
            campaign=m['campaign']
            kind='original' if n in g['slots'] else 'diagnostic' if 4186<=n<=4192 else 'retest'
            check(run.locked and run.status=='complete' and m['frame_count']==1801 and
                  m['step_ms']==snap['step_ms']==50 and snap['model_sha256']==MODEL
                  and math.dist(snap['start_pose'][:2],(160,400))<1e-5 and
                  math.dist(snap['goal_pose'][:2],(340,400))<1e-5 and
                  abs(math.remainder(snap['start_pose'][2],math.tau))<1e-5
                  and campaign==entry['campaign'] and campaign['batch']==checkpoint['batch']
                  and campaign['versions']==dict(planning='P1.0.0',control='C1.0.0')
                  and campaign['cid']==cid and n==entry['slot']==campaign['slot']
                  and kind==record['kind']==campaign['kind'] and token==run.run_id==replay['token']
                  and entry['origin']==origin and record['replay']==digest(replay)
                  and hashlib.sha256((run.path/'manifest.json').read_bytes()).hexdigest()==
                      record['manifest_sha256']==entry['manifest']
                  and record['archive_digest']==doc['archive_sha256']==entry['archive']
                  and record['result_digest']==doc['result_sha256']==entry['result'],
                  f'{n} 运行身份、原始车型、清单或回放摘要错误')
            shape=shape_of(snap['ego_geometry'],car)
            if n in HALTED:
                safety=read(e/f'safety-{n}.json')
                check(result is None and safety['entry']==entry and safety['token']==doc['original']==token
                      and doc['slot']==n and doc['source']==origin and safety['vehicle']==MODEL
                      and safety['shape']==shape and safety['frames']==doc['frame_count']==m['frame_count']
                      and safety['algorithm_changed'] is False and
                      doc['platform']==doc['algorithm']==replay['platform']==replay['algorithm']=='证据不足',
                      f'{n} 停派记录错配')
            else:
                check(result and result['audit']=='verified' and result['locked'] is True and
                      result['frame_count']==m['frame_count'] and result['condition']==cid
                      and result['run_id']==doc['run_id']==token and digest(result)==record['result_digest']
                      and result['platform']==replay['platform']=='通过'
                      and result['algorithm']==replay['algorithm']=='未触发',f'{n} 既有判定错配')
            item=scan(run.frames({'motion','world','control'}),shape,car['dimensions'],token,cid,
                      limit,samples=replay['samples'])
            item.update(slot=n,kind=kind,first_slot=first,source=origin,token=token,cid=cid,platform=replay['platform'],
                        algorithm=replay['algorithm'],original_triggered=result['triggered'] if result else None,
                        manifest=entry['manifest'],archive=entry['archive'],result=entry['result'],replay=record['replay'])
            if n in HALTED:
                check(safety['rejected_in_motion_ms']==item['rejected_ms']==[v['ms'] for v in doc['control_rejections']],
                      f'{n} 运动中拒控帧与停派复算不符')
                item['formal_comparison']=None
                item['safety_digest']=digest(safety)
                if safety['unresolved'] or safety['violations']:
                    item['issues']['停派安全复算有未决或违规项']=None
            else:
                cross(item,result)
            runs.append(item)
    check(len({v['token'] for v in runs})==len(runs)==(6 if halted else 20),'运行数量或身份重复')
    return dict(source=source,batch=checkpoint['batch'],vehicle=MODEL,shape=car['envelope_m'],
                ledger=checkpoint['sha256']['S/runs/tad-sim/batches.sqlite'],
                records=digest(checkpoint['records']),signed_off=False,halted_only=halted,
                conflicts=[q['slot'] for q in runs if q['issues']],runs=runs)


def render(data):
    rows=data['runs']
    n=sum(q['formal_comparison'] is not None for q in rows)
    text=['# S04 相邻车触发前的纵向净距','',
          f"关闭来源 {data['source']}。读取 {len(rows)} 次、{sum(r['frames'] for r in rows):,} 帧。"
          f"其中 {n} 次对照正式交互统计，{len(rows)-n} 次停派对照运动拒控与独立安全复算。"
          '停派的原判均保留证据不足。这里只核车辆几何、时序与拒控时刻，不能证明目标感知、决策、制动原因或事件后的安全。','',
          '按每个 50 ms 实测帧把主车后轴和非对称外廓投影到道路纵轴，取最前角。邻车取实际旋转外廓的最后角。'
          '横移前另核触发脚本的邻车中心减半车长。上一帧大于阈值且本帧不大于阈值时记首次到达。'
          '横移单列首个横向位置变化超过 0.00000001 米的时刻。时刻用仿真毫秒，净距用米，横线表示未见对应事件。'
          '全程从零时起算，交互区间从本次任务派发帧起算。不在帧间插值，不用对象扫掠净距代替纵距。','',
          '| 位置 | 组首 | 平台 / 算法原判 | 阈值 | 全程最小值 @ 时刻 | 派发 | 交互最小值 @ 时刻 | 全程最小值减阈值 | 到达 / 脚本报出 / 横移 | 运动拒控时刻 | 几何复核 |',
          '|---|---:|---|---:|---:|---:|---:|---:|---|---|---|']
    def ts(t):
        return '—' if t is None else str(t)
    for q in rows:
        a,b=q['all_min'],q['after_min']
        result='待核反例' if q['issues'] else '未到达阈值'
        times=' / '.join(ts(t) for t in ((q['hit'] or {}).get('ms'),q['reported_ms'],q['shift_ms']))
        rejected='、'.join(map(str,q['rejected_ms'])) or '—'
        text.append(f"| [{q['slot']}](review.html#slot={q['slot']}) {KIND[q['kind']]} | {q['first_slot']} | {q['platform']} / {q['algorithm']} | "
                    f"{q['threshold']} | {a['gap']:.6f} @ {a['ms']} | {q['dispatch_ms']} | {b['gap']:.6f} @ {b['ms']} | "
                    f"{a['gap']-q['threshold']:.6f} | {times} | {rejected} | {result} |")
    if data['conflicts']:
        text+=['','## 反例或记录冲突','']
        for q in rows:
            if q['issues']:
                text.append(f"- 位置 {q['slot']}。"+'、'.join(f"{why}（{ts(t)}）" for why,t in q['issues'].items()))
    text+=['','逐帧摘要、两段最小值处的四角投影极值、脚本触发前后帧和按位置对照项见[逐帧核对](merge-interval.json)。'
          '原始、诊断和补测逐次列示。未经本次逐帧读取的位置不在结论范围内。','']
    return '\n'.join(text)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--representative',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--out',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--halted-only',action='store_true')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    data=inspect(args.representative.resolve(),args.source,halted=args.halted_only)
    if args.save:
        args.out.mkdir(parents=True,exist_ok=True)
    for ext,value in [('json',json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n'),('md',render(data))]:
        path=args.out/('merge-interval.'+ext)
        if args.save:
            path.write_text(value,encoding='utf8')
        check(path.read_text(encoding='utf8')==value,'重算结果与已存证据不同 '+str(path))
    print(data['source'],len(data['runs']),Counter(r['kind'] for r in data['runs']),'conflicts',data['conflicts'])
    if data['conflicts']:
        raise SystemExit(1)
