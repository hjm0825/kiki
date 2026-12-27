"""Q21.16 双端回读参考事件。校验净距、计时重置、实体代次和清障后的实际观测。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
from types import SimpleNamespace

import yaml

from adapter.editable_world import Owner, Receiver, box, object_id
from adapter.visibility import View
from business_elements import inspect
from first_cases import observation
from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_narrow_block import ORIGIN, CheckClock, matches, projection, reference
from formal_scene import BUNDLE
from pilot import geometry, positions
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def trajectory(yaw, reset):
    """短对照位姿，进入标线后先停车。超限反例覆盖确认前和清障等待内两次重置。"""
    x,y = ORIGIN[0]+49.875,ORIGIN[1]
    previous = 1.
    for t in range(0,10101,50):
        v = 1. if t<250 else 0.
        if reset and t in (700,3900):
            v = .051
        if t:
            x += previous*.05*math.cos(yaw)
            y += previous*.05*math.sin(yaw)
        previous = v
        yield SimpleNamespace(x=x,y=y,yaw=yaw,speed=v)


def verify(row,shape,poses,scene):
    info = inspect({},scene['draft'],actors=set())
    require(not info['issues'],'阻塞事件业务入口')
    program = dict(events=scene['draft']['events'],elements=info['elements'])
    initial = scene['barriers']
    expected = [('scene',e['event'],0,e['command']) for e in initial]
    owner = Owner(row['id'],1,shape,initial,[],program=program)
    sdk = Receiver(row['id'],1,program=program,shape=shape)
    cfg = program['events']['q21_block']['actions']['add']['command']
    key = object_id(cfg)
    walls = {object_id(e['command']):e['command'] for e in initial}
    view = View(observation())
    timer = CheckClock()
    history,marks,actions = [],{},[]
    prior = measured = None
    clear = 'clear' in row['params']
    for i,state in enumerate(poses):
        t = 50*i
        packet = json.loads(json.dumps(owner.step(t,state,[],[]),allow_nan=False))
        actual = sdk.accept(t,packet,[],expected_actions=expected if not t else [],state=state)
        require(not packet['script_contacts'] and not packet['ego_contacts'] and
                all(not a['error'] and a['effective_ms']==a['dispatch_ms']==a['trigger_ms']==t
                    for a in packet['results']), '阻塞对照出现冲突或动作未及时生效')
        events = [a for a in packet['results'] if a['origin']=='event']
        actions.extend(events)
        added = any(a['event']=='q21_block/1/add' for a in events)
        removed = any(a['event']=='q21_clear/1/clear' for a in events)
        due = prior is not None and prior<ORIGIN[0]+50<=state.x and timer.created is None
        require(due==added and len(events)==int(added)+int(removed),'首个后轴过线时刻或未声明事件')
        prior = state.x
        timer.observe(t,state.speed,added,removed,clear)
        present = timer.created is not None and timer.removed is None
        live = {a['id']:a for a in actual}
        require(len(live)==len(actual) and live.keys()==walls.keys()|({key} if present else set()) and
                all(box(live[k])==box(w) and live[k]['created_ms']==0 for k,w in walls.items()),
                '事件干扰墙体或新增对象缺失')
        if present:
            obj = live[key]
            require(obj['created_ms']==timer.created and obj['kind']=='static' and obj['source']=='S'
                    and obj['speed']==0 and box(obj)==box(cfg),'阻塞来源、创建代次或实体变化')
        if added:
            measured = projection(row,shape,state,live[key],initial)
        if events or not t or (timer.removed is not None and t==timer.removed+50):
            observed,_,cloud,grid = view.observe(state,actual)
            seen = [o['id'] for o in observed]
            require((key in seen)==present and cloud and grid.count(100),'动作生效与观测不同步')
            history.append(dict(ms=t,entities=list(live),seen=seen))
        if timer.confirmed==t:
            marks.setdefault('confirmed_ms',[]).append(t)
    return dict(frames=timer.last//50+1,events=actions,marks=marks,placement=measured,
                clock=vars(timer),observations=history)


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '仅核验已关闭的来源')
    state = closed/'S/runs/tad-sim'
    ledger = digest_file(state/'batches.sqlite')
    rows = approved(state)[0]
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    site = SiteMap.load(state,BUNDLE)
    records = []
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        geometry(site,row)
        require(positions(row)['start']['pose']==[ORIGIN[0]+10,ORIGIN[1],0.] and
                positions(row)['goal']['pose']==[ORIGIN[0]+90,ORIGIN[1],0.],'通道实际起终点')
        trials = []
        for yaw,reset in ((0.,False),(.04,True),(-.04,True)):
            poses = list(trajectory(yaw,reset))
            scene = reference(row,shape,poses[3])
            result = verify(row,shape,poses,scene)
            clock = result['clock']
            due = (9950 if reset else 6250) if 'clear' in row['params'] else None
            require(clock['created']==150 and clock['removed']==due and
                    clock['confirmed']==(4950 if reset else 1250) and
                    len(clock['resets'])==(2 if reset else 0),'低速复位或清障边界')
            trials.append(dict(yaw=yaw,reset=reset,scene=digest(scene),**result))
        records.append(dict(cid=digest(row),case=row['cases'][0],condition=row['id'],
                            positions=[3*i+j for j in (1,2,3)],tests=trials))
    counts = Counter(v['case'] for v in records)
    require(counts=={'S03-13':4,'S03-14':4} and len({s for v in records for s in v['positions']})==24
            and ledger==digest_file(state/'batches.sqlite'),'阻塞计划、位置或历史台账')
    return dict(source=closed.name,ledger=ledger,plan=PLAN,bundle=BUNDLE,vehicle=digest_file(T100),
                groups=counts,records=records,formal_executed=0,
                note='按给定参考姿态核验通道内布置和实际条件时钟。正式生效帧须重算位置，未执行 P1 或 C1。')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    print(json.dumps(check(parser.parse_args().closed.resolve(strict=True)),ensure_ascii=False,allow_nan=False))
