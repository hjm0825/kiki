"""Signed Q28 slot lookup. A planned slot never implies an actual execution."""

from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import re

from .contract import ensure

ROOT = Path(__file__).resolve().parents[4]
PLAN = ROOT/'openspec/changes/adapt-s-for-p1-baseline/evidence/conditions/plan.json.gz'
SHA256 = 'e23d6c2729bae8bfe228de1d393101b091bfa673f31dbfd0e456b3caaefa7a01'


@lru_cache(maxsize=1)
def plan():
    blob = PLAN.read_bytes()
    ensure(hashlib.sha256(blob).hexdigest() == SHA256, 'Q28 冻结计划摘要变化，暂不提供操作')
    source = json.loads(gzip.decompress(blob))
    details = {row['id']:row for row in source['conditions']}
    ensure(len(source['slots']) == 4026 and len(details) == len(source['conditions']) == 1342,
           '原始专项条件数量不符')
    by_id = {}
    for index, slot in enumerate(source['slots'], 1):
        key = slot['id'], slot['rep']
        ensure(slot['slot'] == index and slot['id'] in details and slot['rep'] in (1,2,3)
               and re.fullmatch('[0-9a-f]{64}', slot['cid']) and key not in by_id, '原始位置和条件不符')
        ensure(slot['rep']==1 or slot['cid']==by_id[(slot['id'],1)]['cid'],'重复条件摘要变化')
        by_id[key] = slot
    return source, details, by_id


def resolve(payload):
    source, details, by_id = plan()
    if 'slot' in payload:
        slot = source['slots'][payload['slot']-1]
        ensure(slot['rep'] == payload['rep'], '位置与原始重复号不一致')
    else:
        slot = by_id.get((payload['scene_id'],payload['rep']))
        ensure(slot, '专项编号不在已批准的原始条件中')
    return dict(slot=slot, condition=details[slot['id']])


def index():
    source, details, by_id = plan()
    fields = ('id', 'name', 'category', 'zone', 'types', 'clause', 'trigger')
    return dict(sha256=SHA256, defaults=source['defaults'], original=source['versions'],
                conditions=[dict({k:row.get(k) for k in fields},
                     cid=by_id[(row['id'],1)]['cid'], slots=[by_id[(row['id'],r)]['slot'] for r in (1,2,3)]) for row in details.values()])


def status(meta):
    if not isinstance(meta, dict) or type(meta.get('slot')) is not int or not 1 <= meta['slot'] <= 4026:
        return '原始位置缺失'
    record = plan()[0]['slots'][meta['slot']-1]
    for field, ref in [('case_id','id'), ('repeat','rep'), ('condition_hash','cid')]:
        if type(meta.get(field)) is not type(record[ref]) or meta[field] != record[ref]:
            return '计划与实录字段不一致 · '+field
    return ''
