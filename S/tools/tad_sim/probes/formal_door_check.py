"""旋转门洞的双端布置与可见性检查。没有运行车辆或下发正式位置。"""
import argparse
from collections import Counter
import json
from pathlib import Path

import yaml

from adapter.editable_world import object_id
from adapter.visibility import View
from first_cases import observation
from first_trace import T100
from formal import PLAN,approved,digest,require
from formal_door import inputs,matches,measure
from formal_narrow import ORIGIN,ROAD,survey_barriers
from formal_scene import BUNDLE
from pilot import geometry,positions
from probes.formal_placement import exercise
from release_store import digest_file
from site_map import SiteMap


def check(state):
    rows=approved(state)[0]
    site=SiteMap.load(state,BUNDLE)
    view=View(observation())
    vehicle=yaml.safe_load(T100.read_bytes())
    shape=vehicle['envelope_m']
    records=[]
    for i,row in enumerate(rows):
        if not matches(row):
            continue
        geometry(site,row)
        p=row['params']
        start=positions(row)['start']['pose']
        require(start==[ORIGIN[0]+10,ORIGIN[1],0.] and positions(row)['goal']['pose']==[ORIGIN[0]+90,ORIGIN[1],0.],
                '旋转门洞主车起终点不一致')
        entries=inputs(row)['barriers']
        actual=measure(row,entries,shape)
        initialization=exercise(entries,start,shape)
        seen=[survey_barriers(entries,view,s) for s in (10,25,35,45,50,55,65,90)]
        ids={object_id(e['command']) for e in entries}
        require(all(not v['visible'] and not v['occupied'] and not v['cloud_points']
                    for v in (seen[0],seen[-2],seen[-1])) and
                any({a['id'] for a in v['visible']}==ids and len(v['visible'])==2
                    and v['occupied'] and v['cloud_points'] for v in seen),
                '门洞视域对照缺失')
        records.append(dict(condition=row['id'],clause=row['clause'],cid=digest(row),
                            positions=[i*3+j for j in (1,2,3)],yaw_deg=p['yaw_deg'],offset_m=p['offset_m'],
                            barriers=entries,measured=actual,placement=initialization,visibility=seen))
    counts=Counter(r['clause'] for r in records)
    require(counts=={'Q21.3':18,'Q21.4':36} and len({n for r in records for n in r['positions']})==162
            and len({(r['yaw_deg'],r['offset_m']) for r in records})==54,'旋转门洞计划覆盖')
    return dict(plan=PLAN,bundle=BUNDLE,vehicle=digest_file(T100),road=ROAD,origin=ORIGIN,
                groups=counts,measurements=records,initialized=sum(r['placement']['accepted'] for r in records),
                formal_executed=0)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    out=parser.parse_args().closed.resolve()
    require((out/'before.json').read_bytes()==(out/'after.json').read_bytes(),'仅核对关闭来源')
    print(json.dumps(check(out/'S/runs/tad-sim'),ensure_ascii=False,allow_nan=False))
