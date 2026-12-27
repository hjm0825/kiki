"""S07 左侧行人独立实录核对。分开核对车体外廓、交付编号、转发和决策目标。"""
import argparse
from collections import Counter
import json
import math

from business_records import inspect_category
from crossing_review import movement
from dock_review import segment_gap
from narrow_review import extents
from review_index import HERE,check,digest

FIRST=(3661,3676)
PERSON=3758096409
ALIAS=3758096410
PREDICTION='/perception/prediction/objects'
MARKS=('active','person','occupied','side_contact','pedestrian_crossing','renamed','observed_objects')


def measure(f,shape):
    """把 0.5 m 方形行人投到后轴坐标系，求有限四边到车身矩形的最近距离。"""
    x,y,yaw=f['x'],f['y'],f['yaw']
    check(all(math.isfinite(v) for v in (x,y,yaw,f['speed'])),'主车姿态或速度无效')
    active=175<=x<205 and 367<=y<373
    if not f['objects']:
        return dict(active=active,occupied=False,measured_m=None,target=None)
    p,=f['objects']
    check(p['kind']=='pedestrian' and p['source']=='S' and p['id']==PERSON and p['script_id']==25
          and p['length']==p['width']==.5 and p['height']==1.7 and p['x']==190.
          and all(math.isfinite(p[k]) for k in ('y','yaw','speed')),'真值行人身份或轮廓错误')
    c,s=math.cos(yaw),math.sin(yaw)
    u,v=p['x']-x,p['y']-y
    a,b=c*u+s*v,c*v-s*u
    c,s=math.cos(p['yaw']-yaw)*.25,math.sin(p['yaw']-yaw)*.25
    points=[(a+i*c-j*s,b+i*s+j*c) for i,j in ((1,1),(1,-1),(-1,-1),(-1,1))]
    bounds=((-shape['rear'],shape['front']),(-shape['right'],shape['left']))
    distance=min(segment_gap(r,w,bounds) for r,w in zip(points,points[1:]+points[:1]))
    xs,ys=zip(*points)
    along=min(xs)<=shape['front'] and max(xs)>=-shape['rear']
    occupied=active and along and min(ys)>=shape['left'] and distance<=3.+1e-9
    return dict(active=active,occupied=occupied,alongside=along,measured_m=distance,target=PERSON)


def actor(first,shape,obj,created,t):
    check(t>=created and obj['created_ms']==created and obj['source_ms']==t,'真值行人代次或更新时间错误')
    origin=370+shape['left']+3.2
    expected=origin if first==3661 else max(365.,origin-(t-created)*.001)
    check(abs(obj['y']-expected)<1.e-8 and obj['speed']==float(first==3676 and expected>365.),
          '行人没有按给定横穿轨迹或静止条件运动')


def observe(t,side,values,since,contacts):
    check(side['kind']=='obs_check' and side['source']=='S真值复算' and side['rule_limit_mps']==.5
          and side['release_delay_ms']==0 and side['algorithm_ack'] is None
          and side['contact'] is bool(contacts),'侧方限速、回执或接触记录错误')
    for k,v in values.items():
        if k=='measured_m' and v is not None:
            check(abs(v-side[k])<=1e-8,'独立净距复算不符')
        else:
            check(side[k]==v,'生效区、检测轮廓或占用状态不符')
    since=(t if since is None else since) if values['occupied'] else None
    check(side['occupied_since_ms']==since and side['occupied_ms']==(0 if since is None else t-since),
          '占用持续时间错误')
    return since


def identity(first,t,obs,seen,published):
    """换号只改变第二个及以后可见样本的交付 id，原始采样保持不变。"""
    raw=obs['original_objects'] if first==3661 else obs['objects']
    check(first in FIRST and obs['capture']['ms']==obs['sample_ms']==obs['delivered_ms']==t
          and obs['capture']['ids']==[q['id'] for q in raw] and obs['capture']['ids'] in ([],[PERSON]),
          '采样编号或时刻错误')
    key=ALIAS if first==3661 and seen else PERSON
    check(obs['objects']==[dict(q,id=key) for q in raw] and published==[key for q in raw],
          '交付检测编号错误或换号改变了其他字段')
    return [str(n) for n in published]


