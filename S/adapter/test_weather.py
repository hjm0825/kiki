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


def test_invalid_settings():
    for patch in [dict(model={}),dict(effects={'visual':1}),dict(timeline=[{'at_ms':10,'values':{}}]),
                  dict(initial=dict(factory()['initial'],rain_mmh=float('inf')))]:
        with pytest.raises(ValueError):
            validate(dict(factory(),**patch))
