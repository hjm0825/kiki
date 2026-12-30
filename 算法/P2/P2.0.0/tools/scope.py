"""Read-only source of approved dispositions and the immutable Q28-R1 denominator."""
from argparse import ArgumentParser
from collections import Counter
from csv import writer
from pathlib import Path
from io import StringIO
import os
import gzip
import hashlib
import json
import re

PROJECT = Path(os.environ.get('P2_PROJECT',Path(__file__).resolve().parents[4]))
SPECS = {
    'mission-execution': (16,37,'5503ce1a8f19f72317addc326033d41cf3a15024ddf92ff58aaf55fdab893cc4'),
    'route-planning': (12,31,'ec0528a911177b5cd1fd6d59eb1cacea6fa6242d6af6cb5d36e754d5cb0d9234'),
    'scene-constraints': (14,28,'558778d072503b096d62e2778ade4d61500b5182eb696521a939be246d4858dc'),
    'local-motion': (17,44,'0bfb7c33383e752e3b83bc4fd4a10e4437dde106af802e3b424d810d3f829e61'),
    'trajectory-execution': (9,22,'b6a2a18928100bcf8999b9e2628a6e3ad3707ae3062960674d76bbf7998ab141'),
}
BINS = {'实跑':'核心','首段待准入':'核心','待接入':'核心','延期':'扩展','缺口':'能力缺口'}
PRIORITY = (3703,3704,3705,4280,3715,3716,3717,4281,3823,3824,3825,4282,3850,3851,3852,4283)
NAMES = ('单静态障碍','多静态障碍','窄通道','动态交通','Traffic 区域许可','月台','obs_check','持续阻塞','故障恢复')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    if not isinstance(data, bytes):
        data = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',',':'),
                          allow_nan=False).encode('utf8')
    return hashlib.sha256(data).hexdigest()


def checked(path, expected):
    raw = path.read_bytes()
    require(digest(raw)==expected, f'来源摘要有变动 {path}')
    return raw.decode('utf8')


def ledger(design):
    lines = checked(design/'design.md','d2bfcdcede9eec93c493c135f3a20e0e1fedc2b9467b718c0336834f4b2b9ff6').splitlines()
    table = checked(design/'review/functions.md','802cc38b06ac813e7f00b45481769f91a555d67b6d9117e49b961a60b32e1a10')
    refs = re.findall(r'\[([MBGDLCNX]\d\d(?:\.\d+)?)\]\(\.\./design.md#L(\d+)\)', table)
    ids = [key for key,_ in refs]
    parents = {key for key in ids if '.' not in key}
    require(len(set(ids))==len(ids)==146 and len(parents)==70 and
            len({key.split('.')[0] for key in ids if '.' in key})==42, '父项与细项有误')
    decisions = {}
    for key, idx in refs:
        row = [column.strip() for column in lines[int(idx)-1].strip('|').split('|')]
        require(row[0]==key, f'来源行错位 {key}')
        if '.' in key:
            parent = key.split('.')[0]
            disposition = decisions[parent]
        else:
            decisions[key] = disposition = row[3]
            parent = ''
        if key == 'D02.3':
            disposition = '退役旧检查与豁免，未映射前阻断'
        if key.startswith('G11'):
            disposition += '，排除 D02.3'
        yield (key,parent,disposition,row[1],row[-1],'design.md#L'+idx)


def obligations(design):
    for spec,(reqs,scenarios,sha) in SPECS.items():
        source = 'specs/'+spec+'/spec.md'
        text = checked(design/source,sha)
        a = b = 0
        for i, line in enumerate(text.splitlines(),1):
            if line.startswith('### Requirement: '):
                a += 1
                req = line.split(': ',1)[1]
            if line.startswith('#### Scenario: '):
                b += 1
                yield (spec+f'/{b:02}', req, line.split(': ',1)[1], source+f'#L{i}')
        require((a,b)==(reqs,scenarios), '场景数量有变动 '+spec)


def split(selection):
    positions = selection['positions']
    slots = [(n,BINS[k],k) for k,v in positions.items() for n in v]
    require(sorted(n for n,_,_ in slots)==list(range(1,4027)), '位置重复或缺失')
    require(Counter(group for _,group,_ in slots)=={'核心':411,'能力缺口':252,'扩展':3363},
            '分层分母变动')
    return {n:(group,status) for n,group,status in slots}


