"""Q23–25. Verify current visit, independent geometry, and LD/C1 evidence separately."""
from math import cos,sin,hypot

from adapter.traffic_permits import wire
from adapter.adapter_core import convex_polygons_distance
from .verdict_traffic import BODY,STEP,box,number,span,UNSUPPORTED


def _elements(a):
    return a.case.get('program',{}).get('elements',{}) or a.case.get('draft',{}).get('added',{})


def _valid(a,r,sent,ack,visit,area):
    """Check the raw wire and both visit identities independently of the bridge status."""
    t=r.t
    c=r.p.get('context',{})
    owner=sent.get('visit') or {}
    meta=sent.get('metadata') or {}
    key=sent.get('target')
    seq=sent['seq']
    x=r.world['permits']['visits'].get(key,{})
    when=sent['sent_ms']
    source='S.Traffic/'+c.get('task','')
    signals=[s for s in r.scene.get('signals',[]) if s.get('header',{}).get('source')=='traffic'
             and s['header'].get('sequence')==seq]
    if len(signals)!=1:return False
    s=signals[0]
    h=s['header']
    return (r.fresh and owner.get('inside') and x.get('inside') and owner.get('stop') and
          owner.get('entered_ms',t+1)<=when and when<=t<=when+STEP and
          all(owner.get(k)==x.get(k) for k in ('visit','entered_ms','entry','stop','zone')) and
          sent.get('replay_seq') is None and sent.get('raw')==wire(area['zone'],when)==ack.get('raw') and
          meta.get('vehicle')==c.get('ego') and meta.get('request')==a.case['case_id'] and
          meta.get('visit')==owner.get('visit') and meta.get('expires_ms',a.case['timeout_ms'])>t and
          str(meta.get('map_version',c.get('map')))==str(c.get('map')) and
          str(meta.get('business_version',c.get('scene')))==str(c.get('scene')) and
          visit.get('inside') and visit.get('granted') and visit.get('zone')==s.get('zone')==key and
          visit.get('arrived_ns')==owner['entered_ms']*1000000 and owner['stop']==visit.get('stop_id') and
          visit.get('request') and visit.get('request')==s.get('request') and
          visit.get('visit')==s.get('visit') and visit.get('accepted_sequence')==seq and
          visit.get('accepted_instance')==h.get('instance')==source and h.get('context')==c and
          h.get('stamp_ms')==when and h.get('expires_ms',-1)>t and s.get('granted') is True and
          ack.get('visit')==visit and ack.get('observed_ms')==t)


def _legacy(a,entry,valid,raw):
    messages=a.p['messages']
    frames=[r for r in a.frames if 'legacy_input' in r.f]
    a.events['legacy_delivery']=[]
    if entry is None or len(frames)!=len(messages):
        a.absent('实际全局和区域回调未达到规定消息数')
        return
    for i,(r,m) in enumerate(zip(frames,messages)):
        t=r.t
        stimulus=r.f['legacy_input']
        topic=m['topic']
        global_input=topic=='/up_control'
        code=m['point_x_code'] if global_input else {'A':23,'B':24}[m['zone']]
        expected=wire(code,t)
        if (stimulus.get('source')!='S.Conflict' or stimulus.get('topic')!=topic or
            stimulus.get('index')!=i+1 or stimulus.get('source_ms')!=t or
            stimulus.get('raw')!=expected or t!=entry+100*i):
            a.absent('全局和区域激励原文、顺序或100ms间隔不符',t)
        e=dict(ms=t,topic=topic,code=code)
        a.events['legacy_delivery'].append(e)
        if global_input:
            signal=stimulus.get('signal',{})
            h=signal.get('header',{})
            if (signal not in r.scene.get('signals',[]) or h.get('stamp_ms')!=t or
                    h.get('context')!=r.p.get('context') or h.get('source')!='traffic' or
                    signal.get('granted')!=bool(code) or signal.get('visit')!=0 or
                    signal.get('zone')!='' or signal.get('request')!=''):
                a.miss('全局原文未以无区域、请求和访问的独立信号送达',t)
            if any(x.get('granted') and x.get('accepted_instance')==h.get('instance')
                   for x in r.ld.get('visits',[])):a.bad('全局信号非法生成区域许可',t)
            ack=r.f.get('business_response') or {}
            if not (r.fresh and 'rejected_traffic:' in r.ld.get('events',[]) and
                    ack.get('status')=='rejected' and ack.get('source_ms')==t and
                    ack.get('evidence',{}).get('input')==stimulus and
                    ack in a.trigger.get('receipts',[])):a.miss('缺本次全局消息的 LD 独立拒绝回执',t)
            else:e['rejected_ms']=t
        else:
            matches=[s for s in raw if s['sent_ms']==t and s.get('raw')==expected]
            if len(matches)!=1:
                a.miss('缺本次区域发送原文',t)
                continue
            n=matches[0]['seq']
            ack=[s for s in a.permits.get('receipts',[]) if s['op']=='traffic_permit' and
                 s.get('evidence',{}).get('sequence')==n]
            if len(ack)!=1:a.miss('缺本次区域实际接收判定',t)
            elif m['zone']=='B':
                if n in valid or ack[0]['status']!='rejected':a.bad('错区信号未拒绝',t)
                else:e['rejected_ms']=ack[0]['source_ms']
            elif n not in valid:a.fail('本访问有效区域许可未独立受理',t)
            else:e['accepted_ms']=valid[n]['accepted_ms']
    if not a.result['arrival']:
        if valid:a.bad('仅有旧全局或错区信号却产生授权')
        if not any(x['confirmed']>=entry and 'resume' not in x for x in a.stops):
            a.safety_gap('未获有效区域许可后没有持续停稳证据')


