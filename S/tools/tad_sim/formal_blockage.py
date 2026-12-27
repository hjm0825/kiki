"""Q26，复核分岔、实际停车位置及五个清障边界。离线轨迹不写入正式批次。"""
from collections import Counter
import gzip
import hashlib
import json
from math import dist,hypot
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from adapter.editable_world import Owner,Receiver,ego_box,object_id
from formal import PLAN,digest,require
from formal_scene import _source,BUNDLE,MAP,XODR
from pilot_events import _blockage
from pilot_yard import ROUTES
from road_export import sampled

LENGTHS={'A':100,'B':140,'C':180}
DELAYS=(5000,9950,10000,10050,None)
WALL=dict(op='add',id=26,x=205.,y=510.,yaw=0.,length=2.,width=6,height=1.)
SHUT={'Q26.4','Q26.5','Q26.6','Q26.7'}


def check_link(doc,a,b):
    """同时检查 OpenDRIVE 路段关系与分岔、汇入处的车道连接。"""
    before,after=a.get('id'),b.get('id')
    fork=b.get('junction')
    leave=a.get('junction')
    def expect(road,tag,other,junction,end):
        link,=road.findall('link/'+tag)
        if junction!='-1':
            require(link.get('elementType')=='junction' and link.get('elementId')==junction,'路口连接')
        else:
            require(link.get('elementType')=='road' and link.get('elementId')==other
                    and link.get('contactPoint')==end,'路段接点或方向')
    expect(a,'successor',after,fork,'start')
    expect(b,'predecessor',before,leave,'end')
    if fork!='-1':
        links=doc.findall(f"junction[@id='{fork}']/connection[@incomingRoad='{before}'][@connectingRoad='{after}']")
        require(len(links)==1 and links[0].get('contactPoint')=='start'
                and [l.attrib for l in links[0].findall('laneLink')]==[{'from':'-1','to':'-1'}],
                '分岔或汇合处不可沿原车道进入')


def geometry(site):
    require((site.bundle.identity,site.bundle.map_sha256,site.bundle.xodr_sha256)==(BUNDLE,MAP,XODR),'阻塞场地')
    doc=ET.parse(site.bundle.xodr_path).getroot()
    paths={}
    for code,keys in ROUTES.items():
        length=0.
        previous=None
        point=[150.,510.,0.]
        chain=[]
        lower=float('inf')
        for key in keys:
            ref=site.source.references[key]
            road,=doc.findall(f"road[@name='{key}']")
            line=sampled(ref)
            require(key not in site.audit['issues'] and ref['direction']==108 and ref['maxspeed']==1.5
                    and ref['width']['stations']==[[0.,3.,3.],[1.,3.,3.]]
                    and list(line[0])==list(point),'分支道路方向、宽度、限速或连续性')
            if previous:
                require(previous['end']==ref['start'],'分支节点不连通')
                check_link(doc,prior,road)
            lane,=road.findall(".//lane[@type='driving']")
            width,=lane.findall('width')
            require(lane.get('id')=='-1' and [float(width.get(k)) for k in ('sOffset','a','b','c','d')]==[0,6,0,0,0],
                    '路面实际可行驶宽度')
            step=0.
            for a,b in zip(line,line[1:]):
                step+=dist(a,b)
                # 用每一小段的外接矩形求至全幅障碍的保守下界。仅排除指定实体。
                dx=max(204.-max(a[0],b[0]),min(a[0],b[0])-206.,0.)
                dy=max(507.-max(a[1],b[1]),min(a[1],b[1])-513.,0.)
                lower=min(lower,hypot(dx,dy))
            require(abs(step-float(road.get('length')))<1e-7,'导出分段长度')
            chain.append(dict(name=key,road_id=road.get('id'),length_m=step))
            point=line[-1]
            length+=step
            prior,previous=road,ref
        require(list(point)==[250.,510.,0.] and abs(length-LENGTHS[code])<1e-7
                and chain[0]['length_m']==42 and chain[-1]['length_m']==15,'实际端点、分岔、汇合或总长')
        if code=='A':
            require(lower==0 and all(p[1]==510 for k in keys for p in site.source.references[k]['points'])
                    and site.source.references['pilot_a']['points']==[[201.,510.,0.],[226.,510.,0.]],
                    '全幅阻塞直段')
        else:
            require(lower>3,'备选道路与全幅阻塞范围重叠')
        paths[code]=dict(links=chain,length_m=length,wall_to_reference_lower_m=lower)
    return paths


