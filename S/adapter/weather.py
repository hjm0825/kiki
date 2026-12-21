"""Weather values in SDK milliseconds. Native observations never come from the schedule."""
from copy import deepcopy
from datetime import datetime, timedelta
from functools import lru_cache
import math
from xml.etree import ElementTree as ET


EPOCH = 1679322600000  # generated 2023-03-20 14:30:00 UTC, v1.0.0 envpb
FIELDS = {'rain_mmh': (0, 500), 'visibility_m': (.01, 100000), 'sun_lux': (0, 200000)}
MODELS = {'full_rain_mmh': (.01,500), 'range_ratio': (.01,1), 'noise_m': (0,100),
          'miss_rate': (0,1), 'dry_mu': (.01,2), 'wet_mu': (.01,2)}
SWITCHES = ('visual', 'perception', 'physics', 'algorithm')
UNITS = dict(rain_mmh='mm/h', visibility_m='m', sun_lux='lx', noise_m='m',
             mu='1', rain_intensity='1', time='ms')


def factory():
    return dict(initial=dict(rain_mmh=0., visibility_m=30000., sun_lux=80000.),
                timeline=[], override_file=False, effects=dict.fromkeys(SWITCHES, False),
                model=dict(full_rain_mmh=30., range_ratio=.5, noise_m=.05,
                           miss_rate=.1, dry_mu=1., wet_mu=.25))


def check_fields(values, limits):
    if not isinstance(values,dict) or values.keys()!=limits.keys():
        raise ValueError('天气参数不完整或多余')
    for key,(low,high) in limits.items():
        v = values[key]
        if type(v) not in (int,float) or not low <= v <= high:
            raise ValueError(f'天气参数 {key} 应在 {low} 至 {high} 之间')


def validate_action(cmd):
    if cmd == {'op':'weather', 'action':'native'}:
        return cmd
    if set(cmd) != {'op','action','values','duration_ms'} or cmd['action']!='set' or cmd['op']!='weather':
        raise ValueError('天气操作须指定模拟目标或恢复原生读回')
    duration = cmd['duration_ms']
    if type(duration) is not int or not 0 <= duration <= 86400000 or duration % 50:
        raise ValueError('天气渐变须为 0 至一天内的 50 ms 整数倍')
    check_fields(cmd['values'], FIELDS)
    return cmd


def validate(cfg):
    if not isinstance(cfg,dict) or cfg.keys()!=factory().keys():
        raise ValueError('天气配置字段不符')
    check_fields(cfg['initial'], FIELDS)
    check_fields(cfg['model'], MODELS)
    if type(cfg['override_file']) is not bool:
        raise ValueError('天气文件覆盖开关无效')
    flags = cfg['effects']
    if (not isinstance(flags,dict) or set(flags)!=set(SWITCHES) or
            any(type(v) is not bool for v in flags.values())):
        raise ValueError('天气四项影响须分别指定开关')
    if not isinstance(cfg['timeline'],list):
        raise ValueError('天气时间表格式错误')
    previous = 0
    for point in cfg['timeline']:
        if not isinstance(point,dict) or set(point)-{'duration_ms'}!={'at_ms','values'}:
            raise ValueError('天气节点字段不符')
        t = point['at_ms']
        if type(t) is not int or t<=previous or t%50 or t>86400000:
            raise ValueError('原生天气节点须在一天内按 50 ms 递增')
        duration = point.get('duration_ms',0)
        if type(duration) is not int or duration<0 or duration%50 or t+duration>86400000:
            raise ValueError('渐变时长须为 50 ms 整数倍，结束时刻不超过一天')
        previous = t+duration
        check_fields(point['values'], FIELDS)
    return deepcopy(cfg)


def mix(a,b,ratio):
    if ratio>=1:
        return dict(b)
    return {key:v+(b[key]-v)*ratio for key,v in a.items()}


def scheduled(cfg, ms):
    values = cfg['initial']
    for point in cfg['timeline']:
        if ms<point['at_ms']:
            break
        duration = point.get('duration_ms',0)
        if ms-point['at_ms']<duration:
            return mix(values,point['values'],(ms-point['at_ms'])/duration)
        values = point['values']
    return dict(values)