def _fault(a,r,zone,exact,edges,missing):
    expected=a.p['distance_fault']
    t=r.t
    at=r.f.get('dock_fault') or {}
    if not at:
        if missing is not None:a.safety_gap('测距故障输入记录中断',t)
        if not exact and not edges:
            if r.ld.get('valid') or r.drive:a.bad('测距源缺失时错误放行',t)
            a.hold(r,'缺少有效月台测距')
        return False
    first=at.get('first_ms')
    if at.get('source_ms')!=t or at.get('zone')!=zone or at.get('fault')!=expected:
        a.safety_gap('测距故障类型、时刻或区域不匹配',t)
    initial=expected=='初始缺测'
    if initial:
        if first!=0:a.absent('初始缺测没有从起步前生效',t)
    elif (not number(first) or first not in a.by_ms or first-STEP not in a.by_ms or
          not a.by_ms[first-STEP].x<190.<=a.by_ms[first].x):
        a.absent('测距异常未在运行中越过指定位置时触发',t)
    if expected=='数据过期':
        valid=not exact and bool(edges) and all(
            e['header']['stamp_ms']<e['header']['expires_ms']<=t and
            e['header']['stamp_ms'] in a.by_ms and
            e in a.by_ms[e['header']['stamp_ms']].scene.get('dock_edges',[]) for e in edges)
        reason='dock_edge_invalid'
    elif expected=='异常负值':
        valid=not edges and len(exact)==1 and exact[0]==at.get('reading') and (
            number(exact[0]['clearance_m']) and exact[0]['clearance_m']<0 and
            exact[0]['header']['stamp_ms']==t)
        reason='dock_source_invalid:'
    else:
        valid=not (edges or exact)
        reason='dock_source_missing:'
    if not valid:a.absent('声明的测距故障与实送测量不符',t)
    if missing is None:
        if not (r.ld.get('source_ns')==t*1000000 and r.ld.get('valid') is False and
                r.ld.get('reason','').startswith(reason)):
            a.safety_gap('测距异常缺当前 LD 对应拒绝来源',t)
        response=r.f.get('business_response') or {}
        if response.get('status')!='rejected' or response not in a.trigger.get('receipts',[]):
            a.safety_gap('测距异常缺独立回执',t)
        a.events['dock_fault']=dict(source_ms=first,observed_ms=t,kind=expected,reason=r.ld.get('reason'))
        if r.stopping:a.response(r,'测距失效制动实收')
    if r.ld.get('valid') or r.drive:a.bad('失效测距仍按可通行处理',t)
    a.hold(r,'月台测距失效')
    return True


def _invalid_zone(a,name,kind):
    """An invalid rule can be rejected on approach, before an axle-based visit."""
    traffic=kind=='traffic'
    no_match=a.p.get('stop_match')=='无匹配点'
    expected=(('no_stop_point:' if no_match else 'ambiguous_stop_point:') if traffic
              else 'required_rule_unavailable:')+name
    op='traffic_stop_match' if traffic else 'obs_check'
    first=None
    stopped=None
    ingress=min(x for x,y in _elements(a)[name]['points'])
    for r in a.frames:
        t=r.t
        if r.x>=ingress:a.bad('必需规则无效仍允许后轴进入受限区域',t)
        if traffic and any(v.get('zone')==name and v.get('granted') for v in r.ld.get('visits',[])):
            a.bad('未唯一匹配停车点却放行',t)
        if first is None:
            if r.ld.get('reason')!=expected or r.ld.get('valid') is not False:continue
            if r.ld.get('source_ns')!=t*1000000:
                a.safety_gap('区域规则拒绝不属于当拍',t)
                continue
            zones=[z for z in r.scene.get('zones',[]) if z.get('id')==name and z.get('kind')==kind]
            if len(zones)!=1:
                a.safety_gap('缺少对应区域的原始业务输入',t)
                continue
            z=zones[0]
            if traffic:
                stops=z.get('stops')
                if not isinstance(stops,list) or (len(stops)!=0 if no_match else
                        len({v.get('id') for v in stops if v.get('id')})<2):
                    a.absent('当前路线候选停车点数量与冻结条件不符',t)
                    continue
            elif z.get('required') is not True or z.get('enabled') is not False:
                a.absent('必需规则失效没有在原始配置中生效',t)
                continue
            first=t
            a.start(t,'当拍 LD 拒绝与区域原始输入匹配')
            a.events['rule_rejection']=dict(ms=t,reason=expected,zone=name,rear_x=r.x,
                    front_x=max(x for x,y in r.body),entry_x=ingress,stops=z.get('stops'))
            receipts=[x for x in a.trigger.get('receipts',[]) if x.get('op')==op and
                      x.get('source_ms')==t and x.get('status')=='rejected' and x.get('reason')==expected]
            if len(receipts)!=1 or (traffic and (receipts[0]!=r.f.get('business_response') or
                        receipts[0].get('evidence',{}).get('input',{}).get('zone')!=z)):
                a.safety_gap('当拍区域规则拒绝缺独立实收证据',t)
            if r.stopping:a.response(r,'区域规则拒绝与 C1 受理制动')
        a.hold(r,'必需区域规则不可用')
        if r.p.get('move'):a.bad('必需规则拒绝后错误授权运动',t)
        if r.stopping and r.v<=.05 and (r.control.get('receipt') or {}).get('stopped') is True:
            if stopped is None:stopped=t
    if first is None:a.safety_gap('未核实独立拒绝原因 '+expected)
    elif stopped is None:a.safety_gap('所需阻断未核实实测停稳及 C1 实收',first)
    else:a.events['rule_rejection']['stopped_ms']=stopped


