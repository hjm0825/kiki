"""Q23 访问级参考条件。区域许可只在离线世界内传递，不向真实车辆发布。"""
from copy import deepcopy

from formal import require
from formal_permits import Y, disposition


def program(row,base):
    kind = disposition(row)
    p = row['params']
    require(kind not in ('单次访问','许可身份能力缺口') and not p['fixed_injection'],'访问对照范围')
    areas = deepcopy(base)
    key = 'entry'+p['entry']
    line = 'A'+p['entry']
    y = Y[p['entry']]
    events = {}
    def send(label,zone='A',visit=1,delay=0,**kwargs):
        cmd = dict(op='permit',mode='once',target=zone,metadata=dict(
            request=row['id'],vehicle='Ego_001',visit=visit),**kwargs)
        events[label] = dict(condition=dict(type='region',target=zone,edge='enter'),
                             delay_ms=delay,actions=dict(send=dict(command=cmd)))
        return events[label]
    if kind=='人工放行':
        send('manual')['condition'] = dict(type='manual')
    elif kind=='周期停止条件':
        event = send('period')
        event['actions']['send']['command'].update(mode='periodic',interval_ms=100,duration_ms=500)
    elif kind=='非标准停车点':
        if 'distance_m' in p:
            areas[line]['points'] = [[180.5,y]]
            station = 180.5-p['distance_m']
            send('outside')['condition'] = dict(type='line',points=[[station,y-1.5],[station,y+1.5]])
        elif p['stop_match']=='无匹配点':
            del areas['A']['entries'][key]
            del areas[line]
        else:
            areas['extra'] = deepcopy(areas[key])
            areas['candidate'] = dict(kind='stop',area='A',points=[[191.,y]])
            areas['A']['entries']['extra'] = 'candidate'
    elif kind=='错区或连续访问':
        areas.update(B=dict(kind='traffic',zone=24,points=[[220.,y-1.5],[240.,y-1.5],
                            [240.,y+1.5],[220.,y+1.5]],entries=dict(nextEntry='B1')),
                     nextEntry=dict(kind='trigger',points=[[220.,y-1.5],[220.,y+1.5]]),
                     B1=dict(kind='stop',area='B',points=[[230.,y]]))
        seq = p['permit_sequence']
        if seq[0]=='错区B':
            send('wrong',send_zone=24)
            send('correct',delay=100)
        else:
            send('first')
            if len(seq)==3:
                send('second','B')
                if seq[-1]!='不发新许可':
                    replay = seq[-1].startswith('重发')
                    event = send('again',visit=1 if replay else 2,**({'replay_seq':1} if replay else {}))
                    event['requires'] = ['second']
    elif kind=='独立停因':
        require(not p['resend'],'禁止补发')
        send('one')
    else:
        require(kind=='全局与区域回调','未处理的许可类型')
        for i,msg in enumerate(p['messages']):
            if msg['topic']=='/ui/traffic_state':
                send('regional',delay=i*100,send_zone=23 if msg['zone']=='A' else 24)
    return dict(elements=areas,events=events)


def path(p):
    """仅给区域状态机提供路径探针。环路段不代表原生道路、车辆转弯或导航轨迹。"""
    y = Y[p['entry']]
    points = [(170.,y),(182.,y)]
    visits = p.get('visits',['A'])
    if len(visits)>=2:
        points.append((222.,y))
    if len(visits)==3:
        points.extend([(245.,y),(245.,440.),(170.,440.),(170.,y),(182.,y)])
    yield points[0]
    for (x0,y0),(x1,y1) in zip(points,points[1:]):
        ticks = round((abs(x1-x0)+abs(y1-y0))*20)
        for i in range(1,ticks+1):
            yield x0+(x1-x0)*i/ticks,y0+(y1-y0)*i/ticks
