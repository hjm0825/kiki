import pytest
from probes.formal_lp_hold_check import audit

INVALID = 'ERRORCODE034 [障碍检测路径无效] resolution=0.05, effective_size=1601, near_idx=1600'
HOLD = '[规划保持] reason=3'
ZERO = '[onDeciderOutput] computeVelocityCommands失败, 已发布零速轨迹: error_code=100'
RESULT = '[publishControlResult] 发布CONTROL_STAGE: success=0, error_code=100, sequence=1'
VALID = [INVALID,HOLD,ZERO,RESULT]
PLANNING = '[onPlanningInput] 发布PlanningResult: goal_reached=0, error=100, plan_status=1'


def publish(lines):
    for line in lines:
        yield line
        if line==INVALID:
            yield PLANNING


def test_separate_block():
    seq,rows,tail = audit(list(publish(VALID))+[ZERO.replace('100','4'),RESULT.replace('100','4').replace('sequence=1','sequence=2')])
    assert seq==[(False,100,100),(False,4,4)] and rows==[(1,(1601,100))] and not tail


@pytest.mark.parametrize('lines',[
    VALID[1:],VALID[:-1],VALID+[INVALID,HOLD],VALID[:1]+VALID,VALID[:2]+VALID[3:],
    [INVALID.replace('1600','1599')]+VALID[1:],
    [INVALID,HOLD.replace('3','30'),ZERO,RESULT],
    [INVALID,HOLD,ZERO,RESULT.replace('100','4')],
    [INVALID,HOLD,ZERO,RESULT.replace('sequence=1','sequence=2')],
    [INVALID,HOLD,ZERO,RESULT.replace('success=0','success=1')],
])
def test_incomplete(lines):
    with pytest.raises(ValueError):
        audit(publish(lines))


def test_planning_only():
    seq,rows,tail = audit(publish(VALID+[INVALID,INVALID]))
    assert len(seq)==len(rows)==1 and tail==[(1601,100)]*2
    with pytest.raises(ValueError):
        audit(list(publish(VALID))+[INVALID])