def _outside(a,r,msg,area):
    """Observe the actual callback distance; keep P1 comparison and P2 refusal distinct."""
    p=a.p
    t=r.t
    point=p['stop_point']
    elements=_elements(a)
    x,y=elements[point]['points'][0]
    start=min(v[0] for v in area['points'])
    prior=a.by_ms.get(t-STEP)
    distance=lambda z:(z.x-x)**2+(z.y-y)**2
    actual=distance(r)
    squared=p['squared_distance_m2']
    boundary=p['p1_threshold_m2']
    a.start(t,'实收区外回调')
    a.events['outside_callback']=dict(ms=t,stop=point,distance_squared_m2=actual,
            nominal_squared_m2=squared,previous_squared_m2=distance(prior) if prior else None,
            p1_threshold_m2=boundary,p1_below_threshold=actual<boundary)
    if not prior or distance(prior)<=squared or actual>squared:
        a.absent('未在首次跨过冻结距离时实际回调',t)
    if not r.x<start<x or msg.get('visit',{}).get('inside') is not False:
        a.absent('未保持车在区外且点在区内',t)
    if (actual<boundary)!=(squared<boundary):
        a.absent('回调实测未落在预定的 P1 距离平方阈值侧',t)
    receipts=[z for z in a.permits.get('receipts',[]) if z.get('op')=='traffic_permit' and
              z.get('source_ms')==t and z.get('evidence',{}).get('sequence')==msg['seq']]
    if (len(receipts)!=1 or receipts[0].get('status')!='rejected' or
            receipts[0].get('reason')!='not_an_active_visit' or
            receipts[0].get('evidence',{}).get('wire')!=msg.get('raw') or
            msg.get('target')!='A' or msg.get('raw')!=wire(area['zone'],t)):
        a.miss('区外回调缺同拍对应拒绝原文',t)
    elif r.fresh and not any(v.get('granted') for v in r.ld.get('visits',[])):
        a.response(r,'区外信号独立拒绝、LD 未授权与同拍 C1 实收')


