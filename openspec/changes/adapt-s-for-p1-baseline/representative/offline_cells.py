"""独立对照原始 ROS 消息和逐帧感知转发。仅用于检查读取兼容性，不重判停派结果。"""
from collections import Counter
import json
from pathlib import Path
import time

from formal import approved,digest,require
from formal_archive import Catalog
from probes.first_wire import GRID,LD,OBJECTS,VIS
from probes.pilot_readback import decode as original
from release_store import digest_file
from representative import ROOT,read
from representative_s03_cdr import NAMES,decode
from representative_s03_audit import Audit
from representative_s04_replay import Decisions
from representative_evidence import configuration


def same(a,b,skip):
    require(all(getattr(a,k)==getattr(b,k) for k in a.get_fields_and_field_types() if k!=skip),
            '非栅格字段变化')


def check(topic,rec,msg):
    full=original(rec)
    if topic==LD:
        same(full,msg,'obstacle_map_context')
        full,msg=full.obstacle_map_context,msg.obstacle_map_context
    same(full,msg,'occupied_cells')
    require(len(msg.occupied_cells)==len(full.occupied_cells),'栅格数量')
    if hasattr(msg.occupied_cells,'dtype'):
        cells=msg.occupied_cells
        require(cells.dtype.names==NAMES and cells.tolist()==
                [tuple(getattr(c,k) for k in NAMES) for c in full.occupied_cells],'逐格九字段变化')
    else:
        require(full==msg,'原始解码变化')
    return len(full.occupied_cells)


def compare():
    out=ROOT/'runs/s-q11-yo2qfkhd'
    state=out/'S/runs/tad-sim'
    proof=read(out/'verified/position-973.json')
    require(digest(proof)=='fdd0bd14525ced20d6b2ed928c7edf335ebaeccab03314d53f71a42c33138bf0',
            '原始停派变化')
    token=proof['original']
    cat=Catalog(state,ROOT)
    run=cat.recorded_run(token)
    row,=[r for r in approved(state)[0] if digest(r)==cat.entries[token]['campaign']['cid']]
    setup=configuration(run,row)
    decisions=Decisions(run)
    audit=Audit(row,token,setup['epoch'])
    elapsed=0
    counts={name:Counter() for name in (LD,GRID)}
    sample=[]
    rejected=[]
    channels={'motion','world','observation','navigation','control','decision','weather','native','plan',
              *('wire:'+name for name in (GRID,OBJECTS,VIS,LD))}
    start=time.monotonic()
    for i,frame in enumerate(run.frames(channels)):
        t=frame['sim_ms']
        world=dict(frame['world'])
        world.pop('traffic_received')
        world.pop('traffic_time')
        world.pop('observed_ms')
        if abs(frame['speed'])>.05 and not frame['control']['accepted']:
            rejected.append(t)
        audit.step(dict(frame,world=world))
        shared={}
        decisions.step(frame,audit.receipts.ids,matched=audit.receipts.marker,decoded=shared)
        for topic in (LD,GRID,OBJECTS,VIS):
            for rec in frame.get('wire',{}).get(topic,[]):
                msg=decode(rec) if topic==GRID else shared.pop(id(rec))
                if topic in (GRID,OBJECTS):
                    audit.receipts.bridge(t,rec,msg,grid=topic==GRID)
                if topic not in counts:
                    continue
                stat=counts[topic]
                grid=msg if topic==GRID else msg.obstacle_map_context
                n=len(grid.occupied_cells)
                stat['cells']+=n
                stat['messages']+=1
                if hasattr(grid.occupied_cells,'dtype'):
                    stat['typed']+=1
                elif n>1:
                    stat['full_large']+=1
                if stat['messages']%97==1 or t in (22850,179350,182200):
                    begin=time.monotonic()
                    stat['compared_cells']+=check(topic,rec,msg)
                    stat['compared_messages']+=1
                    sample.append([t,topic,rec['sequence'],n])
                    elapsed+=time.monotonic()-begin
        require(not shared,'存在未复核的共享消息')
        if i%900==0:
            print(i,round(time.monotonic()-start-elapsed,2),flush=True)
    require(i+1==3645 and [r['ms'] for r in proof['control_rejections']]==rejected and
            counts[LD]['messages']==6706 and counts[GRID]['messages']==3630 and
            all(x['compared_cells']>500000 for x in counts.values()),'实际样本或拒控原件不符')
    return dict(source=out.name,slot=973,token=token,frames=i+1,channels=counts,
                reader=digest_file(ROOT/'tools/tad_sim/representative_s03_cdr.py'),
                observation_seconds=time.monotonic()-start-elapsed,comparison_seconds=elapsed,
                rejected_in_motion_ms=rejected,compared=sample)


if __name__=='__main__':
    data=compare()
    print({k:v for k,v in data.items() if k!='compared'})
    with Path(__file__).with_name('offline-cells-973-'+data['reader'][:12]+'.json').open('x') as stream:
        json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)
