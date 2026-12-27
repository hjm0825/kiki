"""六表交叉检查。三次原始总判定、有效样本单项指标、诊断和补测分列。"""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

from formal import PLAN,BATCH,digest,require
from formal_scene import _source
from probes.formal_delivery import NAMES,verify_groups


def valid(s):
    r = s['result']
    return bool(r and r['executed'] and r['platform']=='通过' and not r.get('drift'))


def summarize(group):
    originals = sorted((s for s in group['slots'] if s['kind']=='original'),key=lambda s:s['rep'])
    require([s['rep'] for s in originals]==[1,2,3],'原始位置')
    values = [s['result'] for s in originals]
    status = [r['algorithm'] if r else None for r in values]
    n = sum(r is not None for r in values)
    inconsistent = len(set(status)-{None})>1
    require(inconsistent==('不一致' in group['tags']),'总判定不一致标记')
    eligible = [s for s in originals if valid(s)]
    if n<3:
        state = '原始未齐'
    elif all(not r['executed'] and r['algorithm']=='不支持' for r in values):
        state = '已核能力缺口'
    elif len(eligible)<3:
        state = '平台有效不足三次'
    elif inconsistent:
        state = '有效总判定不一致'
    else:
        state = '有效总判定相同'
    differences = {}
    ranges = {}
    if len(eligible)>=2:
        verdicts = [s['result']['verdicts'] for s in eligible]
        for k in sorted(set().union(*verdicts)):
            decisions = [v.get(k) for v in verdicts]
            samples = [s['result']['metrics'].get(k,{}).get('value') for s in eligible]
            if all(type(x) in (float,int) for x in samples) and min(samples)<max(samples):
                ranges[k] = dict(minimum=min(samples),maximum=max(samples),
                    min_slot=eligible[samples.index(min(samples))]['slot'],
                    max_slot=eligible[samples.index(max(samples))]['slot'])
            if len(set(decisions))>1:
                differences[k] = [dict(slot=s['slot'],verdict=d,value=s['result']['metrics'].get(k,{}).get('value'),
                    ms=s['result']['metrics'].get(k,{}).get('ms')) for s,d in zip(eligible,decisions)]
    return dict(cid=digest(group['condition']),positions=[s['slot'] for s in originals],
                status=status,state=state,inconsistent=inconsistent,metric_variation=differences,ranges=ranges,
                valid_originals=[s['slot'] for s in eligible],
                diagnostic=[s['slot'] for s in group['slots'] if s['kind']=='diagnostic'],
                retest=[s['slot'] for s in group['slots'] if s['kind']=='retest'])


def chains(slots):
    by_id = {s['slot']:s for s in slots}
    require(len(by_id)==len(slots),'重复位置')
    following = {}
    for s in slots:
        if s['kind']!='retest':
            continue
        parent = s['retest_of']
        prior = by_id[parent]
        require(parent<s['slot'] and prior['result'] and prior['result'].get('halt') and
                prior['cid']==s['cid'] and prior['side']==s['side'] and parent not in following,
                '平台异常与补测位置不对应')
        following[parent] = s['slot']
    paths = []
    for s in slots:
        if s['kind']=='retest' or s['slot'] not in following:
            continue
        path = [s['slot']]
        while path[-1] in following:
            path.append(following[path[-1]])
        paths.append(dict(source=s['kind'],sequence=path,valid_last=valid(by_id[path[-1]])))
    require(sum(len(p['sequence'])-1 for p in paths)==len(following),'补测链断裂')
    return paths


def check(folder):
    tables = {}
    for name in sorted(NAMES):
        obj = json.loads((folder/(name+'.json')).read_bytes())
        require(obj['batch']==BATCH and obj['report']==name,'报告身份')
        tables[name] = obj['data']
    groups = [g for section in tables['九类专项'].values() for g in section['groups']]
    frozen = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    require(len(groups)==len(frozen)==1342 and digest(frozen)==digest(
        [tables['基线版本']['conditions'][digest(row)] for row in frozen]),'冻结条件')
    slots = [dict(s,data=g['condition']) for g in groups for s in g['slots']]
    slots.sort(key=lambda s:s["slot"])
    verify_groups(tables,slots)
    entries = tables['基线版本']['recordings']
    seen = set()
    counts = {}
    for s in slots:
        r = s['result']
        if s['kind']=='original':
            require(1<=s['slot']<=4026 and (s['slot']-1)%3+1==s['rep'] and
                    frozen[(s['slot']-1)//3]==s['data'],'原始位置映射')
        if not r or not r['executed']:
            continue
        token = r['run_id']
        e = entries[token]
        failed = sorted(k for k,v in r['verdicts'].items() if v=='失败')
        require(token not in seen and r['locked'] and e['result_digest']==digest(r) and
                e['slot']==s['slot'] and e['condition']==s['cid'] and e['failed_metrics']==failed and
                e['key_frames']==r.get('review',{}).get('frames',{}),'锁定记录与指标索引不符')
        seen.add(token)
    require(seen==entries.keys(),'记录索引不完整')
    for kind in ('original','diagnostic','retest'):
        batch = [s for s in slots if s['kind']==kind]
        verified = [s['result'] for s in batch if valid(s)]
        counts[kind] = dict(slots=len(batch),unrecorded=sum(s['result'] is None for s in batch),
            valid=len(verified),outcome=Counter(r['outcome']['status'] for r in verified),
            algorithm=Counter(r['algorithm'] for r in verified),
            failed=Counter(k for r in verified for k,v in r['verdicts'].items() if v=='失败'))
    records = [summarize(g) for g in groups]
    return dict(plan=PLAN,source=folder.parent.name,formal_executed=0,reports={k:digest(v) for k,v in tables.items()},
        counts=counts,chains=chains(slots),states=Counter(r['state'] for r in records),records=records,
        scope='关闭快照补充对照，单项波动不触发追加诊断。补测链限本轮平台停派修复。')


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1])),ensure_ascii=False,indent=2,allow_nan=False))
