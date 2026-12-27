"""比对已有前车全步预检，针对原生引用错误逐组回读初始代次。"""
import json
from pathlib import Path
import sys

import yaml

from first_trace import T100
from formal import PLAN, approved, digest, require
from formal_follow_reference import resolve, inputs, matches
from formal_scene import BUNDLE
from pilot import geometry
from probes.isolated import ROOT
from release_store import digest_file
from site_map import SiteMap


def check(closed,previous):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '须为关闭副本')
    state = closed/'S/runs/tad-sim'
    site = SiteMap.load(state,BUNDLE)
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    report = json.loads(previous.read_bytes())
    require((report['plan'],report['bundle'],report['vehicle'],report['formal_executed'])==
            (PLAN,BUNDLE,digest_file(T100),0),'前车来源版本')
    rows = [(i,row) for i,row in enumerate(approved(state)[0]) if matches(row)]
    require(len(rows)==len(report['measurements'])==112,'直道前车范围')
    records = []
    for (i,row),old in zip(rows,report['measurements']):
        geometry(site,row)
        script = inputs(row)
        require(old['condition']==row['id'] and old['cid']==digest(row) and old['script']==digest(script)
                and old['positions']==[i*3+j for j in (1,2,3)],'前车脚本与已核验位置不符')
        info = resolve(row,script,shape,base=site.source.supplement.get('elements',{}),roads=site.source.references)
        require(info['original_issues']==old['business_issues'] and
                bool(info['distance_events'])==bool(old['business_issues'])==(old['trigger_ms'] is not None)
                and (not old['trigger_ms'] or old['trigger_ms']>info['first_motion_ms']),'历史引用或里程触发变化')
        records.append(dict(cid=old['cid'],positions=old['positions'],script=old['script'],
                            trigger_ms=old['trigger_ms'],**info))
    require(sum(bool(r['original_issues']) for r in records)==87,'历史缺失对象数')
    return dict(plan=PLAN,source=closed.name,previous=digest_file(previous),records=records,
                scope='隔离预演，不改变现有业务冻结规则和原生对象',formal_executed=0)


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2))