def positions(project=PROJECT):
    base = project/'openspec/changes/adapt-s-for-p1-baseline'
    r = base/'representative'
    sel = json.loads(checked(r/'selection.json','3d86b308cdeebe31c345f238554550e222101767cf2b441db92ed238cacc6ce0'))
    layers = split(sel)
    raw = gzip.decompress((base/'evidence/conditions/plan.json.gz').read_bytes())
    require(digest(raw)==sel['plan'], '计划不匹配')
    data = json.loads(raw)
    review = (r/'delivery4283/priorities.md').read_text(encoding='utf8')
    require(tuple(map(int,re.findall(r'\| \[(\d+)\]',review)))==PRIORITY, '安全优先清单变动')
    groups = data['conditions']
    require(len(groups)==1342 and len(data['slots'])==4026 and data['step_ms']==50, '采样计划变动')
    deferred = [json.loads(line) for line in (r/'deferred.jsonl').read_bytes().splitlines()]
    require(digest(deferred)==sel['deferred_digest'], '原延期条件变动')
    by_slot = {v['slot']:v for v in deferred}
    representatives = {i:item for item in sel['groups'] for i in item['slots']}
    require(len(by_slot)==3363 and len(representatives)==311, '选样与延期表有误')
    output = []
    for n,slot in enumerate(data['slots'],1):
        condition = groups[(n-1)//3]
        require((slot['slot'],slot['rep'],slot['id'],slot['cid'],slot['seed']) ==
                (n,1+(n-1)%3,condition['id'],digest(condition),condition['seed']), f'条件或重复错配 {n}')
        layer, phase = layers[n]
        if layer=='扩展':
            prior = by_slot[n]
            require(prior['params']==condition['params'] and prior['cid']==slot['cid'] and
                    prior['rep']==slot['rep'] and prior['trigger']==condition['trigger'], f'延期条件错配 {n}')
        if phase in ('首段待准入','待接入'):
            prior = representatives[n]
            require(prior['condition']==condition and prior['cid']==slot['cid'], f'代表条件错配 {n}')
        output.append(dict(**slot, condition=condition, layer=layer, origin=phase, priority=n in PRIORITY))
    counts = Counter(v['condition']['category'] for v in output)
    require([counts[f'S{i:02}'] for i in range(1,10)]==[270,363,1170,1371,204,141,159,144,204],
            '九类数量变化')
    return output


def render(rows):
    out = StringIO(newline='')
    w = writer(out, lineterminator='\n')
    w.writerows(rows)
    return out.getvalue()


def documents(project):
    design = project/'openspec/changes/design-p2-planning'
    yield 'functions.csv', render([('编号','所属父项','处置','来源行为与触发','核验依据','设计原行'),*ledger(design)])
    yield 'scenarios.csv', render([('场景编号','要求','场景','规格原行'),*obligations(design)])
    rows = positions(project)
    compact = [('原始位置','条件','条款','用例','重复','种子','传感器种子','分层','103处原分区','安全优先','条件SHA256')]
    print('类别 核心 缺口 扩展')
    for index,name in enumerate(NAMES,1):
        cat = f'S{index:02}'
        bins = Counter(v['layer'] for v in rows if v['condition']['category']==cat)
        print(cat,name,bins['核心'],bins['能力缺口'],bins['扩展'])
    for row in rows:
        c = row['condition']
        compact.append((row['slot'],row['id'],c['clause'],'/'.join(c['cases']),row['rep'],row['seed'],
                        c['sensor_seed'],row['layer'],row['origin'],'是' if row['priority'] else '',row['cid']))
    yield 'positions.csv', render(compact)


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--project',type=Path,default=PROJECT)
    parser.add_argument('--create',action='store_true',help='仅首次生成，拒绝覆盖')
    args = parser.parse_args()
    outputs = list(documents(args.project))
    dest = args.project/'openspec/changes/implement-p2-product/evidence'
    if args.create:
        require(all(not (dest/name).exists() for name,_ in outputs), '已有清单，仅可比对')
    for name,body in outputs:
        path = dest/name
        if args.create:
            with path.open('xb') as stream:
                stream.write(body.encode('utf8'))
        require(path.read_bytes()==body.encode('utf8'), '串行对照失败 '+name)
        print(name,digest(path.read_bytes()))