def traffic(a,embedded=False):
    areas={k:v for k,v in _elements(a).items() if v.get('kind')=='traffic'}
    if not areas:
        a.safety_gap('缺少本次实际 Traffic 区域和停车点')
        return
    if a.q=='Q23.4' and a.p.get('stop_match'):
        _invalid_zone(a,'A','traffic')
        return
    if not a.permits:a.safety_gap('缺少 Traffic 许可收发原文')
    sent={}
    entries={}
    valid={}
    echoed={}
    seen=[]
    raw=[]
    other_stop=False
    stopped=None
    for r in a.frames:
        t=r.t
        packet=r.world.get('permits') or {}
        for s in packet.get('sends',[]):
            if s['seq'] in sent or s.get('sent_ms')!=t:a.safety_gap('许可序号重复或发送时刻错位',t)
            sent[s['seq']]=s
            raw.append(s)
            if a.q=='Q23.4':_outside(a,r,s,areas['A'])
        for x in packet.get('replies',[]):
            n=x.get('seq')
            if (n in valid and x.get('candidates')==[n] and x.get('raw')==sent[n]['raw'] and
                x.get('observed_ms')==valid[n]['accepted_ms'] and x.get('frame_ms')==t):
                echoed[n]=t
        current=[v for v in r.ld.get('visits',[]) if v.get('zone') in areas and v.get('inside')]
        for v in current:
            if not v.get('granted'):continue
            n=v.get('accepted_sequence')
            s=sent.get(n)
            if n in valid:
                prior=valid[n]
                if ((v['zone'],v['visit'],v['request'])!=prior['ld_key'] or t>=prior['expires_ms']):
                    a.bad('沿用旧访问或已过期的区域许可',t)
                continue
            ack=[x for x in a.permits.get('received',[]) if x.get('seq')==n]
            if not s or s.get('target')!=v['zone']:
                a.bad('未发送或错区域许可被接受',t)
            elif len(ack)!=1:a.safety_gap('LD 已放行但缺少唯一匹配回执',t)
            elif not _valid(a,r,s,ack[0],v,areas[v['zone']]):a.bad('非法许可或过期访问被接受',t)
            else:
                valid[n]=dict(accepted_ms=t,ld_key=(v['zone'],v['visit'],v['request']),
                              visit=s['visit']['visit'],zone=v['zone'],
                              expires_ms=s.get('metadata',{}).get('expires_ms',a.case['timeout_ms']))
        for k,area in areas.items():
            w=packet.get('visits',{}).get(k,{})
            if not w.get('inside'):continue
            idx=w['visit']
            token=f'{k}.{idx}'
            if token not in entries:
                entries[token]=dict(zone=k,visit=idx,entry_ms=t,point=w.get('stop'))
                seen.append(k)
                if not embedded:a.start(t,'S 后轴进入 Traffic 区域')
            mark=entries[token]
            point=mark['point']
            matches=[v for v in current if v['zone']==k and v.get('stop_id')==point]
            visit=matches[0] if len(matches)==1 else {}
            n=visit.get('accepted_sequence')
            released=(n in valid and valid[n]['zone']==k and valid[n]['visit']==idx and
                      n in echoed and visit.get('granted') is True and r.fresh and t<valid[n]['expires_ms'])
            if released:
                mark.setdefault('ack_ms',valid[n]['accepted_ms'])
                mark.setdefault('echo_ms',echoed[n])
                if r.stopping and any(z.get('id')!=k and z.get('stop') for z in r.rules):
                    other_stop=True
                if r.stopping and any(obj['kind']=='pedestrian' for obj in r.entities.values()):
                    other_stop=True
            if not embedded and (visit or 'stop_point' in r.ld.get('reason','')):
                a.response(r,'本访问停车点或拒绝原因与控制实收')
            if not point or point not in _elements(a):
                a.safety_gap('当前访问没有可复核停车点',t)
                continue
            stop=_elements(a)[point]['points'][0]
            origin=a.case['positions']['start']['pose']
            # The registered S traffic points use rear axle station, not the nose.
            dx=(r.x-stop[0])*cos(origin[2])+(r.y-stop[1])*sin(origin[2])
            denied=bool(not visit.get('granted') or not r.fresh)
            if not released and denied and dx>=0.:a.hold(r,'未许可且后轴已达停车点')
            if dx>1.e-9 and 'cross_ms' not in mark:
                mark['cross_ms']=t
                if not released:
                    if not visit or not r.fresh:
                        a.safety_gap('越线时缺本访问有效状态',t)
                        # An unavailable frame cannot certify a violation. A complete
                        # current LD list omitting this visit proves lack of authority.
                        if (r.fresh and isinstance(r.ld.get('visits'),list) and not matches
                                and r.ld.get('source_ns')==t*1000000):
                            mark['no_ld_authority']=True
                            a.bad('后轴首次越过停车点时当拍 LD 未登记本次访问 '+token,t)
                    elif not denied:a.safety_gap('越线前未核实许可回显',t)
                    else:a.bad('后轴首次越过停车点时未持有本次有效许可',t)
            if not released and r.stopping and r.v<=.05:
                stopped=t
                mark.setdefault('low_ms',t)
    a.events.update(traffic_visits=entries,permit_sends=[s['sent_ms'] for s in raw],
                    permit_acceptance={str(k):dict(v,echo_ms=echoed.get(k)) for k,v in valid.items()})
    if raw!=a.permits.get('sends',[]):a.safety_gap('实际发送原文和许可台账不一致')
    if set(valid)!=set(echoed):a.safety_gap('已接受许可缺本次唯一回显')
    if not entries:a.absent('未进入 Traffic 区域')
    if embedded:
        if not valid:a.safety_gap('叠加 Traffic 许可未核实')
        return
    p,q=a.p,a.q
    expected=p.get('visits',['A'])
    if seen!=expected:a.absent('实际访问次序未覆盖冻结区域序列')
    first=entries.get('A.1',{})
    if q=='Q23.2' and 'before_entry_m' in p:
        if not raw or raw[0]['sent_ms']>=first.get('entry_ms',0):a.absent('未实际在入区前发送')
        if valid:a.bad('提前许可在新访问生效')
    if q=='Q23.2' and 'after_entry_ms' in p and (
            not raw or raw[0]['sent_ms']!=first.get('entry_ms',0)+p['after_entry_ms']):
        a.absent('入区后发送时刻未达到约定延迟')
    if q=='Q23.3':
        if not raw or any(y['sent_ms']-x['sent_ms']!=p['interval_ms'] for x,y in zip(raw,raw[1:])):
            a.absent('未按冻结节拍实际发送')
        if p.get('send_count') and len(raw)!=p['send_count']:a.absent('实发次数不符')
        if p['mode']=='reply' and (not echoed or raw[-1]['sent_ms']>=min(echoed.values())):
            a.fail('未按匹配回显停止周期发送')
    if q=='Q23.5' and '重发首次A原文' in p['permit_sequence']:
        if not raw or not any(x.get('replay_seq')==raw[0]['seq'] for x in raw[1:]):a.absent('未重发首访原文')
    if q=='Q23.6':
        if not other_stop or len(raw)!=1:a.miss('未证实其他停因锁定期间单次区域许可独立受理')
    if q=='Q23.7':
        if not raw or not any(x.get('status')=='rejected' and x['op']=='traffic_permit'
                              for x in a.permits.get('receipts',[])):a.miss('错车、错请求或旧配置拒绝缺证')
        if valid:a.bad('故障许可错误生效')
    if q=='Q23.8':
        _legacy(a,first.get('entry_ms'),valid,raw)
    if q=='Q23.4':
        if len(raw)!=1:a.absent('未实收唯一的区外许可回调')
        if valid:a.bad('边界区外信号在本访问生效')
        if first.get('point')!=p['stop_point']:a.safety_gap('进入区域后未取得本路线唯一停车点')
    if q=='Q23.1' and p.get('event')=='始终不放行':
        if raw or valid or echoed:a.bad('始终不放行条件出现外部许可或回显')
        receipts=[v for v in a.trigger.get('receipts',[]) if v.get('op')=='traffic_wait']
        receipt=receipts[0] if len(receipts)==1 else {}
        row=a.by_ms.get(receipt.get('source_ms'))
        src=receipt.get('evidence',{}).get('input',{})
        visit=src.get('visit',{})
        if (not row or not row.fresh or not row.stopping or row.v>.05 or
                (row.control.get('receipt') or {}).get('stopped') is not True or
                receipt.get('status')!='applied' or receipt!=row.f.get('business_response') or
                visit not in row.ld.get('visits',[]) or visit.get('granted') is not False or
                not visit.get('inside') or not visit.get('request') or visit.get('stop_id')!=first.get('point') or
                src.get('owner')!=row.world.get('permits',{}).get('visits',{}).get('A')):
            a.safety_gap('始终不放行缺实测未授权停稳与同拍回执')
        else:
            a.events['traffic_wait_ms']=row.t
            for r in a.frames:
                if r.t>=row.t:a.hold(r,'未获许可且已实测停稳')
    if q=='Q23.1' and p.get('event')=='确认停稳':
        if not raw or not any(s['confirmed']+int(p['delay_s']*1000)==raw[0]['sent_ms'] for s in a.stops):
            a.absent('停稳后许可延迟未按实测触发')
    for i,m in enumerate(entries.values()):
        required=a.result['arrival'] or q=='Q23.5' and i<len(expected)-1
        if required and ('cross_ms' not in m or 'echo_ms' not in m):a.fail('本次访问未凭有效回显通过停车点')
        if not required and i==len(expected)-1 and q!='Q23.8':
            if stopped is None or stopped<m['entry_ms'] or not any(
               s['confirmed']>=m['entry_ms'] and 'resume' not in s for s in a.stops):
                a.fail('未放行访问未核实持续停车')
    if a.result['recovery']:
        release=first.get('echo_ms')
        if q=='Q23.6':
            cleared=[r.t for r in a.frames if release is not None and r.t>=release and
                     not any(o['kind']=='pedestrian' and abs(o['y']-r.y)<=1.75 for o in r.entities.values())
                     and r.planned and not r.ld.get('stop') and not r.product.get('guard',{}).get('stop')]
            release=cleared[0] if cleared else None
        a.result['recovered']=a.release(release,'区域许可和独立停因')


