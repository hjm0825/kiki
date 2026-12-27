"""封存证据需要精确覆盖，缺失、跨组借用和重复号错乱均不可接受。"""
from collections import defaultdict
import gzip
import json

import pytest

from formal import digest
from formal_scene import _source
from probes.formal_s04_check import join, source


@pytest.mark.parametrize('bad',[None,'extra','lost','rep','order','result','cid','binding'])
def test_closed_slots(bad):
    rows = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    slots,docs = [],defaultdict(dict)
    for i,r in enumerate(rows):
        if r['category']!='S04':
            continue
        cid = digest(r)
        positions = [i*3+j for j in (1,2,3)]
        docs[source(r)][cid] = dict(positions=positions,condition=r['id'])
        slots.extend((s,cid,j,None,None) for j,s in enumerate(positions,1))
    if not bad:
        counts,result = join(rows,slots,docs)
        assert sum(counts.values())==len(result)==457
        return
    if bad=='lost':
        docs['queue'].popitem()
    elif bad=='extra':
        docs['merge']['unused'] = {}
    elif bad=='order':
        docs['curve-follow'][next(iter(docs['curve-follow']))]['positions'].reverse()
    else:
        item = list(slots[0])
        item[{'rep':2,'result':3,'cid':1,'binding':4}[bad]] = 2
        slots[0] = tuple(item)
    with pytest.raises(ValueError):
        join(rows,slots,docs)
