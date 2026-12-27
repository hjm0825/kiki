import pytest
from business_elements import InvalidDraft
from probes.formal_follow_candidate_check import boundary


ISSUE = dict(object='event/q22_segment_001',error='关联原生对象 3221225494 缺失')


def rejected():
    raise InvalidDraft(dict(issues=[ISSUE]))


def test_known_issue_only():
    assert boundary(rejected,[ISSUE])=='冻结拒绝'
    assert boundary(lambda:dict(key=1),[],dict(key=1))=='通过'


@pytest.mark.parametrize('issues',[[],[dict(ISSUE,error='其他错误')],[ISSUE,ISSUE]])
def test_other_issue(issues):
    with pytest.raises(ValueError,match='非预期业务拒绝'):
        boundary(rejected,issues)


@pytest.mark.parametrize('actual,issues',[(True,[]),(1,[ISSUE]),(2,[])])
def test_drift(actual,issues):
    with pytest.raises(ValueError):
        boundary(lambda:actual,issues,1)


def test_no_swallow():
    def broken():
        raise ValueError('加载文件变化')
    with pytest.raises(ValueError,match='加载文件变化'):
        boundary(broken,[ISSUE])
