"""分段复核的反例均只改内存样本。"""
import json

import pytest

import stage_review as review


@pytest.mark.parametrize('fault',['swap','count','omitted','mapped','reason','duplicated'])
def test_disjoint_plan(fault):
    plan=review.read(review.HERE/'selection.json')
    ready=review.read(review.HERE/'integration-ready.json')
    first,second,third=review.partition(plan,ready)
    assert len(first|second|third)==230
    if fault=='swap':
        plan['positions']['延期'][0]=next(iter(first))
    if fault=='count':
        plan['groups'][0]['slots'].pop()
    if fault=='omitted':
        ready['records'].pop()
    if fault=='mapped':
        ready['records'][0]['cid']='other'
    if fault=='reason':
        ready['blocked'][0]['reasons']=[]
    if fault=='duplicated':
        ready['blocked'].append(ready['blocked'][0])
    with pytest.raises(ValueError):
        review.partition(plan,ready)


@pytest.mark.parametrize('fault',['manifest','origin','kind','replacement','token','repeat'])
def test_archived_and_new_record_must_be_distinct(fault):
    v=dict(slot=105,token='first',kind='original',manifest='sealed')
    w=dict(slot=244,token='second',kind='original',source='later')
    old=dict(records=[dict(v)])
    current=dict(source='later',records=[v,w])
    cars=[dict(w)]
    review.keep_records(old,current,cars)
    if fault=='manifest':
        v['manifest']='changed'
    if fault=='origin':
        w['source']='previous'
    if fault=='kind':
        cars[0]['kind']='retest'
    if fault=='replacement':
        current['records'].pop(0)
    if fault=='token':
        w['token']='other'
    if fault=='repeat':
        cars.append(cars[0])
    with pytest.raises(ValueError):
        review.keep_records(old,current,cars)


def sample_budget(count):
    head=review.sha((review.EVIDENCE/'checkpoint-103.json').read_bytes())
    lines=[]
    for point in ['每十次']*count+['收尾']:
        v=dict(point=point,previous=head,slot=19,source='x',used_ns=123,stop=None,completed=10,
               bytes=171,remaining_bytes=200*2**30-171,limit=200*2**30,allocated=dict(original=171))
        head=review.digest(v)
        lines.append(json.dumps(dict(hash=head,data=v)))
    parts=[dict(source='x',used_ns=123,head=head,cars=[dict(slot=n) for n in range(10,20)])]
    return lines,parts,head


@pytest.mark.parametrize('fault',['missing','duplicated','short','head','time','wrong_slot','other_copy'])
def test_forecasts_are_pinned_to_closed_head(fault):
    lines,parts,head=sample_budget(1)
    assert review.budget(lines+['not part of this closure'],parts,head)['forecasts']==1
    if fault=='missing':
        lines,parts,head=sample_budget(0)
    if fault=='duplicated':
        lines,parts,head=sample_budget(2)
    if fault=='short':
        lines.pop()
    if fault=='head':
        head='other'
    if fault=='time':
        parts[0]['used_ns']+=1
    if fault=='wrong_slot':
        parts[0]['cars'][-1]['slot']=20
    if fault=='other_copy':
        parts[0]['source']='different'
    with pytest.raises(ValueError):
        review.budget(lines,parts,head)


def test_dispatched_includes_only_proven_interruptions():
    item=dict(slot=4276,token='prefix',kind='retest')
    stopped=dict(item,source='origin',interruption='proof')
    part=dict(source='origin',stage=0,runs=2,counts=dict(original=1,retest=1),
              interruptions=[dict(item,proof='proof')])
    report=dict(stages=[dict(originals=1)],parts=[part],interruptions=[stopped])
    assert review.observed_counts(report)==[dict(original=1,retest=2)]
    assert part['counts']==dict(original=1,retest=1)
    for wrong in (dict(source='wrong'),dict(token='other'),dict(slot=3945),
                  dict(interruption='changed'),dict(kind='original')):
        with pytest.raises(ValueError):
            review.observed_counts(dict(report,interruptions=[dict(stopped,**wrong)]))
    with pytest.raises(ValueError):
        review.observed_counts(dict(report,stages=[dict(originals=2)]))
    with pytest.raises(ValueError):
        review.observed_counts(dict(report,parts=[dict(part,runs=3)]))
    with pytest.raises(ValueError):
        review.observed_counts(dict(report,parts=[dict(part,interruptions=part['interruptions']*2)],
                                    interruptions=[stopped,stopped]))
