"""真实停派窗口和采样边界反例。"""
import pytest

from lease_context import HERE,bounds,context,controls,read


def test_separate_summary_from_control_sequence():
    a,b=context(1837),context(4171)
    assert a['pressure']['io_full_us']==[1386793,1495820]
    assert b['pressure']['io_full_us']==[1464469,1526188]
    braking,recover=b['windows']
    assert braking['stale_braking_ms']==list(range(61450,64950,50))
    assert recover['denied_ms']==[65600,65650,65700]
    assert recover['not_observed_in_window']==list(range(1301,1323))
    assert recover['denied_displacement_m']==pytest.approx(.00685264)
    assert [(w['ms'],w['sequence'],w['matched'],w['status_at']) for win in b['windows']
            for w in win['differences']]==[(64900,1287,'stale_trajectory',64900),(65850,1336,'tracking',65900)]


def test_dock_denials_have_different_pressure_and_motion():
    first,second=context(3501),context(3501,1)
    assert [first,second]==read(HERE/'lease-context-3501.json')['cases']
    assert [c['step']['at_ms'] for c in (first,second)]==[81550,86650]
    assert [c['pressure']['io_full_us'] for c in (first,second)]==[[2015673,2126409],[5657821,5768558]]
    moving,parked=first['windows'][0],second['windows'][0]
    assert moving['denied_ms']==[81600,81650,81700] and parked['denied_ms']==[86700,86750,86800]
    assert moving['denied_displacement_m']==pytest.approx(.019888005) and parked['denied_displacement_m']==0
    assert parked['stale_braking_ms']==list(range(86100,86700,50))
    assert [(s['sequence'],s['status_at'],s['matched']) for win in (moving,parked)
            for s in win['differences']]==[(1674,81850,'tracking'),(1851,86900,'no_task_lease')]
    for bad in (-1,2):
        with pytest.raises(ValueError):
            context(3501,bad)


@pytest.mark.parametrize('bad',['time','missing','throttle','brake','receipt','frame'])
def test_invalid_control_context(bad):
    window=read(HERE/'control-4171-65450-66050.json')
    c=window['requests']['1336']
    if bad=='time':c['command']['ns']+=10**9
    if bad=='missing':c['tracker']=None
    if bad=='throttle':c['command']['throttle']=0
    if bad=='brake':window['frames'][3]['control']['brake']=0
    if bad=='receipt':window['frames'][2]['receipt']['ms']-=50
    if bad=='frame':window['frames'].pop(3)
    with pytest.raises(ValueError):
        controls(window)


def test_pressure_observation_bounds():
    sample=dict(columns=['mono_ns','probe_ns','io_full_us','cpu_some_us','mem_some_us'],
                samples=[[t,2,t,2*t,1] for t in range(0,51,10)])
    # 跨起止点的两条采样都不能用于严格的内窗或外窗。
    assert bounds(sample,11,41)['io_full_us']==[10,50]
    with pytest.raises(ValueError):
        bounds(sample,11,31)
    with pytest.raises(ValueError):
        bounds(sample,1,41)
    sample['samples'][3][2]=1
    with pytest.raises(ValueError):
        bounds(sample,11,41)
