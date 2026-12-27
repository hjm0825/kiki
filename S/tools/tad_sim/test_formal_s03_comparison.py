import gzip
import json

import pytest

from formal import digest
from formal_s03_comparison import matrix
from formal_scene import _source


def inputs():
    rows = json.loads(gzip.decompress(_source().read_bytes()))['conditions']
    ledger = [dict(cid=digest(row),positions=[3*i+j for j in (1,2,3)],condition=row['id'])
              for i,row in enumerate(rows) if row['category']=='S03']
    return rows,ledger


def test_cross_references():
    rows,ledger = inputs()
    data = matrix(rows,ledger[::-1])
    by_id = {v['cid']:v for v in data}
    params = {digest(r):r['params'] for r in rows if r['category']=='S03'}
    assert sorted(i for v in data for i in v['positions'])==list(range(634,1804))
    for v in data:
        cid = v['cid']
        p = params[cid]
        refs = v['comparisons']
        for name in ('镜像','同宽长短对照','清障对照','同宽其他速度','反向收放','同偏移反转'):
            for k in refs.get(name,[]):
                assert cid in by_id[k]['comparisons'][name]
        if v['clause']=='Q21.4':
            assert p['offset_m']==params[refs['仅偏移'][0]]['offset_m']
            assert p['yaw_deg']==params[refs['仅旋转'][0]]['yaw_deg']
        if v['clause']=='Q21.7':
            turns = []
            for name in ('首弯单项','次弯单项'):
                z = params[refs[name][0]]
                assert (z['width_m'],z['radius_m'])==(p['width_m'],p['radius_m'])
                turns.extend(z['turns_deg'])
            assert turns==p['turns_deg']
        if v['clause']=='Q21.15':
            other = params[refs['镜像'][0]]
            assert ('drop_s' in p)==('drop_s' in other) and other['side']!=p['side']


@pytest.mark.parametrize('bad',['repeat','missing','position','alias','geometry'])
def test_wrong_source(bad):
    rows,ledger = inputs()
    if bad=='repeat':
        ledger[-1]=ledger[0]
    elif bad=='missing':
        ledger.pop()
    elif bad=='position':
        ledger[1]['positions'][1]+=1
    elif bad=='alias':
        ledger[1]['condition']=ledger[0]['condition']
    else:
        next(r for r in rows if r['clause']=='Q21.4')['params']['offset_m']*=-1
    with pytest.raises(ValueError):
        matrix(rows,ledger)