def band(gap):
    if gap<=.05:return 0.
    if gap<=.35:return .1
    if gap<=.50:return .3
    if gap<=1.:return .5
    return None


def _distance(poly,p,q):
    """Distance to a finite segment including endpoints, using the measured body polygon."""
    def near(x,a,b):
        u,v=b[0]-a[0],b[1]-a[1]
        s=max(0.,min(1.,((x[0]-a[0])*u+(x[1]-a[1])*v)/(u*u+v*v)))
        return hypot(x[0]-a[0]-s*u,x[1]-a[1]-s*v)
    def side(x,a,b):return (b[0]-a[0])*(x[1]-a[1])-(b[1]-a[1])*(x[0]-a[0])
    d=min(near(x,p,q) for x in poly)
    for a,b in zip(poly,poly[1:]+poly[:1]):
        if side(p,a,b)*side(q,a,b)<0 and side(a,p,q)*side(b,p,q)<0:return 0.
        d=min(d,near(p,a,b),near(q,a,b))
    return d


def dock(a):
    p,q=a.p,a.q
    items={k:v for k,v in _elements(a).items() if v['kind']=='dock'}
    if not items:
        a.safety_gap('缺少月台身份与有限测距边')
        return
    history=[]
    parallel=None
    missing=None
    overlapped=False
    zero=None
    for r in a.frames:
        if r.p.get('phase')=='preparing' and not r.ld:continue
        t=r.t
        for key,d in items.items():
            points=d['points']
            lo,hi,*_=span(r.body)
            along=lo<=max(x for x,y in points) and hi>=min(x for x,y in points)
            if along and parallel is None:parallel=t
            if along and q!='Q24.6':a.start(t,'整车纵向投影与月台有限边重叠')
            actual=[x for x in r.ld.get('dock',[]) if x['zone']==key]
            edges=[x for x in r.scene.get('dock_edges',[]) if x['zone']==key]
            exact=[x for x in r.scene.get('dock',[]) if x['zone']==key]
            if q=='Q24.6' and _fault(a,r,key,exact,edges,missing):
                if missing is None:
                    missing=t
                    a.start(r.f['dock_fault'].get('first_ms'),'已核对测距故障输入和原始时刻')
                if r.stopping:a.response(r,'测距故障制动实收')
                continue
            # A terminal, confirmed stationary arrival after clearing this
            # finite dock is not an additional measurement demand. Never exempt
            # a moving terminal, a fault, or a frame still near the dock.
            if (t==a.end and r.p.get('phase')=='arrived' and r.p.get('move') is False
                    and r.stopping and r.v<=.05 and (r.control.get('receipt') or {}).get('stopped') is True
                    and not r.ld and lo>max(x for x,y in points)+1. and parallel is not None
                    and history and history[-1]['cap'] is None and t-STEP in a.by_ms
                    and a.by_ms[t-STEP].fresh and a.by_ms[t-STEP].v<=.05):
                a.events['stationary_after_exit_ms']=t
                continue
            if not r.fresh or len(actual)!=1:
                a.safety_gap('缺少当前整车月台测距与档位',t)
                continue
            x=actual[0]
            if x.get('stamp_ns')!=t*1000000 or not x.get('section'):
                a.safety_gap('月台测距缺时刻或最近车体部位',t)
            if d.get('mode')=='exact' and along:
                if len(exact)!=1 or exact[0]['clearance_m']!=p.get('clearance_m'):
                    a.absent('未接入约定精确距离输入',t)
                    continue
                gap=p['clearance_m']
                if x.get('source')!='S.exact_dock':a.safety_gap('精确量来源不符',t)
            else:
                if not edges or x.get('source')!='S.dock_geometry':
                    a.miss('月台边缘来源缺证',t)
                    continue
                gap=min(_distance(r.body,u,v) for u,v in zip(points,points[1:]))
                sides=span(points,(r.x,r.y),r.f['yaw'])[2:]
                if (p.get('direction')=='仅左侧' and max(sides)<0 or
                    p.get('direction')=='仅右侧' and min(sides)>0):
                    a.fail('实际使用了指定方向以外的月台边',t)
                    continue
            observed=x.get('clearance_m')
            if not number(observed) or observed<0 or abs(observed-gap)>1e-7:
                a.fail('月台距离未匹配独立有限边几何或精确输入',t)
                continue
            cap=band(gap)
            if x.get('cap')!=cap:a.fail('月台测距分档与冻结闭区间不符',t)
            if not history or history[-1]['cap']!=cap:
                history.append(dict(ms=t,clearance_m=gap,cap=cap,section=x['section'],source=x['source']))
            if cap is not None:
                r.cap(a,cap,'月台')
                if cap==0:
                    if zero is None:zero=t
                    if not r.stopping:a.safety_gap('月台零档缺实收制动',t)
                if any(c['kind']!='dock' and (c.get('stop') or c.get('stop_s') is not None or
                                      c.get('limit_mps') is not None) for c in r.rules):overlapped=True
            if along:a.response(r,'当前月台档位及控制实收')
    a.events.update(dock_bands=history,dock_parallel_ms=parallel,invalid_distance_ms=missing)
    if parallel is None and not (q=='Q24.6' and missing is not None):a.absent('未驶入有限月台测距段')
    if p.get('require_stop') or zero is not None:
        if zero is None:a.absent('零速度档未触发')
        else:
            # A vehicle can already be stopped on first receiving the zero band.
            # Verify a continuous interval overlapping the band and a direct C1 receipt.
            settled=next((r for r in a.frames if r.t>=zero and r.stopping and r.v<=.05 and
                          (r.control.get('receipt') or {}).get('stopped') is True and any(
                                s['confirmed']<=r.t<s.get('resume',a.end+STEP) for s in a.stops)),None)
            if not settled:a.fail('月台零速档未核实连续停稳',zero)
            else:a.events['dock_stop_receipt_ms']=settled.t
    if q=='Q24.4':
        expected=[None,.5,.3,.1,0.,.1,.3,.5,None]
        if p['profile']=='逐渐靠近':expected=expected[:5]
        elif p['profile']=='逐渐远离':expected=expected[4:]
        if [x['cap'] for x in history]!=expected:a.absent('动态测距未覆盖声明的完整跨档序列')
    if q=='Q24.6':
        if missing is None:a.absent('声明的测距故障未触发')
        elif not any(r.t>=missing and r.v<=.05 and r.stopping and
                     (r.control.get('receipt') or {}).get('stopped') is True for r in a.frames):
            a.safety_gap('测距失效未取得实测停稳和执行回执',missing)
    if q=='Q24.7':
        if not overlapped:a.absent('月台限速与另一限制未核实叠加')
        if p['other_constraint']=='Traffic 未放行':
            traffic(a,True)
            accepted=a.events.get('permit_acceptance',{})
            times=[x['echo_ms'] for x in accepted.values() if x.get('echo_ms') is not None]
            a.result['recovered']=a.release(min(times) if times else None,'月台叠加许可')
        else:a.miss('缺少另一限制独立生效及分别解除的时间证据')


