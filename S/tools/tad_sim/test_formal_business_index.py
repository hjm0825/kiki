import json

import pytest

from formal import digest
from probes.formal_business_index_check import verify,verify_slots


def test_source_positions():
    row = dict(id='case',clause='Q27.2')
    source = dict(cid=digest(row),id='case',slots=[1,2,3])
    verify(source,row,[1,2,3])
    for change in (dict(slots=[3,2,1]),dict(cid='other'),dict(id='other'),dict(clause='Q27.1')):
        with pytest.raises(ValueError):
            verify(dict(source,**change),row,[1,2,3])


@pytest.mark.parametrize('bad',[(1,'c',2,None,None,None),(1,'c',1,None,'sealed',None),
                                (1,'c',1,None,None,'ran'),(1,'c',1,'null',None,None)])
def test_untouched_slots(bad):
    rows = [(i,'c',i,None,None,None) for i in (1,2,3)]
    verify_slots(rows,[1,2,3],'c',{})
    with pytest.raises(ValueError):
        verify_slots([bad,*rows[1:]],[1,2,3],'c',{})


def test_claimed_gap_requires_matching_proof():
    gaps = {i:dict(executed=False,proof='proof') for i in (1,2,3)}
    rows = [(i,'c',i,json.dumps(gaps[i]),None,None) for i in gaps]
    verify_slots(rows,[1,2,3],'c',gaps)
    gaps[3]['proof'] = 'changed'
    with pytest.raises(ValueError):
        verify_slots(rows,[1,2,3],'c',gaps)


@pytest.mark.parametrize('cat,item',[('S05',dict(frames=1,visits=[])),('S06',{}),
                                    ('S07',dict(reference=None,pending_injection=False)),
                                    ('S08',dict(reference=dict(pending_fault='错',injected=False))),
                                    ('S09',dict(reference=None,injected=True))])
def test_missing_or_relabelled_evidence(cat,item):
    from probes.formal_business_index_check import supplement_kind
    with pytest.raises(ValueError):
        supplement_kind(dict(category=cat,clause='Q26.9',params=dict(fault='原')),item)
