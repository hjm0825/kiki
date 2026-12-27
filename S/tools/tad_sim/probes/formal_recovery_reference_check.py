"""试跑运动真值与模拟定位方向核对。控制器门限只作并列复算。"""
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_gate import PILOT
from formal_perception_gap import selected
from formal_recovery_reference import contract,freshness,lease_reference,stops,switch
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def pilot(item):
    root = ROOT.parent/PILOT/'runs'
    token = item['token']
    require(not any((root/token/f'history.db{s}').exists() for s in ('-wal','-journal')),'未关闭试跑')
    run = read_run(root,token)
    require(run.locked and run.status=='complete' and digest_file(run.path/'manifest.json')==item['manifest']
            and run.manifest['campaign']['slot']==item['slot'],'试跑来源')
    changes = []
    def frames():
        for f in run.frames({'motion'}):
            raw = f['location_input']
            ref = switch(f['x'])
            require(367<=f['y']<=373 and raw['inside']==ref['inside'] and
                    raw['code']==(2 if ref['inside'] else 0) and raw['simulated']!=ref['desired'],
                    'GPS 试跑输入与正式目标不再相反')
            if not changes or changes[-1]['code']!=raw['code']:
                changes.append(dict(ms=f['sim_ms'],code=raw['code'],s=f['x']-150.))
            yield f
    summary = stops(frames())
    require(summary['frames']==item['frames'] and changes==item['location'],'试跑帧数或定位切换变化')
    return dict(slot=item['slot'],token=token,audit=item['audit'],changes=changes,**summary)


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    old = json.loads(previous.read_bytes())
    require(old['plan']==PLAN and [x['slot'] for x in old['pilot']]==[25,26,27,29],'感知试跑')
    base = ROOT/'runs/tad-sim/modules/C1_Control'
    source = base/'source/src/c1_control/c1_control/tracker_core.py'
    installed = base/'install/local/lib/python3.10/dist-packages/c1_control/tracker_core.py'
    adapter = ROOT/'adapter/tracker_core.py'
    require(source.read_bytes()==installed.read_bytes() and contract(source)==contract(adapter),'执行门控定义不同')
    node = source.with_name('tracker_node.py')
    require(all(x in node.read_text() for x in ('abs(state.speed) <= 0.005 and latest_stationary',
            'sim-self.stopped_since >= 1.0',"reason = 'stale_trajectory'")),'C1 停稳或时效检查变化')
    rows = approved(closed/'S/runs/tad-sim')[0]
    gaps = json.loads((previous.parent/'confirmed-gaps.json').read_bytes())
    omitted = {x['cid'] for x in gaps['groups'] if x['category']=='S09'}
    require(len(omitted)==3 and gaps['plan']==PLAN,'已核缺口范围')
    records = []
    for i,row in enumerate(rows):
        if row['category']!='S09' or digest(row) in omitted or selected(row):
            continue
        p = row['params']
        ref = None
        if row['clause']=='Q27.1':
            points = {'入区':[179.95,180.,180.05],'离区':[209.95,210.,210.05],'区内起步':[195.]}[p['edge']]
            path = [switch(x) for x in points]
            require(path[-1]['desired']==p['target_source'],'正式定位目标')
            ref = dict(path=path,mode=p.get('mode'),initial_correct=p.get('correct_initial_mode'),
                       request=None,ack=None,quality=None)
        elif p.get('invalid') in ('旧执行权限','任务已变化'):
            ref = dict(component='lease')
        elif p.get('invalid')=='旧轨迹':
            ref = dict(component='freshness')
        elif p.get('invalid')=='未停稳':
            ref = dict(component='pilot_speed_only')
        records.append(dict(condition=row['id'],cid=digest(row),positions=[i*3+j for j in (1,2,3)],
                            clause=row['clause'],reference=ref,injected=False))
    require(len(records)==59 and sum(r['reference'] is not None for r in records)==10,'恢复补充范围')
    return dict(plan=PLAN,source=closed.name,previous=digest_file(previous),formal_executed=0,
                code={str(p.relative_to(ROOT)):digest_file(p) for p in (source,installed,node,adapter)},
                lease=lease_reference(),freshness=freshness(),pilot_speed_only=[pilot(x) for x in old['pilot']],
                records=records,scope='速度连续性并列复算，不代表 C1 终态。未触发实际故障或恢复。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2,allow_nan=False))