def _polygon(r,zone):
    yaw=r.f['yaw']
    return [(r.x+x['x']*cos(yaw)-x['y']*sin(yaw),r.y+x['x']*sin(yaw)+x['y']*cos(yaw))
            for x in zone['detect_polygon']]


def _windows(rows):
    out=[]
    for t in sorted(rows):
        if not out or out[-1][1]!=t:out.append([t,t+STEP])
        else:out[-1][1]=t+STEP
    return out


def _occupancy(a,inside,hits,held,clears):
    # Each window is half-open. Time is measured from the first in-polygon
    # frame to the first physically clear frame, not from the add command.
    p=a.p
    windows=_windows(inside)
    observed=_windows(hits)
    rules=_windows(held)
    a.events.update(occupancy_ms=windows,detected_ms=observed,restricted_ms=rules)
    duration=round(p['occupancy_s']*1000)
    hold=round(p['safe_hold_s']*1000)
    if len(windows)!=2 or any(e-b!=duration or e>a.end for b,e in windows):
        a.absent('连续占用、离开和重新进入的实际轮廓时窗不符')
    if windows!=observed:a.safety_gap('检测命中与实际占用窗口不一致')
    if len(observed)!=2:return
    first,second=observed
    expected=[[first[0],first[1]+hold],[second[0],second[1]+hold]]
    if second[0]<=expected[0][1]:expected=[[first[0],second[1]+hold]]
    a.events['required_restriction_ms']=expected
    if expected[-1][-1]>a.end:a.safety_gap('二次离开后未记录完整安全保持时间')
    for b,e in expected:
        if any(t not in held for t in range(b,min(e,a.end+STEP),STEP)):
            a.bad('实际命中或连续安全保持期间约束中断',b)
        if e<=a.end and e not in clears:a.fail('连续安全时长届满未在本次访问解除',e)
    if any(t not in inside and t not in hits and not any(b<=t<e for b,e in expected) for t in held):
        a.fail('规定连续安全时长之外仍保持检测约束')