def parking(pose,shape):
    corners=ego_box(pose,shape)
    front=max(x for x,y in corners)
    require(abs(pose.speed)<=.05 and 150<=min(x for x,y in corners) and front<192
            and all(507<y<513 for x,y in corners) and abs(pose.yaw)<1e-5,'车身未在共用入口直段停稳')
    s=pose.x-150
    return dict(s_m=s,rear_to_fork_m=42-s,front_to_fork_m=192-front,front_to_wall_m=204-front,
                remaining_reference_m={k:v-s for k,v in LENGTHS.items()},
                geometric_branches=['B','C'],authorized_change=None)


def prepare(row):
    p=row['params']
    wait=p.get('clear_after_ms')
    require(row['clause']=='Q26.2' and 'clear_after_ms' in p and wait in DELAYS
            and p['keep_blocked']==(wait is None) and p['road_width_m']==6
            and p['persistent_after_s']==10,'清障边界配置')
    events={}
    if wait is not None:
        timer=dict(type='state',value=.05,hold_ms=1000,clearance=dict(barrier=dict(WALL),approach_m=25.,wait_ms=wait))
        events['q26_clear']=dict(condition=timer,actions=dict(remove=dict(command=dict(op='remove',id=26))))
    initial=[dict(event='q26_block',at_ms=0,command=dict(WALL))]
    if wait in (5000,10000,10050):
        require(_blockage(row,150.,510.)==dict(barriers=initial,draft=dict(events=events)),'与试跑清障指令不同')
    return initial,dict(elements={},events=events)


def exercise(row,shape):
    initial,program=prepare(row)
    delay=row['params']['clear_after_ms']
    # 起步后 1 m/s，里程 35 m 处停住，保持到阈值以后两步。
    stop=35050
    confirmed=stop+1000
    due=confirmed+delay if delay is not None else None
    owner=Owner('block_check',1,shape,initial,[],program=program)
    receiver=Receiver('block_check',1,program=program,shape=shape)
    changes=[]
    for ms in range(0,confirmed+10150,50):
        state=SimpleNamespace(x=150.+max(0,min(ms,stop)-50)/1000,y=510.,yaw=0.,speed=float(50<=ms<stop))
        packet=json.loads(json.dumps(owner.step(ms,state,[],[],dispatch_ms=0),allow_nan=False))
        actions=[('scene','q26_block',0,WALL)] if ms==0 else []
        current=receiver.accept(ms,packet,[],actions,state,dispatch_ms=0)
        alive=due is None or ms<due
        require(len(current)==int(alive) and not packet['ego_contacts'],'全幅障碍的存续时刻')
        if alive:
            item,=packet['entities']
            require(item['id']==object_id(WALL) and item['created_ms']==0 and
                    all(item[k]==WALL[k] for k in ('x','y','yaw','length','width','height')),'全幅覆盖变化')
        for result in packet['results']:
            require(result['trigger_ms']==ms==result['dispatch_ms']==result['effective_ms'] and not result['error'],
                    '清障动作没有在预期时刻生效')
            changes.append((ms,result['command']['op']))
        if due is not None:
            c=packet['clearances']['q26_clear']
            require(c['confirmed_ms']==(confirmed if ms>=confirmed else None)
                    and c['trigger_ms']==(due if ms>=due else None),'稳停及清障时钟漂移')
        if ms==confirmed:
            stopped=parking(state,shape)
    require(changes==([(0,'add'),(due,'remove')] if due else [(0,'add')]),'重复或缺失清障')
    return dict(steps=ms//50+1,stopped=stopped,confirmed_ms=confirmed,boundary_ms=confirmed+10000,
                removed_ms=due,last_ms=ms,actions=changes,registration=None,algorithm_ack=None)


def preflight(site,rows,shape):
    raw=gzip.decompress(_source().read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN and
            [digest(r) for r in rows]==[digest(r) for r in json.loads(raw)['conditions']],'冻结条件或序号变化')
    cases=[]
    for i,r in enumerate(rows):
        if r['category']!='S08':
            continue
        clause=r['clause']
        scope='授权或封路缺口' if clause in SHUT else '清障计时' if clause=='Q26.2' else '待独立验证'
        case=dict(condition=r['id'],cid=digest(r),clause=clause,positions=[3*i+n for n in (1,2,3)],scope=scope)
        if clause=='Q26.2':
            case.update(wait_ms=r['params']['clear_after_ms'],offline=exercise(r,shape))
        cases.append(case)
    counts=Counter(c['scope'] for c in cases)
    require(len({c['cid'] for c in cases})==48 and counts['授权或封路缺口']==24
            and tuple(c['wait_ms'] for c in cases if 'offline' in c)==DELAYS
            and {s for c in cases for s in c['positions']}==set(range(3679,3823)),'阻塞条件、位置或边界')
    return dict(bundle=BUNDLE,plan=PLAN,paths=geometry(site),counts=counts,cases=cases,formal_executed=0)