def native_points(cfg):
    values = cfg['initial']
    yield 0,values
    for point in cfg['timeline']:
        duration = point.get('duration_ms',0)
        for elapsed in range(50,duration,50):
            yield point['at_ms']+elapsed,mix(values,point['values'],elapsed/duration)
        values = point['values']
        yield point['at_ms']+duration,values


def write_native(path, cfg):
    doc = ET.fromstring('<OpenSCENARIO><FileHeader revMajor="1" revMinor="0" '
                        'date="2023-03-20T14:30:00" author="S" /><Catalog /></OpenSCENARIO>')
    # envpb selects the previous point on equality. Keep the intended time and
    # actual readback separate. Never issue the next row to compensate for lag.
    for ms, v in native_points(cfg):
        env = ET.SubElement(doc.find('Catalog'),'Environment',name='Environment'+str(ms))
        params = ET.SubElement(env,'ParameterDeclarations')
        ET.SubElement(params,'ParameterDeclaration',name='TimeStamp',parameterType='integer',value=str(ms))
        date = datetime(2023,3,20,14,30)+timedelta(milliseconds=ms)
        ET.SubElement(env,'TimeOfDay',animation='false',dateTime=date.isoformat(timespec='milliseconds'))
        weather = ET.SubElement(env,'Weather',cloudState='free')
        ET.SubElement(weather,'Sun',azimuth='0',elevation='0.7',intensity=str(v['sun_lux']))
        ET.SubElement(weather,'Fog',visualRange=str(v['visibility_m']))
        rain = v['rain_mmh']
        ET.SubElement(weather,'Precipitation',intensity=str(rain),precipitationType='rain' if rain else 'dry')
        ET.SubElement(env,'RoadCondition',frictionScaleFactor='1')
    with path.open('xb') as stream:
        ET.ElementTree(doc).write(stream,encoding='utf-8',xml_declaration=True)


@lru_cache(maxsize=1)
def weather_message():
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
    schema = descriptor_pb2.FileDescriptorProto(name='weather.proto',syntax='proto3')
    env = schema.message_type.add(name='EnvironmentalConditions')
    env.field.add(name='unix_timestamp', number=4, type=3)
    for number,name,fields in [(8,'precipitation',[(1,'intensity',1),(2,'type',5)]),
                               (9,'fog',[(1,'visibility',1)]),(12,'sun',[(3,'intensity',1)])]:
        child = schema.message_type.add(name=name.title())
        for index,key,kind in fields:
            child.field.add(name=key,number=index,type=kind)
        env.field.add(name=name,number=number,type=11,type_name='.'+child.name)
    pool = descriptor_pool.DescriptorPool()
    pool.Add(schema)
    return message_factory.GetMessageClass(pool.FindMessageTypeByName(env.name))


def read_native(ms, raw, epoch=EPOCH):
    from google.protobuf.message import DecodeError
    row = dict(topic='ENVIRONMENTAL', received_ms=ms, payload=raw.hex(), quality='missing', values=None,
               file='original' if epoch is None else 'generated')
    if not raw:
        return row
    try:
        env = weather_message().FromString(raw)
        t = env.unix_timestamp
        row.update(unix_ms=t, source_ms=t-epoch if epoch is not None else None,
                   precipitation_type=env.precipitation.type)
        rain = env.precipitation.intensity
        if not all(env.HasField(k) for k in ('precipitation','fog','sun')) or not t:
            return row
        if env.precipitation.type not in (0,1) or (env.precipitation.type==1)!=(rain>0):
            return dict(row,quality='unsupported')
        v = dict(rain_mmh=rain, visibility_m=env.fog.visibility,sun_lux=env.sun.intensity)
        check_fields(v,FIELDS)
    except (DecodeError,ValueError):
        return dict(row,quality='invalid')
    source = row['source_ms']
    if source is None:
        return dict(row,quality='unverified_clock',values=v)
    # The 1.0.0 interpolator floors floating point Unix offsets. A nominal
    # previous tick can be one millisecond low. Keep the original stamp.
    age = ms-source
    quality = ('future' if age<0 else 'expired' if source<0 or age>51 else 'valid')
    return dict(row,values=v,quality=quality)


