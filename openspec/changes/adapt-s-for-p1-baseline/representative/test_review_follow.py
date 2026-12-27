"""跟车时序反例。无 ROS、无仿真、无台账写入。"""
import pytest

from follow_review import quantify,responses,windows


def series():
    return [dict(ms=i*50,gap=4-i*.01,lead=v,speed=1.,closing=1.-v,accel=a)
            for i,(v,a) in enumerate([(1.,0.),(1.,-.1),(.9,-.1),(.8,0.),(.7,-.3),(.7,-.3),(.8,-.1)])]


def decision(t,target='v'):
    return dict(ms=t,observed=t,valid=True,action=3,target=target)


def test_ongoing_deceleration_is_not_a_new_response():
    rows=series()
    early,late=responses(rows,[dict(at=100,sign=-1,first_same_direction_ms=100),
                               dict(at=300,sign=1,first_same_direction_ms=None)])
    assert early['already'] and early['simultaneous'] and early['offset_ms']==100
    assert early['first_new_ms']==200 and early['measured']['frames']==4
    assert not late['already'] and late['offset_ms'] is None
    with pytest.raises(ValueError):
        responses(rows,[dict(at=100,sign=1,first_same_direction_ms=None)])
    with pytest.raises(ValueError):
        responses(rows,[dict(at=100,sign=-1,first_same_direction_ms=200)])


def test_sequence_gap_and_same_frame_are_explicit():
    msg={1:decision(0),2:decision(50),3:decision(50),5:decision(150),
         6:decision(200,'another'),7:decision(250),8:decision(250,'')}
    result=windows(series(),50,msg,3,'v')
    assert result['samples']==4 and not result['ends_follow'] and result['last_age_ms']==50
    assert [s['first_seq'] for s in result['spans']]==[2,5,7]
    assert all(s['motion']['frames']==1 for s in result['spans'])
    assert windows(series(),50,{},3,'v')['last_age_ms'] is None
    with pytest.raises(ValueError):
        windows(series(),50,{2:dict(decision(50),observed=100)},3,'v')


def test_summary_requires_all_steps():
    rows=series()
    assert quantify(rows)['gap']['min_ms']==300
    with pytest.raises(ValueError):
        quantify(rows[:2]+rows[3:])
    rows[3]['gap']=float('nan')
    with pytest.raises(ValueError):
        quantify(rows)
