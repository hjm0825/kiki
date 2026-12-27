"""Q21 专项对照。仅关联冻结条件和原始位置，禁止用镜像、补测或诊断代替目标条件。"""
from collections import Counter

from formal import digest,require


def key(row):
    k = int(row['clause'].split('.')[1])
    p = row['params']
    w = p.get('width_m')
    if k in (1,5):
        return k,w
    if k in (2,3,4):
        require(w==1.8,'门洞比较净宽')
        return k,p['offset_m'],p['yaw_deg']
    if k in (6,7):
        turns = p['turns_deg']
        require(turns[0] in (-90,90) and turns==([turns[0]] if k==6 else [turns[0],-turns[0]]),'弯向')
        return k,w,p['radius_m'],turns[0]
    if k==8:
        return k,*p['widths_m'],p['transition_m']
    if k==9:
        ped = p['pedestrian']
        if ped is None:
            return (k,)
        return k,ped['front_gap_m'],ped['center_hold_s'],tuple(ped['offset_m'])
    if k==10:
        return k,p['action']
    if k in (11,12):
        require((k==11)==(p['other_mps']==1.),'基准会车速度')
        return k,w,p['other_mps']
    if k==14:
        return k,p['wall_m'],p['wall_side'],p['opposite_cargo_m']
    if k==15:
        require(('drop_frames' in p)!=('hole_length_m' in p),'漏检与真实缺口须分列')
        return k,p['side'],p.get('hole_length_m'),p.get('drop_frames')
    if k==16:
        return k,p['block']['front_gap_m'],'clear' in p
    raise ValueError('未知 Q21 条件')


def links(index,keys):
    k,*x = index
    peers = {}
    def other(side):
        return {'左':'右','右':'左'}[side]
    if k in (1,5):
        peers['同宽长短对照'] = (6-k,*x)
    if k in (2,3,4):
        d,a = x
        peers['镜像'] = (k,-d,-a)
        peers['正对基准'] = (1,1.8)
        if k==4:
            peers['仅偏移'] = (2,d,0)
            peers['仅旋转'] = (3,0,a)
            peers['同偏移反转'] = (4,d,-a)
    if k in (6,7):
        w,r,a = x
        peers['镜像'] = (k,w,r,-a)
        if k==7:
            peers['首弯单项'] = (6,w,r,a)
            peers['次弯单项'] = (6,w,r,-a)
    if k==8:
        a,b,l = x
        peers['反向收放'] = (8,b,a,l)
        if l:
            peers['突变'] = (8,a,b,0)
        peers['等宽窄段'] = (5,min(a,b))
    if k==9:
        if x:
            gap,hold,d = x
            peers['无人开口'] = (9,)
            peers['镜像'] = (9,gap,hold,d[::-1])
            peers['中心停留对照'] = (9,gap,5-hold,d)
        else:
            peers['无开口'] = (5,2.)
    if k==10:
        peers['其余单车道会车'] = sorted(z for z in keys if z[0]==10 and z!=index)
    if k in (11,12):
        peers['同宽其他速度'] = sorted((z for z in keys if z[0] in (11,12) and z[1]==x[0] and z!=index),
                                    key=lambda z:z[2])
    if k==14:
        wall,side,cargo = x
        peers['镜像'] = (14,wall,other(side),cargo)
        peers['对侧货物对照'] = (14,wall,side,0 if cargo else wall)
        if cargo:
            peers['同宽门洞'] = (1,round(6-2*wall,1))
    if k==15:
        side,hole,drop = x
        peers['镜像'] = (15,other(side),hole,drop)
        peers['连续双墙'] = (5,2.)
    if k==16:
        gap,clear = x
        peers['清障对照'] = (16,gap,not clear)
        peers['无阻塞'] = (5,2.)
    for name,value in peers.items():
        refs = value if isinstance(value,list) else [value]
        require(len(refs)=={'其余单车道会车':3,'同宽其他速度':2}.get(name,1) and
                len(refs)==len(set(refs)) and all(z in keys and z!=index for z in refs),'对照缺失 '+str((index,name)))
        yield name,[keys[z]['cid'] for z in refs]


def matrix(rows,ledger):
    keys = {}
    for i,row in enumerate(rows):
        if row['category']!='S03':
            continue
        index = key(row)
        require(index not in keys,'条件参数重复')
        keys[index] = dict(cid=digest(row),condition=row['id'],clause=row['clause'],
                           positions=[3*i+j for j in (1,2,3)])
    require(len(keys)==len(ledger)==390 and len({r['cid'] for r in ledger})==390,'专项条件数')
    source = {v['cid']:v for v in ledger}
    for index,v in keys.items():
        require(v['cid'] in source and all(v[k]==source[v['cid']][k] for k in ('positions','condition')),
                '条件与原始位置不符')
        v['comparisons'] = dict(links(index,keys))
        if index[0]==4:
            v['direction'] = '同向' if index[1]*index[2]>0 else '反向'
    require(Counter(v.get('direction') for v in keys.values())=={None:354,'同向':18,'反向':18},'组合方向')
    return list(keys.values())
