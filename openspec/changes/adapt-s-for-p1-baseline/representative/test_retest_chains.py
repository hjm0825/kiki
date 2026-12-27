"""停派再次停派、普通补测及未获有效结果的追加记录。"""
import pytest

from category_review import retest_chains


def row(n,kind='original',parent=None,status='证据不足',halt=True):
    result=dict(algorithm=status,halt='stop' if halt else None,platform='证据不足' if halt else '通过',
                storage=True,audit='verified',locked=True)
    value=dict(slot=n,kind=kind,cid='condition',batch='batch',side=0,result=result)
    if parent is not None:
        value['retest_of']=parent
    return value


def proof(links=2,pending=None,ordinary=None):
    return dict(links=links,unresolved_stops=pending or [],representative=dict(
        untriggered_rechecks=ordinary or [],insufficient_rechecks=[]))


def chain():
    return [row(1562),row(4156,'retest',1562),row(4157,'retest',4156,'未触发',False)]


def test_recovery_original_verdict_not_replaced():
    path,=retest_chains(chain(),proof())
    assert path==dict(slots=[1562,4156,4157],start='original',resolved=True,result='未触发')
    stopped,=retest_chains(chain()[:-1],proof(1,[4156]))
    assert not stopped['resolved'] and stopped['result']=='证据不足'
    pending=chain()
    pending[-1]['result']=None
    assert retest_chains(pending,proof(2,[4156]))[0]['result']=='待采集'


def test_ordinary_and_independent_diagnostic_follow_up():
    items=[row(256,status='未触发',halt=False),row(4108,'retest',256,'未触发',False),
           row(4054,'diagnostic'),row(4057,'retest',4054,'失败',False)]
    paths=retest_chains(items,proof(1,ordinary=[4108]))
    assert [v['slots'] for v in paths]==[[256,4108],[4054,4057]]
    assert paths[1]['start']=='diagnostic' and all(v['resolved'] for v in paths)


@pytest.mark.parametrize('bad',['branch','cross','identity','order','side','missing','count','unverified','kind','extra'])
def test_broken_link_rejected(bad):
    items=chain()
    receipts=proof()
    if bad=='branch':items[-1]['retest_of']=1562
    if bad=='cross':items[-1]['cid']='other'
    if bad=='identity':items[1]['batch']='other'
    if bad=='order':items[-1]['retest_of']=4157
    if bad=='side':items[-1]['side']=1
    if bad=='missing':items.pop()
    if bad=='count':receipts['links']=3
    if bad=='unverified':items[-1]['result']['audit']='pending'
    if bad=='kind':items[-1]['kind']='diagnostic'
    if bad=='extra':receipts['unresolved_stops']=[1562]
    with pytest.raises(ValueError):
        retest_chains(items,receipts)
