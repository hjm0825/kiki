from types import SimpleNamespace

import pytest

from .weather import Weather, EPOCH, factory, weather_message, read_native, validate, native_points
from .observation import Sensor
from .sensor_config import factory as sensor_config


def raw(ms, rain=0., kind=None):
    env = weather_message()(unix_timestamp=EPOCH+ms)
    env.precipitation.type = int(rain>0) if kind is None else kind
    env.precipitation.intensity = rain
    env.fog.visibility = 120.
    env.sun.intensity = 80000.
    return env.SerializeToString()


def observe(ms,rain):
    return read_native(ms,raw(ms-50,rain))


@pytest.mark.parametrize('payload,quality',[
    (b'','missing'), (b'\xff','invalid'), (raw(248),'expired'), (raw(350),'future'),
    (raw(250,2,0),'unsupported'), (raw(250,0,1),'unsupported'), (raw(250,2,2),'unsupported'),
    (raw(250,float('nan')),'invalid')])
def test_unknown_does_not_clear(payload,quality):
    cfg = factory()
    cfg['effects'] = dict.fromkeys(cfg['effects'],True)
    w = Weather(cfg)
    initial = w.step(250,observe(250,30))
    row = w.step(300,read_native(300,payload))
    assert row['native']['quality']==quality
    assert row['current'] is None and row['held']==initial['current']
    assert row['perception']==initial['perception']
    assert row['applied_motion']==row['next_motion']==initial['next_motion']
    msg = row['algorithm']['message']
    assert msg['weather_type']==0 and not msg['environment_valid']
    original = w.step(350,read_native(350,raw(300),None))
    assert original['native']['quality']=='unverified_clock'
    assert original['setting'] is original['current'] is None


@pytest.mark.parametrize('enabled',['visual','algorithm','perception','physics','all','none'])
def test_effects(enabled):
    cfg = factory()
    f = cfg['effects'] = {k:enabled in (k,'all') for k in cfg['effects']}
    cfg['model'].update(noise_m=0.,miss_rate=0.)
    rain = dict(cfg['initial'],rain_mmh=30.)
    cfg['timeline'] = [dict(at_ms=100,duration_ms=10000,values=rain),
                       dict(at_ms=40100,duration_ms=10000,values=cfg['initial'])]
    points = dict(native_points(cfg))
    w = Weather(cfg)
    sensor = Sensor(sensor_config())
    target = dict(id=123,x=18.,y=0.,yaw=0.,length=2.,width=2.,speed=0.,height=1.)
    pose = SimpleNamespace(x=0.,y=0.,yaw=0.)
    for t in range(0,50150,50):
        p = min(1,max(0,(t-100)/10000),max(0,(50100-t)/10000))
        if t in points:
            assert points[t]['rain_mmh']==pytest.approx(30*p)
        row = w.step(t+100,observe(t+100,p*30))
        assert not row['validated']
        assert (row['visual']=='no_render_feedback')==f['visual']
        assert ('message' in row['algorithm'])==f['algorithm']
        if f['algorithm']:
            msg = row['algorithm']['message']
            assert msg['weather_type']==(2 if p else 1)
            assert msg['rain_intensity']==pytest.approx(p)
            assert msg['visibility_distance']==120
            assert row['algorithm']['received_ms'] is None
        assert bool(w.sensor)==f['perception']
        assert bool(w.physics)==f['physics']
        if w.physics:
            assert w.physics['mu']==pytest.approx(1-.75*p)
            if t==10100:
                assert row['applied_motion']['mu']>row['next_motion']['mu']
        if t in (0,10100,40100,50100):
            sensor.weather = w.sensor
            sample,log = sensor.step(t+100,pose,[target])
            assert bool(sample.objects)==(not f['perception'] or p==0)
            assert bool(sample.cloud)==bool(sample.objects)==(100 in sample.grid)
            assert bool(log['capture'].get('weather'))==f['perception']


def weather_action(duration=10000,rain=30.):
    return dict(op='weather',action='set',duration_ms=duration,
                values=dict(rain_mmh=rain,visibility_m=100.,sun_lux=4000.))


@pytest.mark.parametrize('enabled',['visual','algorithm','perception','physics','all','none'])
def test_override_schedule_independent(enabled):
    cfg = factory()
    flags = cfg['effects'] = {k:enabled in (k,'all') for k in cfg['effects']}
    w = Weather(cfg)
    for t in range(50,50200,50):
        native = observe(t,0)
        if t in (100,40100):
            assert not w.apply(t,'area',weather_action(rain=30. if t==100 else 0.),native)
        row = w.step(t,native)
        p = min(1,max(0,(t-100)/10000),max(0,(50100-t)/10000))
        assert row['native']==native and row['setting']['rain_mmh']==0
        assert row['current']['values']['rain_mmh']==pytest.approx(30*p)
        assert (row['current']['source']=='S_simulated')==(t>=100)
        assert (row['visual']=='no_render_feedback')==flags['visual']
        assert bool(row['transition'])==(t in (100,40100))
        assert bool(row['perception'])==flags['perception']
        assert bool(row['next_motion'])==flags['physics']
        assert ('message' in row['algorithm'])==flags['algorithm']
        if flags['algorithm']:
            assert row['algorithm']['message']['rain_intensity']==pytest.approx(p)
            assert row['algorithm']['received_ms'] is None
        if flags['perception']:
            assert row['perception']['range_ratio']==pytest.approx(1-.5*p)
        if flags['physics']:
            assert row['next_motion']['mu']==pytest.approx(1-.75*p)


