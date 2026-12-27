"""按 22 组冻结条件检验月台双侧地图和输入，核对三份关闭试跑的原始浮点报文。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from adapter.adapter_core import Pose2D
from adapter.traffic_map import project
from business_elements import freeze,write
from formal import PLAN,approved,digest,require
from formal_dock import TOPIC
from formal_dock_input import DockInput
from formal_gate import DOCS,PILOT,REVIEWS
from formal_scene import BUNDLE
from history import read_run
from map_store import MapStore
from probes.formal_dock_check import outgoing
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def replay(entry,row,doc,expected,frozen):
    from pilot_readback import decode
    root = ROOT.parent/PILOT/'runs'
    token = entry['token']
    require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'旧试跑未关闭')
    run = read_run(root,token)
    require(run.locked and run.status=='complete' and entry['manifest']==digest_file(run.path/'manifest.json')
            and run.manifest['pilot']['condition_sha256']==digest(row) and
            all(run.manifest['snapshot'][k]==v for k,v in frozen.items()),'旧档身份或月台业务配置')
    graph = json.loads((run.path/'map-readback.json').read_bytes())
    require(not graph['differences'] and graph['bundle_id']==BUNDLE and graph['graph']['traffic']==expected
            and json.loads((run.path/'traffic-map.json').read_bytes())==doc,'原地图或道路标签')
    device = DockInput(row)
    readings = []
    levels = []
    for f in run.frames({'motion','wire:'+TOPIC}):
        ms = f['sim_ms']
        new = device.step(ms,Pose2D(f['x'],f['y'],f['yaw']))
        value,proof = outgoing(f,decode)
        require(new['input_m']==value and all(f['pilot_business'][k]==v for k,v in new.items()
                if k not in ('faces','expected_mps')),'月台测距、发送精度或来源变化')
        readings.append(proof)
        if not levels or levels[-1]['expected_mps']!=new['expected_mps']:
            levels.append(new)
    require(len(readings)==entry['frames'] and digest(readings)==entry['wire_sha256'],'旧报文摘要或总数')
    return dict(slot=entry['slot'],frames=len(readings),token=token,levels=levels,wire=digest(readings))


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    state = closed/'S/runs/tad-sim'
    rows = approved(state)[0]
    site = SiteMap.load(state,BUNDLE)
    old = json.loads(previous.read_bytes())
    require(old['plan']==PLAN and old['bundle']==BUNDLE and old['formal_executed']==0,'旧预检身份')
    by_cid = {x['cid']:x for x in old['conditions']}
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'试跑复核')
    pilots = {x['cid']:x for x in old['pilot']}
    records = []
    with TemporaryDirectory() as root:
        store = MapStore(root)
        for i,row in enumerate(rows):
            if row['clause'] not in ('Q24.2','Q24.3'):
                continue
            cid = digest(row)
            unit = DockInput(row)
            item = by_cid[cid]
            require(item['positions']==[3*i+j for j in (1,2,3)] and item['geometry']==unit.layout,'月台预检变化')
            with store.transaction() as db:
                write(db,i+1,0,BUNDLE,unit.draft())
            frozen = freeze(store,i+1,site,[])
            doc,expected = unit.project(site)
            path,actual = project(site.bundle.effective_path,Path(root),frozen['business']['elements'],pilot=False)
            require(actual is None and path==site.bundle.effective_path,'正式路径已有月台投影，须检查重复')
            if unit.exact:
                pp,obs = project(site.bundle.effective_path,Path(root),frozen['business']['elements'],pilot=True)
                require(obs==expected and json.loads(pp.read_bytes())==doc,'精确模式投影与试跑不同')
            transitions = []
            parallel = []
            for n in range(1601):
                sample = unit.step(n*50,Pose2D(160.+n*.05,370.,0.))
                if sample['parallel']:
                    parallel.append(sample)
                if not transitions or transitions[-1]['expected_mps']!=sample['expected_mps']:
                    transitions.append(sample)
            require(parallel and all(abs(s['measured_m']-unit.nominal)<1e-8 and
                    s['expected_mps']==unit.layout['expected_mps'] and
                    (s['input_m']==unit.nominal if unit.exact else s['input_m']==s['measured_m'])
                    for s in parallel),'平行段输入或档位变化')
            pilot = None
            if cid in pilots:
                entry = pilots.pop(cid)
                require(digest(reviews[entry['token']])==entry['review_digest'],'原复核记录')
                pilot = replay(entry,row,doc,expected,frozen)
            records.append(dict(cid=cid,positions=item['positions'],side=unit.side,exact=unit.exact,frames=n+1,
                                business=frozen['business_sha256'],projection=digest(doc),expected=expected,
                                parallel_frames=len(parallel),transitions=transitions,pilot=pilot))
    require(len(records)==22 and not pilots,'月台范围')
    return dict(plan=PLAN,source=closed.name,previous=digest_file(previous),records=records,formal_executed=0,
                scope='参考姿态序列及三份旧档的候选输入。无实车、无节点，不将预期档位作为 P1 恢复或限速证据。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2))
