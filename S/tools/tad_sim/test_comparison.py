import pytest

from comparison import anchors, options, review, paired, episodes
from history import RunArchive, RecordedRun
from test_analysis import sample


def archive(root, start, crossing, base=None, condition=10, omit=None):
    event={'condition':{'distance':condition}}
    snapshot=dict(bundle_id='test',business=dict(draft=dict(events={'横穿':event})))
    writer=RunArchive(root,dict(step_ms=50,snapshot=snapshot,version={'id':'P1'},baseline_id=base))
    for t in range(crossing-50,crossing+401,50):
        if t==omit:
            continue
        trigger=dict(event='横穿',occurrence=1,trigger_ms=t+250,actions={})
        writer.append(dict(sample(t),task_start_ms=start+250,world=dict(events=[trigger] if t==crossing else [])))
    writer.finish({})
    return RecordedRun(writer.path)


def test_alignment_and_gaps(tmp_path):
    a=archive(tmp_path,0,10000)
    b=archive(tmp_path,100,12000,a.run_id,omit=12200)
    choices=review(a,b,{})['choices']
    assert choices[0]['origins']==[0,100] and choices[1]['origins']==[10000,12000]
    query=dict(anchor=[choices[1]['key']],start=['0'],end=['450'])
    rows=review(a,b,query)['rows']
    assert [s['t'] for s in rows[6]['sides']]==[10300,12300]
    assert rows[4]['sides'][1]['status']=='数据缺失' and 'speed' not in rows[4]['delta']
    assert rows[-1]['sides'][1]['status']=='已结束'
    c=archive(tmp_path,0,12000,a.run_id,condition=20)
    with pytest.raises(ValueError,match='条件'):
        review(a,c,query)
    assert '候选' in options(anchors(a),{})[1]['reason']
    early=archive(tmp_path,0,11000,a.run_id)
    rows=review(a,early,dict(query,anchor=['task'],start=['10000'],end=['11000']))['rows']
    assert [s['status'] for s in rows[-1]['sides']]==['已结束','ok']


def test_delta_and_decision_evidence():
    def rows(switch,values):
        return [dict(t=t,values=values,status='ok',states=[None,'ok',1,'route',1,
                     '绕行' if t>=switch else '跟踪','跟踪']) for t in (0,1500,2400)]
    a=rows(2400,dict(speed=1.68,acceleration=-1.49,jerk=.6,clearance=.85))
    b=rows(1500,dict(speed=1.57,acceleration=-.43,jerk=1.28,clearance=1.12))
    result=paired(a,b,[0,0])[0]
    assert result['delta']==dict(speed=-.11,acceleration=1.06,jerk=.68,clearance=.27)
    assert result['transitions'][0]['delta_ms']==-900
    b=rows(3000,{})
    diff=paired(a,b,[0,0])[0]['transitions'][0]
    assert diff['delta_ms'] is None and '单侧' in diff['reason']
    b[1]['states'][5]=None
    assert paired(a,b,[0,0])[0]['transitions'][0]['reason']=='数据缺失'


def test_independent_and_continuous_segments():
    def build(values):
        for i,d in enumerate(values):
            for j,side in enumerate(['left','right','center']):
                yield dict(sim_ms=i*150+j*50,x=j,y=i,yaw=0,speed=1,yaw_rate=-.5,clearance=d+.1*abs(j-1),
                           avoidance=dict(region=str(i),effective_side=side,completed=j==2,
                                          obligations_met=True,reference_m=1.5))
    for values,at in [([.85,1.2,.9],50),([1.1,.65,1.15],200)]:
        report=episodes(build(values))
        assert report['nearest']['ms']==at and len(report['segments'])==3
        for segment in report['segments']:
            assert len(segment['switches'])==1 and segment['extra_m']==.5
            assert segment['max_lat']['mps2']==.5
