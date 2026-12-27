"""Q23 两入口的补充条件，按访问、入口候选、原始发送和重复原文分开回读。"""
from collections import Counter
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

from adapter.editable_world import Owner, Receiver
from adapter.traffic_permits import wire
from business_elements import inspect
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_permits import disposition, geometry
from formal_scene import BUNDLE
from formal_visit import path, program
from probes.isolated import ROOT
from site_map import SiteMap


def exercise(row,base,shape):
    cfg = program(row,base)
    p = row['params']
    kind = disposition(row)
    draft = dict(added=cfg['elements'],events=cfg['events'])
    info = inspect({},draft,actors=set())
    require(not info['issues'] and info['elements']==cfg['elements'],'许可草稿或停车点引用错误')
    world = Owner(row['id'],1,shape,[],[],program=cfg)
    receiver = Receiver(row['id'],1,program=cfg,shape=shape)
    visits,sends,raw = [],[],[]
    for i,(x,y) in enumerate(path(p)):
        ms = i*50
        state = SimpleNamespace(x=x,y=y,speed=1.,yaw=0.)
        packet = json.loads(json.dumps(world.step(ms,state,[],[],publish=raw.append),allow_nan=False))
        receiver.accept(ms,packet,[],[],state)
        permit = packet['permits']
        require(not permit['replies'] and not packet['results'],'不应产生算法回显或物理干预')
        for area,v in permit['visits'].items():
            if v.get('entered_ms')==ms:
                visits.append(dict(v,area=area))
        for s in permit['sends']:
            require(s['sent_ms']==ms and s['seq']==len(sends)+1,'许可发送时刻或顺序')
            sends.append(dict(s,pose=[x,y]))
    require([r['area'] for r in visits]==p.get('visits',['A']) and raw==[r['raw'] for r in sends],
            '访问顺序或发布原文')
    first = visits[0]
    require(first['visit']==1 and first['entered_ms']==10000,'入口到达')
    extra = {}
    expected = []
    if 'stop_match' in p:
        count = 0 if p['stop_match']=='无匹配点' else 2
        require(len(first['entry_candidates'])==count and first['stop'] is None and first['entry'] is None,
                '没有唯一停车点时错误匹配')
    else:
        require(first['entry']=='entry'+p['entry'] and first['stop']==p['stop_point'],'入口或停车点错配')
    if 'distance_m' in p:
        require(len(sends)==1 and not sends[0]['visit']['inside'],'区外测试必须在入区前发送')
        distance = cfg['elements'][p['stop_point']]['points'][0][0]-sends[0]['pose'][0]
        require(abs(distance-p['distance_m'])<1e-8,'停车点边界实测')
        extra.update(distance_m=distance,within_p1_threshold=distance**2<p['p1_threshold_m2'])
        expected = [wire(23,round(10500-p['distance_m']*1000))]
    elif kind=='周期停止条件':
        expected = [wire(23,t) for t in range(10000,10500,100)]
    elif kind=='错区或连续访问':
        seq = p['permit_sequence']
        if seq[0]=='错区B':
            expected = [wire(24,10000),wire(23,10100)]
        else:
            expected = [wire(23,10000)]
            require(visits[1]['entered_ms']==50000 and visits[1]['stop']=='B1','未识别区域 B')
            if len(seq)==3:
                expected.append(wire(24,50000))
                require(visits[2]['visit']==2 and visits[2]['stop']==p['stop_point'],'未建立新访问')
                if seq[-1]!='不发新许可':
                    reuse = seq[-1].startswith('重发')
                    expected.append(expected[0] if reuse else wire(23,visits[2]['entered_ms']))
                    require(sends[-1]['visit']['visit']==2 and sends[-1]['metadata']['visit']==(1 if reuse else 2)
                            and sends[-1]['replay_seq']==(1 if reuse else None),'访问重放与新许可混淆')
    elif kind=='独立停因':
        expected = [wire(23,10000)]
        extra.update(pending_stop_only=p['other_stop'])
    elif kind=='全局与区域回调':
        expected = [wire(23 if m['zone']=='A' else 24,10000+100*i) for i,m in enumerate(p['messages'])
                    if m['topic']=='/ui/traffic_state']
        extra.update(planned_global_only=[dict(index=i,code=m['point_x_code']) for i,m in enumerate(p['messages'])
                                          if m['topic']=='/up_control'])
    require(raw==expected,'许可发送内容、顺序或次数错误')
    return dict(frames=i+1,visits=visits,sends=sends,**extra)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '只核验已关闭来源')
    state = closed/'S/runs/tad-sim'
    rows = approved(state)[0]
    sample = next(r for r in rows if r['clause']=='Q23.1' and r['params']['entry']=='1'
                  and r['params']['event']=='入区' and not r['params']['delay_s'])
    base = geometry(SiteMap.load(state,BUNDLE),sample)[0]
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    records = []
    for i,row in enumerate(rows):
        if row['category']!='S05' or disposition(row) in ('单次访问','许可身份能力缺口'):
            continue
        records.append(dict(cid=digest(row),condition=row['id'],positions=[i*3+j for j in (1,2,3)],
                            kind=disposition(row),entry=row['params']['entry'],**exercise(row,base,shape)))
    require(len(records)==38 and Counter(r['entry'] for r in records)=={'1':19,'2':19},'许可补充范围')
    return dict(plan=PLAN,source=closed.name,formal_executed=0,records=records,
                scope='仅对照 S 侧区域访问及许可。人工操作、全局信号、独立停因、P1 回调与导航动作未执行。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),allow_nan=False,ensure_ascii=False,indent=2))