def prediction(t,obs):
    from pilot_readback import decode
    raw=obs['cdr_zlib']
    check(set(raw)=={PREDICTION,'/occupancy_grid','/segmented_cloud_pure'},'预测、栅格或点云通道缺失')
    packet=decode(dict(cdr_zlib=raw[PREDICTION],type='perception_fuse_msgs/msg/DetectedObjectArray'))
    def header(h,ms):
        check(h.frame_id=='map' and h.stamp.sec*10**9+h.stamp.nanosec==(ms+1000)*10**6,'预测时间或坐标系不符')
    header(packet.header,t)
    check(len(packet.objects)==len(obs['objects']),'预测对象数量错误')
    for msg,track in zip(packet.objects,obs['objects']):
        header(msg.header,t)
        check(msg.label=='pedestrian' and msg.valid and len(msg.predicted_trajectory)==101,'预测对象或点数错误')
        for j,q in enumerate(msg.predicted_trajectory):
            header(q.header,t+j*100)
            dist=track['speed']*(j*.1)
            expected=(track['x']+dist*math.cos(track['yaw']),track['y']+dist*math.sin(track['yaw']),track['height']/2)
            check(math.dist((q.point.x,q.point.y,q.point.z),expected)<1e-6,'换号或横穿后预测位置错误')
    return [msg.id for msg in packet.objects]


def intervals(rows,key):
    parts=[]
    for r in rows:
        if r[key]:
            if not parts or r['ms']!=parts[-1]['last']+50:
                parts.append(dict(first=r['ms'],last=r['ms'],samples=0))
            parts[-1].update(last=r['ms'],samples=parts[-1]['samples']+1)
    return parts


def audit_decision(sources,forward,ld):
    check(forward==ld['first_forward'],'转发首帧或对应源时刻错误')
    marks={}
    for key,q in forward.items():
        check(0<=q['at']<=q['observed_ms'] and sources[q['at']]==[key],'编号转发错位')
        marks['forward.'+key]=q['observed_ms']
        marks['forward.source.'+key]=q['at']
    for key,q in ld['first_matched_ld'].items():
        check(all(type(t) in (int,float) and t>=0 and t%50==0 and t in sources
                  for t in (q['sample_ms'],q['frame_ms'])) and q['status']=='已核对'
              and q['ids']==sources[q['sample_ms']]==[key]
              and q['frame_ms']>=q['sample_ms'],'决策标签与源样本不一致')
        marks['ld.'+key]=int(q['frame_ms'])
        marks['ld.source.'+key]=int(q['sample_ms'])
    return marks


def contact_timeline(rows,sweep):
    """世界回执来自步内动作前，采样净距取步末。连续扫掠证据另列。"""
    key='object_'+str(PERSON)
    hit=sweep['contacts'].get(key)
    check(sweep['frames']==len(rows) and sweep['intervals']==len(rows)-1,'扫掠时序不符')
    first=lambda pred:next((v['ms'] for v in rows if pred(v)),None)
    touch=first(lambda q:q['measured_m']==0.)
    receipt=first(lambda q:q['side_contact'])
    latched=first(lambda q:q['collision'])
    check(all(q['collision']==(latched is not None and q['ms']>=latched) for q in rows)
          and (receipt is None or latched is not None and latched<=receipt)
          and (touch is None or hit is not None and hit['ms']<=touch),'世界接触、采样端点与锁存或扫掠不符')
    if hit:
        check(0<=hit['ms']<=rows[-1]['ms'] and hit['ms']%50==0 and 0<=hit['fraction']<=1
              and hit['interval_start']==max(0,hit['ms']-50),'扫掠接触区间或比例错误')
    unresolved=[v for v in sweep['unresolved'] if v['key']==key]
    return dict(endpoint=touch,world=receipt,latched=latched,sweep=hit,unresolved=unresolved)


