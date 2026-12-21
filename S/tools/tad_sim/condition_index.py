"""按阶段三原表生成只读专项条件和计划位置。此处不创建批次、不发车。"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import gzip
import hashlib
from itertools import chain
import json
from pathlib import Path
import re

from campaign_gate import COUNTS
from ego_config import encode, INITIAL
from module_binding import digest


SOURCE = 'openspec/changes/design-p2-planning/review/stage-3/plan.md'
ROOT = Path(__file__).resolve().parents[3]
SHA256 = '41790fd5b4aeb3ffde1b684e5c5b7b91d31398abc74432483b6c2c355c563dd5'
BASIC, EDGE, NEG = '基础功能', '边界条件', '异常与反例'
UNITS = dict(m='米', mm='毫米', s='秒', ms='毫秒', deg='度', mps='米/秒', mps2='米/秒²',
             count='次', m2='平方米', hz='赫兹', frames='帧', steps='仿真步', ratio='比值', code='信号值（无量纲）')


def series(start, end, step):
    a, b, h = (Decimal(str(x)) for x in (start, end, step))
    if not all(v.is_finite() for v in (a,b,h)) or not h or (b-a)/h < 0 or (b-a)%h:
        raise ValueError('步长需覆盖两端且方向一致')
    return [float(a+i*h) for i in range(int((b-a)/h)+1)]


def condition(clause, cases, types, zone, params, trigger, evidence, refs=()):
    cases = [cases] if isinstance(cases, str) else list(cases)
    types = [types] if isinstance(types, str) else list(types)
    match = re.fullmatch(r'Q(19|2[0-7])\.\d+', clause)
    category = f'S{int(match[1])-18:02}' if match else None
    if (not category or not cases or not all(re.fullmatch(category+r'(?:-\d{2})+', c) for c in cases)
            or not types or set(types)-{BASIC, EDGE, NEG} or not all([zone,params,trigger,evidence])):
        raise ValueError(f'专项条件字段不完整或与条款不符 {clause} {cases} {types}')
    return dict(clause=clause, cases=cases, types=types, zone=zone, params=params, trigger=trigger,
                evidence=evidence, refs=list(refs), category=category)


def source_index(source):
    if hashlib.sha256(source).hexdigest() != SHA256:
        raise ValueError('阶段三原文已变化，须逐项对照冻结版')
    lines = {}
    for n, line in enumerate(source.decode().splitlines(), 1):
        match = re.match(r'^(?:\*\*|\| )(Q\d+(?:\.\d+)*) ', line)
        if match:
            lines.setdefault(match[1], n)
    return lines


def check_units(value, key=''):
    if isinstance(value, dict):
        for k,v in value.items():
            check_units(v, k)
    elif isinstance(value, (list,tuple)):
        for v in value:
            check_units(v, key)
    elif type(value) in (int,float) and key.split('_')[-1] not in UNITS:
        raise ValueError('参数缺单位 '+key)


def indexed(rows, lines):
    seen = set()
    for row in rows:
        check_units(row['params'])
        key = digest([row['clause'], row['cases'], row['params']])
        if key in seen:
            raise ValueError(f"重复条件 {row['clause']} {row['cases']}")
        seen.add(key)
        source_lines = {q: lines[q] for q in [row['clause'], *row['refs']]}
        # 沿用首测种子。配对试验改变权限、几何或感知时，随机序列不能随输入摘要改变。
        inputs = digest([row['zone'],row['params']])
        yield dict(row, id=row['category']+'-'+key[:16], name='/'.join(row['cases'])+' '+row['clause'],
                   seed=55, sensor_seed=1, source_lines=source_lines,
                   source_sha256=SHA256, input_digest=inputs)


def all_rows():
    import conditions_static
    import conditions_narrow
    import conditions_dynamic
    import conditions_business
    return chain(conditions_static.rows(), conditions_narrow.rows(), conditions_dynamic.rows(),
                 conditions_business.rows())


def freeze(source):
    rows = list(indexed(all_rows(), source_index(source)))
    counts = Counter(row['category'] for row in rows)
    if counts != COUNTS or len({r['id'] for r in rows}) != len(rows):
        raise ValueError(f'条件数或编号异常 {counts}')
    index = defaultdict(list)
    slots = []
    for row in rows:
        cid = digest(row)
        index[row['category']].append(row['id'])
        for field in ('source_lines','cases','types'):
            for tag in row[field]:
                index[tag].append(row['id'])
        for rep in (1,2,3):
            slots.append(dict(slot=len(slots)+1, id=row['id'], cid=cid, rep=rep, seed=row['seed']))
    return dict(schema=1, source=SOURCE, source_sha256=SHA256, original=source.decode(),
                versions=INITIAL, recording='locked', step_ms=50, units=UNITS,
                defaults=dict(vehicle='T100单牵引车头',parameters='原始配置',perception='理想感知',
                              environment='晴天、白昼、干燥路面',reset_each_repeat=True),
                index=index, conditions=rows, slots=slots)


def summary(plan):
    rows = plan['conditions']
    return dict(source_sha256=plan['source_sha256'], plan_sha256=digest(plan),
                counts=Counter(r['category'] for r in rows), by_clause=Counter(r['clause'] for r in rows),
                conditions=len(rows), slots=len(plan['slots']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--write', action='store_true', help='新建，禁止覆盖')
    parser.add_argument('--lookup', help='按专项、来源条款、用例、类型或条件编号查询')
    args = parser.parse_args()
    plan = freeze((ROOT/SOURCE).read_bytes())
    if args.write:
        with args.archive.open('xb') as f:
            f.write(gzip.compress(encode(plan).encode(), mtime=0))
    archived = json.loads(gzip.decompress(args.archive.read_bytes()))
    if digest(archived) != digest(plan):
        raise ValueError('冻结文件与重新生成的条件不一致')
    if args.lookup:
        ids = set(archived['index'].get(args.lookup, [args.lookup]))
        result = [r for r in archived['conditions'] if r['id'] in ids]
        if not result:
            parser.error('未找到对应条件')
    else:
        result = summary(archived)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