def degrade(cfg, model):
    if not model:
        return cfg
    v = dict(cfg)
    for name in ('front_m','rear_m','left_m','right_m'):
        v[name] *= model['range_ratio']
    if cfg['mode']!='simulated':
        v.update(mode='simulated',delay_ms=0,noise_m=0,miss_rate=0,false_rate=0)
    v.update(noise_m=math.hypot(v['noise_m'],model['noise_m']),
             miss_rate=1-(1-v['miss_rate'])*(1-model['miss_rate']))
    return v


def context(ms, values, rain, mu):
    if not values:
        return dict(query_id=f'S/{ms}',environment_valid=False,weather_type=0,
                    failure_reason='environment missing, invalid or stale')
    return dict(query_id=f'S/{ms}',environment_valid=True,
                weather_type=2 if rain>0 else 4 if values['visibility_m']<50 else 1,
                rain_intensity=float(rain),snow_intensity=0.,visibility_distance=float(values['visibility_m']),
                road_friction=float(mu),wind_speed=0.,low_visibility=values['visibility_m']<50,
                slippery_road=False,severe_weather=False,failure_reason='')


class Weather:
    def __init__(self, cfg):
        self.cfg = validate(cfg)
        self.effects = cfg['effects']
        self.physics = self.sensor = None
        self.last = None
        self.override = None
        self.transition = None

    def values(self, ms, native):
        change = self.override
        if not change:
            return native['values'] if native['quality']=='valid' else None
        duration = change['duration_ms']
        fraction = (ms-change['effective_ms'])/duration if duration else 1
        return mix(change['start'],change['values'],fraction)

    def apply(self, ms, event, command, native):
        validate_action(command)
        if command['action']=='native':
            if not self.override:
                return '当前已使用原生天气'
            self.override = None
        else:
            start = self.values(ms,native)
            if command['duration_ms'] and not start:
                return '缺少有效起始天气，不能渐变'
            self.override = dict(event=event,effective_ms=ms,start=start,
                                 duration_ms=command['duration_ms'],values=command['values'])
        self.transition = dict(event=event,effective_ms=ms,action=command['action'])
        return ''

    def step(self, ms, native):
        cfg, flags, model = self.cfg,self.effects,self.cfg['model']
        current = self.values(ms,native)
        source = 'S_simulated' if self.override else 'ENVIRONMENTAL'
        frame = dict(native=native,setting=None if native.get('file')=='original' else scheduled(cfg,ms),
                     override=self.override,transition=self.transition,
                     units=UNITS,effects=flags,
                     model='linear-v1',parameters=model,validated=False,
                     applied_motion=self.physics, visual='no_render_feedback' if flags['visual'] else 'off')
        self.transition = None
        # Hold the last response on dropout, but never reissue a stale observation to LD.
        if current:
            weight = min(current['rain_mmh']/model['full_rain_mmh'],1.)
            mu = model['dry_mu']*(1-weight)+model['wet_mu']*weight
            self.last = dict(source=source,effective_ms=ms,values=current,mu=mu,rain_intensity=weight)
            if flags['physics']:
                self.physics = dict(source=source,from_ms=ms,mu=mu,longitudinal_limit_mps2=mu*9.80665)
            if flags['perception']:
                self.sensor = dict(source=source,from_ms=ms,range_ratio=1-weight*(1-model['range_ratio']),
                                   noise_m=model['noise_m']*weight,miss_rate=model['miss_rate']*weight)
        frame.update(current=self.last if current else None,held=self.last if not current else None,
                     perception=self.sensor,next_motion=self.physics,
                     algorithm=dict(source='S' if flags['algorithm'] else 'P1_default', sent_ms=None,
                                    received_ms=None, feedback=[]))
        if flags['algorithm']:
            frame['algorithm']['weather_source'] = source
            frame['algorithm']['message'] = context(ms,current,weight if current else None,mu if current else None)
        return frame


def verify_step(mirror, ms, native, results, actual):
    """Replay accepted commands on the SDK side against the original native sample."""
    for row in results:
        if row['command']['op']=='weather' and not row['error']:
            if mirror.apply(ms,row['event'],row['command'],native):
                raise ValueError('天气操作与起始状态不一致')
    expected = mirror.step(ms,native)
    if (any(actual.get(k)!=v for k,v in expected.items() if k!='algorithm') or
            actual['algorithm'].get('message')!=expected['algorithm'].get('message')):
        raise ValueError('天气回读与原生消息或模拟操作不一致')
