from copy import deepcopy
import pytest
from probes.formal_repeat_check import summarize,chains


def sample():
    return dict(condition={},tags=[],slots=[dict(kind='original',rep=i,slot=i,cid='a',side=0,
        result=dict(platform='通过',algorithm='失败',executed=True,verdicts={'jerk':'失败'},
                    metrics={'jerk':dict(value=10+i,ms=i*50)})) for i in (1,2,3)])


def test_metric_variation():
    g = sample()
    assert not summarize(g)['metric_variation']
    g['slots'][0]['result']['verdicts']['jerk']='通过'
    g['slots'][0]['result']['metrics']['jerk']['value']=5
    r = summarize(g)
    assert not r['inconsistent'] and len(r['metric_variation']['jerk'])==3
    assert r['ranges']['jerk']['min_slot']==1
    g['slots'][2]['result']=None
    r = summarize(g)
    assert r['state']=='原始未齐' and len(r['metric_variation']['jerk'])==2


def test_incomplete_platform():
    g = sample()
    g['slots'][0]['result'].update(platform='证据不足',algorithm='证据不足',halt='stop')
    with pytest.raises(ValueError):
        summarize(g)
    g['tags']=['不一致']
    g['slots'].append(dict(g['slots'][2],kind='retest',slot=4027,retest_of=1))
    r = summarize(g)
    assert r['state']=='平台有效不足三次' and r['valid_originals']==[2,3]
    assert chains(g['slots'])==[dict(source='original',sequence=[1,4027],valid_last=True)]


@pytest.mark.parametrize('bad',['wrong','duplicate','source','cycle'])
def test_retest(bad):
    rows = sample()['slots']
    rows[0]['result']['halt']='stop'
    rows.append(dict(rows[1],kind='retest',slot=4027,retest_of=1))
    if bad=='wrong':
        rows[-1]['cid']='b'
    elif bad=='duplicate':
        rows.append(dict(rows[-1],slot=4028))
    elif bad=='source':
        rows[-1]['retest_of']=2
    else:
        rows[-1]['retest_of']=4027
    with pytest.raises(ValueError):
        chains(rows)