def one(first,run,r,replay):
    from first_wire import OBJECTS
    from formal_native_inputs import frozen_car
    from pilot_readback import decode
    snap=run.manifest['snapshot']
    shape=extents(snap['ego_geometry'])
    car=frozen_car()['envelope_m']
    elem=snap['business']['elements']['q25_area']
    check(all(abs(z-car[k])<1e-9 for k,z in shape.items()) and digest(snap['business'])==snap['business_sha256']
          and elem['kind']=='obs_check' and elem['mode']=='left' and elem['distance']==3 and elem['speed']==.5
          and elem['points']==[[175,367],[205,367],[205,373],[175,373]],'T100 或检测布置错误')
    rows,transitions=[],[]
    since=last=created=None
    marks,sources,forward={},{},{}
    ids=Counter()
    for i,f in enumerate(run.frames({'motion','world','decision','plan','observation','wire:'+OBJECTS})):
        t=f['sim_ms']
        check(t==i*50==f['sdk_ms'],'时钟错位')
        values=measure(f,shape)
        side=f['representative_business']['side']
        since=observe(t,side,values,since,f['world']['ego_contacts'])
        obs=f['observation']
        source=identity(first,t,obs,bool(ids),prediction(t,obs))
        sources[t]=source
        ids.update(source)
        for w in f.get('wire',{}).get(OBJECTS,[]):
            check(w['source']=='S.monitor' and w['type']=='ld_local_decision_output_msgs/msg/ObstacleInfoArrayMsg'
                  and 0<=w['observed_sdk_ms']<=t,'转发时钟或来源错误')
            m=decode(w)
            at=round(m.header.timestamp*1000)-w['clock_origin_ms']
            check(sources[at]==[o.obstacle_id for o in m.obstacles],'实际转发与原始交付不符')
            for key in sources[at]:
                forward.setdefault(key,dict(at=at,observed_ms=t,sequence=w['sequence']))
        obj=f['objects'][0] if f['objects'] else None
        if obj:
            if created is None:
                created=t
            actor(first,shape,obj,created,t)
        else:
            check(created is None and not source,'无目标时发布行人，或已创建的行人消失')
        row=dict(ms=t,x=f['x'],y=f['y'],speed=f['speed'],request=f['target_speed'],valid=f['plan_valid'],
                 person_y=obj['y'] if obj else None,side_contact=side['contact'],collision=f['collision'],published=source,
                 pedestrian_crossing=bool(obj and obj['y']<370),person=bool(obj),observed_objects=bool(source),
                 renamed=str(ALIAS) in source,**values)
        rows.append(row)
        for key in MARKS:
            if row[key]:
                marks.setdefault(key,t)
        state=(row['active'],row['occupied'],row['target'],source)
        if state!=last:
            marks['side.'+str(len(transitions))]=t
            transitions.append((t,*state))
            last=state
    info=r['details']
    check(len(rows)==run.manifest['frame_count'] and rows and sorted(ids)==info['visible_ids'],'侧方实录缺帧或目标缺失')
    check(r['triggered']==(('renamed' in marks and 'occupied' in marks and str(PERSON) in ids)
                           if first==3661 else ('active' in marks and 'pedestrian_crossing' in marks)),
          '交付换号、实际横穿与触发状态不符')
    check(transitions==[(q['frame']['ms'],q['active'],q['occupied'],q['target'],q['published'])
                        for q in info['side']],'生效、占用或发布变化时刻不符')
    marks.update(audit_decision(sources,forward,info['ld']))
    check(marks=={k:t for k,t in r['frames'].items() if k in MARKS or k.startswith(('side.','forward.','ld.source.'))
                  or k in ('ld.'+str(PERSON),'ld.'+str(ALIAS))},'侧方关键帧缺失或错位')
    for key,t in marks.items():
        check(replay['mapping']['review.'+key]==t and replay['samples'][str(t)]['x']==rows[t//50]['x'],
              '侧方回放时刻错误')
    nearby=[v for v in rows if v['person']]
    active=[v for v in rows if v['occupied']]
    plans=[v for v in active if v['valid'] and v['request'] is not None]
    return dict(frames=len(rows),series=digest(rows),marks=marks,contact=contact_timeline(rows,r['sweep']),
                first_person=nearby[0] if nearby else None,
                closest=min(nearby,key=lambda v:v['measured_m'],default=None),stops=movement(rows),published=ids,
                forward=forward,matched_ld=info['ld']['first_matched_ld'],issues=r['issues'],
                times={k:intervals(rows,k) for k in ('active','occupied','side_contact','pedestrian_crossing')},
                occupied_samples=len(active),valid_targets=len(plans),
                peak_request=max(plans,key=lambda v:v['request'],default=None),
                peak_speed=max(active,key=lambda v:abs(v['speed']),default=None))


def render(data):
    valid=[v for v in data['runs'] if 'frames' in v]
    def at(ms):
        return str(ms) if ms is not None else '—'
    def spans(v):
        return '、'.join(f"{q['first']}–{q['last']}" for q in v) or '—'
    def peak(v,key):
        return f"{v[key]:.5f} @ {v['ms']}" if v else '—'
    def pair(marks,name):
        return ' / '.join(at(marks.get(name+str(i))) for i in (PERSON,ALIAS))
    lines=['# S07 侧方行人与实际横穿','',
        f"[关闭凭证](../evidence/formal/checkpoint-R1-{data['source']}.json)共 {len(data['runs'])} 份实录，"
        f"其中 {len(valid)} 份平台有效。未执行的选中原始及已登记附加位置共 {len(data['pending'])} 个。"
        '见[逐车证据](side-review.json)。','',
        '生效区按后轴进入 30 米区域计算。左侧占用要求行人完整位于车身左侧、纵向重叠且净距不超过 3 米。'
        '横穿时另查接触与常规避碰。占用区间列出首末采样毫秒，峰值列出数值和对应时刻，横线表示无相应记录。','',
        '| 位置 | 平台 / 算法 | 左侧占用 | 占用期规划峰值 m/s | 占用期实速峰值 m/s | 最小净距 m | 首次过道路中心 | 世界接触回执 |',
        '|---:|---|---|---|---|---|---:|---|']
    for v in data['runs']:
        n=v['slot']
        m=v.get('marks',{})
        times=v.get('times',{})
        lines.append(f"| [{n}](review.html#slot={n}) | {v['platform']} / {v['algorithm']} | "
                     f"{spans(times.get('occupied',[]))} | {peak(v.get('peak_request'),'request')} | "
                     f"{peak(v.get('peak_speed'),'speed')} | {peak(v.get('closest'),'measured_m')} | "
                     f"{at(m.get('pedestrian_crossing'))} | {spans(times.get('side_contact',[]))} |")
    lines+=['','## 步内与步末的接触','',
        '世界接触回执、步末采样净距为零、碰撞锁存和连续扫掠各列其首次时刻。步内接触可以早于步末。'
        '扫掠列给出前后两帧与区间内比例。无世界回执不表示未接触。','',
        '| 位置 | 世界回执 | 采样净距为零 | 碰撞锁存 | 行人扫掠区间与比例 | 未决区间数 |',
        '|---:|---:|---:|---:|---|---:|']
    for v in valid:
        c=v['contact']
        q=c['sweep']
        stamp=f"{q['interval_start']}–{q['ms']} × {q['fraction']:.6f}" if q else '—'
        lines.append(f"| {v['slot']} | {at(c['world'])} | {at(c['endpoint'])} | {at(c['latched'])} | "
                     f"{stamp} | {len(c['unresolved'])} |")
    lines+=['','## 原编号与新编号','',
        f'各列顺序为 {PERSON} / {ALIAS}。真值行人编号始终不变。换号组从第二个可见样本起改变交付编号。'
        '时刻均为首次记录的仿真毫秒。转发、局部决策输入与专项限速回执分别核查。','',
        '| 位置 | 发布帧数 | 首次转发 | 首次匹配决策目标 |',
        '|---:|---:|---:|---:|']
    for v in valid:
        m=v['marks']
        lines.append(f"| {v['slot']} | {v['published'].get(str(PERSON),0)} / {v['published'].get(str(ALIAS),0)} | "
                     f"{pair(m,'forward.')} | {pair(m,'ld.')} |")
    lines+=['','所有平台有效实录均无独立的 obs_check 专项回执。0.5 m/s 为场景规则值。'
            '占用期的有效规划和实速仅用于定位表现，不能单独说明 P1 收到或执行了该规则。','']
    return '\n'.join(lines)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('--save',action='store_true')
    args=p.parse_args()
    data=inspect_category(args.source,'S07',FIRST,one)
    check(data['runs'],'该库没有可复核的 S07 实录')
    for ext,value in [('json',json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n'),('md',render(data))]:
        path=HERE/f'side-review.{ext}'
        if args.save:
            path.write_text(value,encoding='utf8')
        check(value==path.read_text(),'侧方核对与原件不同')
    print(args.source,len(data['runs']),len(data['pending']),Counter(v['platform'] for v in data['runs']))