def test_override_unknown_retarget_and_return():
    from .weather import verify_step
    from .editable_world import validate as check, schedule
    for bad in (weather_action(1), weather_action(-50), weather_action(True),
                weather_action(rain=-1), dict(op='weather',action='native',duration_ms=0)):
        with pytest.raises(ValueError):
            check(bad)
    with pytest.raises(ValueError):
        schedule([dict(event='w',at_ms=0,command=weather_action())])
    cfg = factory()
    cfg['effects']['algorithm'] = True
    w = Weather(cfg)
    stale = read_native(300,raw(100))
    assert w.apply(300,'bad',weather_action(),stale)
    assert not w.step(300,stale)['current']
    assert not w.apply(350,'a',weather_action(100),observe(350,0.))
    w.step(350,observe(350,0.))
    assert not w.apply(400,'b',weather_action(100,0.),read_native(400,b''))
    assert w.step(400,read_native(400,b''))['current']['values']['rain_mmh']==15
    assert w.step(450,observe(450,30))['current']['values']['rain_mmh']==7.5
    assert not w.apply(500,'off',dict(op='weather',action='native'),read_native(500,b''))
    row = w.step(500,read_native(500,b''))
    assert row['current'] is None and row['held']['source']=='S_simulated'
    assert not row['algorithm']['message']['environment_valid']
    assert w.step(550,observe(550,3))['current']['values']['rain_mmh']==3
    with pytest.raises(ValueError,match='天气回读'):
        verify_step(Weather(cfg),550,observe(550,3),[],row)


def test_region_entry_and_exit_with_feedback():
    from .editable_world import Owner, Receiver
    area = [[0,-1],[10,-1],[10,1],[0,1]]
    def event(edge,rain):
        return dict(condition=dict(type='region',edge=edge,points=area),
                    actions=dict(change=dict(command=weather_action(100,rain))))
    program = dict(events=dict(wet=event('enter',30.),dry=event('exit',0.)))
    owner = Owner('run',2,dict(front=2,rear=1,left=1,right=1),[],[],program=program)
    receiver = Receiver('run',2,program)
    w = Weather(factory())
    for i,(x,rain) in enumerate([(-1,0),(1,0),(2,15),(3,30),(11,30),(12,15),(13,0)]):
        ms = i*50
        pose = SimpleNamespace(x=x,y=0.,yaw=0.,speed=1.)
        native = read_native(ms,raw(max(0,ms-50)))
        packet = owner.step(ms,pose,[],[],channels={'weather':lambda *args:w.apply(*args,native)})
        receiver.accept(ms,packet,[],state=pose)
        assert w.step(ms,native)['current']['values']['rain_mmh']==rain
        if i in (1,2,4,5):
            assert packet['events'][0]['actions']['change']['completed_ms'] is None
        if i in (3,6):
            assert packet['events'][0]['actions']['change']['completed_ms']==ms
    assert owner.runner.done==receiver.runner.done=={'wet':150,'dry':300}


def test_weather_replaced_does_not_complete_dependency():
    from .editable_world import Owner
    event = dict(condition=dict(type='time',ms=50),actions=dict(
        ramp=dict(command=weather_action(500)),
        after=dict(command=dict(op='weather',action='native'),wait=['ramp'])))
    owner = Owner('run',2,dict(front=2,rear=1,left=1,right=1),[],[],program=dict(events=dict(e=event)))
    w = Weather(factory())
    for t in range(0,201,50):
        manual = [dict(event='override',at_ms=100,scene_epoch=2,command=weather_action(0,5))] if t==100 else []
        packet = owner.step(t,SimpleNamespace(x=0.,y=0.,yaw=0.,speed=0.),[],manual,
                            channels={'weather':lambda *args:w.apply(*args,observe(t,0))})
        if t==150:
            actions = packet['events'][0]['actions']
            assert actions['ramp']['status']=='failed' and actions['ramp']['completed_ms'] is None
            assert actions['after']['status']=='blocked'
    assert not owner.runner.done


def test_invalid_settings():
    for patch in [dict(model={}),dict(effects={'visual':1}),dict(timeline=[{'at_ms':10,'values':{}}]),
                  dict(initial=dict(factory()['initial'],rain_mmh=float('inf')))]:
        with pytest.raises(ValueError):
            validate(dict(factory(),**patch))
