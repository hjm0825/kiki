"""第三段可执行与待接入的组首必须逐条核对，不能互相替代。"""
import pytest
import business_records as br
import block_review
import dock_review
import side_review
import recovery_review


@pytest.mark.parametrize('category,firsts,expected',[('S06',dock_review.FIRST,[]),('S07',side_review.FIRST,[]),
    ('S08',block_review.FIRST,[3820,3821,3822]),('S09',recovery_review.FIRST,[3892,3893,3894,3964,3965,3966])])
def test_real_registry_waiting_is_separate(category,firsts,expected):
    groups,waiting=br.category_groups(category,firsts)
    assert waiting==expected
    assert sorted(n for g in groups for n in g['slots'])==sorted([i+j for i in firsts for j in range(3)]+expected)


@pytest.mark.parametrize('wrong',[block_review.FIRST[:-1],block_review.FIRST+(3820,),block_review.FIRST+(3811,)])
def test_missing_or_unapproved_group(wrong):
    with pytest.raises(ValueError):
        br.category_groups('S08',wrong)


def test_waiting_is_not_a_result_or_diagnosis():
    g=dict(slots=[3820,3821,3822])
    rows=[(n,'original',None) for n in g['slots']]
    br.check_blocked(g,rows,{})
    for attempt,records in [(rows,{3821:{}}),(rows+[(4250,'diagnostic',None)],{}),
                            ([(3820,'original','{}')]+rows[1:],{})]:
        with pytest.raises(ValueError):
            br.check_blocked(g,attempt,records)