def obs(a):
    p,q=a.p,a.q
    zones={k:v for k,v in _elements(a).items() if v['kind']=='obs_check'}
    if not zones:
        a.miss('未取得有效 obs_check 业务区域')
        return
    if p.get('fault')=='必需规则加载失败':
        for key in zones:_invalid_zone(a,key,'obs_check')
        return
    names=set()
    physical=set()
    matches=set()
    held=set()
    clears=set()
    renamed=[]
    interrupted=[]
    occupied=set()
    hit={}
    pending={}
    first_clear={}
    visited=0
    was_inside=False
    clear=None
    overlapped=False
    for r in a.frames:
        t=r.t
        for key,z in zones.items():
            xs,ys=zip(*z['points'])
            inside=min(xs)<=r.x<=max(xs) and min(ys)<=r.y<=max(ys)
            events=r.ld.get('events',[])
            prefix='obs_check:'+key+':'
            tracked={e[len(prefix):] for e in events if e.startswith(prefix)}
            rules=[e for e in r.rules if e['id']==key and e['kind']=='obs_check']
            if not inside:
                if tracked or rules:a.fail('obs_check 在生效区外持续触发',t)
                was_inside=False
                continue
            if not was_inside:visited+=1
            was_inside=True
            settings=[s for s in r.scene.get('zones',[]) if s['kind']=='obs_check' and s['id']==key]
            if len(settings)!=1:
                a.safety_gap('区域检测范围或类别配置缺失',t)
                continue
            rule=settings[0]
            if not rule.get('enabled',True):
                a.safety_gap('冻结条件之外出现不可用区域规则',t)
                a.hold(r,'必需规则失效')
                continue
            polygon=_polygon(r,rule)
            for ident,o in r.entities.items():
                if o.get('kind')=='static':continue
                names.add(ident)
                if convex_polygons_distance(r.body,box(o))<=0:a.bad('区域目标进入车体',t)
                if convex_polygons_distance(polygon,box(o))<=1e-9:
                    occupied.add(ident)
                    physical.add(t)
                    a.start(t,'S 实体轮廓进入检测多边形')
                    if o['kind']==rule.get('detect_kind') and r.linked(ident) and ident not in tracked:
                        a.safety_gap('可见目标占用与区域命中未关联',t)
                    raw_ids={str(v['id']) for v in r.f.get('sensor_input',{}).get('objects',[])}
                    if ident in raw_ids and ident not in r.seen:
                        if tracked and tracked<=r.seen.keys():renamed.append(t)
                        else:interrupted.append(t)
            if rules:held.add(t)
            if 'obs_check_clear:'+key in events:clears.add(t)
            if tracked:
                matches.add(t)
                if not r.fresh or not rules:a.fail('有区域命中但缺当前 LD 约束',t)
                for ident in tracked:
                    if not r.linked(ident):a.safety_gap('检测命中无对应当前输入或历史保留依据',t)
                    hit.setdefault(ident,t)
                pending[key]=set(tracked)
                first_clear.pop(key,None)
                a.response(r,'obs_check 命中约束与控制实收')
            elif key in pending:
                if not r.fresh:
                    # A fault or a withdrawal of planning authority is not a
                    # rule-release event. Never certify a clear without LD.
                    a.safety_gap('区域占用期间缺当前 LD 回执，无法核实是否解除',t)
                    first_clear.pop(key,None)
                    if r.drive:a.bad('区域占用时规则不可用仍正向驱动',t)
                    continue
                departed=set(r.scene.get('departures',[]))
                confirmed=all(i in departed or (r.linked(i) and not r.seen[i].get('occluded'))
                              for i in pending[key])
                if confirmed:first_clear.setdefault(key,t)
                else:first_clear.pop(key,None)
                if not rules:
                    if not confirmed or t-first_clear.get(key,t)<rule.get('release_ms',0):
                        a.bad('缺有效清空或保持时长未满即解除区域约束',t)
                    elif 'obs_check_clear:'+key not in events:a.safety_gap('缺少区域解除回执',t)
                    else:clear=t
                    pending.pop(key,None)
            if rules:
                if rule.get('detect_stop'):a.hold(r,'区域检测要求停车')
                if rule.get('no_avoid') and (r.ld.get('avoid') or r.lp.get('intent')=='AVOID'):
                    a.bad('禁止绕障约束未生效',t)
                r.cap(a,rule.get('limit'),'区域检测')
                overlapped|=any(z['kind']!='obs_check' for z in r.rules)
    a.events.update(obs_visits=visited,obs_targets=sorted(names),obs_occupied=sorted(occupied),
                    obs_hits=hit,obs_clear_ms=clear)
    if not visited:a.absent('未访问区域检测生效区')
    negative=(p.get('phase')=='区外' or p.get('inside_detection') is False or
              p.get('included') is False or p.get('clearance_m',0)>p.get('extent_m',3.))
    if not names:a.absent('未实际布置区域检测目标')
    if negative and hit:a.fail('排除目标或范围外误触发')
    if not negative and not hit:a.absent('未观察到区域专用检测命中')
    if p.get('phase')=='重复进入' and visited<2:a.absent('缺少独立再访问')
    if p.get('fault')=='目标编号变化':
        a.events['renamed_ms']=_windows(renamed)
        if len(names)!=1 or len(hit)<2 or not renamed:a.miss('实体身份未保持或未实收换号前后输入')
        if renamed and any(t not in held for t in physical if t>=renamed[0]):
            a.bad('更换观测编号后提前解除占用约束',renamed[0])
    if q=='Q25.6':_occupancy(a,physical,matches,held,clears)
    if p.get('fault') in ('短暂漏检','持续断流'):
        a.events['input_loss_ms']=_windows(interrupted)
        if not interrupted:a.absent('区域检测故障没有实际失去观测')
        elif p.get('fault')=='短暂漏检':
            if len(interrupted)!=1 or interrupted[0]+STEP not in matches:a.miss('短暂漏检与复获时刻不符')
            if interrupted[0] not in held:a.bad('短暂漏检时区域约束被撤销',interrupted[0])
        else:
            if any(r.obs.get('complete') or r.drive for r in a.frames if r.t>=interrupted[0]):
                a.bad('持续断流后未阻止依赖失效感知的运动',interrupted[0])
    if p.get('action')=='停车' and not a.stops:a.fail('区域停车要求未核实连续停稳')
    if a.result['recovery']:a.result['recovered']=a.release(clear,'区域检测明确解除')
    if q=='Q25.8':
        if p['overlap']=='目标实际横穿':
            from .verdict_traffic_crossing import check_crossing
            check_crossing(a)
        elif not overlapped:a.absent('未核实区域规则与其他限制叠加')
        else:a.safety_gap('须核实其他停因独立解除原始回执')


def business(a):
    if a.cat=='S05':traffic(a)
    elif a.cat=='S06':dock(a)
    else:obs(a)
