"""横穿真实运动和车道占用的独立反例。"""
import pytest

from crossing_review import drive_window,movement,times


def fixture():
    rows=[dict(ms=i*50,speed=1. if i==1 or i>=23 else .05,
               id='pedestrian',occupied=5<=i<=24,front=30-i,rear=i-35) for i in range(40)]
    facts=dict(observed_frames=40,trigger_ms=150,interaction=dict(
        first_conflict=250,first_free=1250,first_ego_cross=1500,first_rear_clear=1800,
        crossing_occupied=None,leader='pedestrian'),
        stops=[dict(low_ms=100,confirmed_ms=1100,resume_ms=1150,clearance_m=4)])
    return rows,facts


def test_moving_before_clear_is_distinct_from_crossing():
    rows,facts=fixture()
    result=times(rows,facts)
    stop,=result['related']
    assert stop['occupied_at_resume'] and stop['resume_minus_clear_ms']==-100 and stop['front_gap_m']==7
    assert result['enter_minus_clear_ms']==250 and result['crossing_occupied'] is None


def test_still_at_end_and_low_speed_shorter_than_one_second():
    rows,_=fixture()
    assert movement(rows[:22])==[]
    assert movement(rows[:23])==[dict(low_ms=100,confirmed_ms=1100)]
    rows[22]['speed']=-.051
    assert movement(rows)==[]


@pytest.mark.parametrize('fault',['identity','skip','order','nan','stop','early','clear','rear','conflict'])
def test_reject_mismatch(fault):
    rows,facts=fixture()
    if fault=='identity':
        rows[1]['id']='other'
    if fault=='skip':
        rows.pop()
    if fault=='order':
        rows[3]['ms']+=50
    if fault=='nan':
        rows[5]['speed']=float('nan')
    if fault=='stop':
        facts['stops'][0]['resume_ms']+=50
    if fault=='early':
        rows[18]['front']=0
    if fault=='clear':
        rows[24]['occupied']=False
    if fault=='rear':
        rows[35]['rear']=.001
    if fault=='conflict':
        rows[31]['occupied']=True
    with pytest.raises(ValueError):
        times(rows,facts)


def control_window():
    controls=dict(accepted=True,sequence=9,source_ms=50,throttle=.1,brake=0.,steer=0.)
    return dict(frames=[
        dict(ms=0,x=1.,y=2.,speed=0.,control=dict(controls,throttle=0.)),
        dict(ms=50,x=1.,y=2.,speed=0.,control=dict(controls,throttle=0.)),
        dict(ms=100,x=1.003,y=2.004,speed=.05,control=controls)],
        requests={'9':dict(command=dict(stamp_ms=50,throttle=.1,brake=0.,steer=0.),
                           tracker=dict(ms=50,reason='tracking',target_speed=.2))})


def test_applied_drive_below_resume_threshold():
    window=control_window()
    facts=drive_window(window,0,100)
    assert facts['displacement_mm']==pytest.approx(5.) and facts['above_ms'] is None
    drive,=facts['drives']
    assert drive['ms']==100 and drive['tracker_ms']==drive['source_ms']==50
    window['frames'][-1]['speed']=.051
    assert drive_window(window,0,100)['above_ms']==100


@pytest.mark.parametrize('fault',['missing','gap','drive','sequence','stamp','tracker','throttle','nan','rejected'])
def test_drive_window_rejects_broken_receipts(fault):
    window=control_window()
    frame=window['frames'][-1]
    pair=window['requests']['9']
    if fault=='missing':pair['command']=None
    if fault=='gap':window['frames'].pop(1)
    if fault=='drive':window['frames'][0]['control']=frame['control']
    if fault=='sequence':frame['control']['sequence']=8
    if fault=='stamp':pair['command']['stamp_ms']=100
    if fault=='tracker':pair['tracker']=None
    if fault=='throttle':pair['command']['throttle']=0.
    if fault=='nan':frame['y']=float('nan')
    if fault=='rejected':frame['control']['accepted']=False
    with pytest.raises(ValueError):
        drive_window(window,0,100)
