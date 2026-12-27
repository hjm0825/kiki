"""Q23 双入口许可离线预检。只模拟 S 的里程、访问和发送，不产生算法回执或正式位置。"""
from collections import Counter
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace

from adapter.editable_world import Owner,Receiver
from adapter.traffic_map import project
from adapter.traffic_permits import wire
from business_elements import inspect
from formal import digest,require,PLAN
from formal_scene import _source,BUNDLE
from pilot_events import _permit

ZONE=23
Y={'1':420.,'2':430.}
ENTER=10000
STOP=20000


@lru_cache(maxsize=1)
def frozen(path,stamp):
    raw=gzip.decompress(path.read_bytes())
    require(hashlib.sha256(raw).hexdigest()==PLAN,'许可条件源文件变化')
    rows=[r for r in json.loads(raw)['conditions'] if r['category']=='S05']
    require(len(rows)==68,'Traffic 条件数')
    return frozenset(digest(r) for r in rows)


def disposition(row):
    path=_source()
    stat=path.stat()
    require(digest(row) in frozen(path,(stat.st_dev,stat.st_ino,stat.st_size,stat.st_ctime_ns)),
            '非冻结 Traffic 条件')
    p=row['params']
    if row['clause']=='Q23.1':
        return '人工放行' if p['event']=='人工放行' else '单次访问'
    if row['clause']=='Q23.2':
        return '单次访问'
    if row['clause']=='Q23.3':
        return '周期停止条件' if p['mode']=='periodic' else '单次访问'
    return {'Q23.4':'非标准停车点','Q23.5':'错区或连续访问','Q23.6':'独立停因',
            'Q23.7':'许可身份能力缺口','Q23.8':'全局与区域回调'}[row['clause']]


def geometry(site,entry_row):
    require(site.bundle.identity==BUNDLE and disposition(entry_row)=='单次访问'
            and entry_row['params'].get('entry')=='1' and entry_row['params'].get('event')=='入区'
            and entry_row['params']['delay_s']==0,'区域布置来源')
    for name,y in zip(('pilot_traffic','pilot_traffic2'),Y.values()):
        ref=site.source.references[name]
        require(name not in site.audit['issues'] and ref['direction']==108 and ref['maxspeed']==1.5
                and ref['width']['stations']==[[0.,1.5,1.5],[1.,1.5,1.5]]
                and all(b==y for a,b,z in ref['points']) and ref['points'][0][0]==150.
                and ref['points'][-1][0]==250.,'双入口实际道路')
    elements=_permit(entry_row,150.,420.)['draft']['added']
    area=elements['A']
    require(area['zone']==ZONE and area['points']==[[180.,418.5],[210.,418.5],[210.,431.5],[180.,431.5]]
            and area['entries']==dict(entry1='A1',entry2='A2'),'A 区域、长度和入口绑定')
    for ident,y in Y.items():
        require(elements['entry'+ident]['points']==[[180.,y-1.5],[180.,y+1.5]]
                and elements['A'+ident]['points']==[[190.,y]],'入口与停车点偏移')
    with tempfile.TemporaryDirectory() as tmp:
        path,expected=project(site.bundle.effective_path,Path(tmp),elements)
        require([v['id'] for v in expected]==['S_stop_A1','S_stop_A2','s_23'],'许可投影有其他区域或停车点')
        return elements,expected,digest(json.loads(path.read_bytes()))


def prepare(row,elements):
    require(disposition(row)=='单次访问','仅复核标准入口、单次访问的已明确触发')
    p=row['params']
    entry=p['entry']
    mode=p['mode']
    command=dict(op='permit',target='A',mode=mode,metadata=dict(
        request=row['id'],vehicle='Ego_001',visit=1))
    condition=dict(type='region',target='A',edge='enter')
    delay=0
    if row['clause']=='Q23.1':
        delay=(p['delay_s'] or 0)*1000
        if p['event']=='确认停稳':
            condition=dict(type='all',items=[dict(type='region',target='A',edge='inside'),
                                             dict(type='state',value=.05)],hold_ms=1000)
    if row['clause']=='Q23.2':
        if 'before_entry_m' in p:
            x=180.-p['before_entry_m']
            y=Y[entry]
            condition=dict(type='line',points=[[x,y-1.5],[x,y+1.5]])
        else:
            delay=p['after_entry_ms']
    if row['clause']=='Q23.3':
        command.update(interval_ms=p['interval_ms'])
        if mode=='count':
            command.update(count=p['send_count'])
    event=dict(condition=condition,delay_ms=delay,actions=dict(send=dict(command=command)))
    draft=dict(added=elements,events=dict(q23_entry=event))
    proof=inspect({},draft,actors=set())
    require(not proof['issues'] and proof['elements']==elements,'业务入口及事件关联')
    return dict(elements=elements,events=draft['events'])


def reference(row):
    """复算每个离线样本预期时刻。固定 1 m/s，入口后十米停住。"""
    p=row['params']
    if p['mode']=='none':
        return []
    if p['mode']=='count':
        return [ENTER,ENTER+100,ENTER+200]
    if p['mode']=='reply':
        return [ENTER,ENTER+100]
    if 'before_entry_m' in p:
        return [ENTER-round(1000*p['before_entry_m'])]
    if 'after_entry_ms' in p:
        return [ENTER+p['after_entry_ms']]
    if p['event']=='确认停稳':
        return [STOP+1000+5000]
    return [ENTER+p['delay_s']*1000]


def exercise(row,program,shape):
    """把同一帧经过发布端和接收端，两次回显仅为测试输入。"""
    p=row['params']
    entry=p['entry']
    owner=Owner('traffic_precheck',1,shape,[],[],program=program)
    receiver=Receiver('traffic_precheck',1,program=program,shape=shape)
    sent=[]
    records=[]
    replies=[]
    triggers=set()
    latest=None
    for ms in range(0,STOP+6250,50):
        x=170.+min(ms,STOP)/1000
        state=SimpleNamespace(x=x,y=Y[entry],yaw=0.,speed=1. if ms<STOP else 0.)
        echoes=[]
        if p['mode']=='reply' and ms in (ENTER+50,ENTER+200):
            at=ENTER+50 if ms==ENTER+50 else ENTER+100
            echoes=[dict(raw=wire(ZONE,at),observed_ms=ms,monotonic_ns=ms*1000000)]
        packet=owner.step(ms,state,[],[],echoes,sent.append)
        copy=json.loads(json.dumps(packet,allow_nan=False))
        receiver.accept(ms,copy,[],[],state)
        permit=copy['permits']
        visit=permit['visits']['A']
        require(visit['inside']==(ms>=ENTER) and visit['visit']==int(ms>=ENTER),'离线入区位置')
        if ms>=ENTER:
            require(visit['entered_ms']==ENTER and visit['entry']=='entry'+entry
                    and visit['entry_candidates']==['entry'+entry] and visit['stop']=='A'+entry
                    and visit['zone']==ZONE,'离线入口及唯一停车点')
        for rec in permit['sends']:
            require(rec['sent_ms']==ms and rec['ordinal']==rec['seq']==len(records)+1
                    and rec['visit']==visit and rec['target']=='A' and rec['metadata']==dict(
                        request=row['id'],vehicle='Ego_001',visit=1),'发送顺序或访问附注')
            records.append(dict(rec,rear_axle=[x,state.y]))
        replies.extend(permit['replies'])
        for e in copy['events']:
            require(e['event']=='q23_entry' and e['occurrence']==1,'许可重复触发')
            triggers.add(e['trigger_ms'])
            latest=e['actions']['send']
    times=reference(row)
    trigger=(STOP+1000 if p.get('event')=='确认停稳' else times[0] if 'before_entry_m' in p else ENTER)
    require(triggers=={trigger} and latest and latest['status']=='done' and latest['effective_ms'] is None
            and latest['observed_ms'] is None,'事件触发、发送结束或伪造算法效果')
    require(sent==[wire(ZONE,t) for t in times]==[r['raw'] for r in records] and
            [r['sent_ms'] for r in records]==times,'发送时刻或许可报文')
    require([v['seq'] for v in replies]==([None,2] if p['mode']=='reply' else []),'不匹配回显不应停止发送')
    return dict(steps=ms//50+1,entry=entry,visit=visit,trigger_ms=trigger,sends=records,
                synthetic_replies=replies,completed_ms=latest['completed_ms'],algorithm_ack=None)


def preflight(site,rows,shape):
    sample=next(r for r in rows if r['clause']=='Q23.1' and r['params']['entry']=='1'
                and r['params']['event']=='入区' and not r['params']['delay_s'])
    elements,projected,sha=geometry(site,sample)
    records=[]
    for i,row in enumerate(rows):
        if row['category']!='S05':
            continue
        kind=disposition(row)
        item=dict(condition=row['id'],clause=row['clause'],cid=digest(row),entry=row['params']['entry'],
                  positions=[3*i+k for k in (1,2,3)],scope=kind)
        if kind=='单次访问':
            program=prepare(row,elements)
            item.update(offline=exercise(row,program,shape),program_sha256=digest(program))
        records.append(item)
    counts=Counter(r['scope'] for r in records)
    require(len(records)==68 and len({r['cid'] for r in records})==68 and
            {n for r in records for n in r['positions']}==set(range(3175,3379))
            and counts['单次访问']==20 and counts['许可身份能力缺口']==10,'许可预检分母')
    return dict(bundle=BUNDLE,plan=PLAN,layout=elements,projected=projected,projection_sha256=sha,
                cases=records,counts=counts,formal_executed=0)
