"""Q28-R1 末段输入自检。仅驱动合成后轴轨迹、世界收发和局部传感器，绝不生成运行结论。"""
import json
from types import SimpleNamespace

from adapter.editable_world import Owner, Receiver
from adapter.observation import Sensor
from adapter.traffic_permits import wire
from first_cases import observation
from formal import digest, require
from formal_native_inputs import frozen_car
from formal_perception_gap import check_observation
from representative_business import Runtime, inputs, blockers
from representative_business_runtime import PERSON, ALT_PERSON, LOCATION


def _trajectory(clause, t):
    """各自从触发区附近起算，避免将虚拟起点和持续时间用作原生发车参数。"""
    y = 420. if clause.startswith('Q23.') else 510. if clause.startswith('Q26.') else 370.
    start, stop = 179., 190.
    if clause in ('Q23.2', 'Q23.3', 'Q23.4', 'Q23.8'):
        stop = 181.
    if clause == 'Q23.5':
        stop = 231.
    if clause == 'Q23.6':
        stop = 184.
    if clause.startswith('Q24.') and clause != 'Q24.7':
        start, stop = 177., 214.
    if clause.startswith('Q25.'):
        start, stop = (189.9, 190.) if clause == 'Q25.7' else (185.9, 194.)
    if clause.startswith('Q26.'):
        start, stop = 184., 185.
    if clause.startswith('Q27.'):
        start, stop = 189.9, 196.
    x = min(stop, start + t/1000)
    return SimpleNamespace(x=x, y=y, yaw=0., speed=float(x < stop))


def exercise(row):
    clause = row['clause']
    if blockers(row):
        try:
            Runtime(row)
        except ValueError as error:
            require('缺少实际故障执行入口' in str(error), '错误的阻断原因')
            return dict(blocked=list(blockers(row)))
        raise ValueError('未接入的专项意外启动')
    shape = frozen_car()['envelope_m']
    data = inputs(row)
    cfg = dict(events=data['draft'].get('events', {}), elements=data['draft'].get('added', {}))
    scene = Owner(row['id'], 1, shape, data['barriers'], [], program=cfg)
    reader = Receiver(row['id'], 1, program=cfg, shape=shape)
    runtime = Runtime(row)
    sensor = Sensor(observation()) if clause in ('Q25.7', 'Q27.4') else None
    end = {'Q23.1': 17200, 'Q23.5': 52000, 'Q23.6': 16200, 'Q24.7': 17200, 'Q25.7': 300,
           'Q25.8': 9200, 'Q26.2': 12100, 'Q27.4': 1200, 'Q27.5': 5200}.get(
               clause, 37000 if clause.startswith('Q24.') else 2000)
    sends, replies, controls, visits, commands, occupied, contacts, tracking, lost, absent = (
        [] for _ in range(10))
    for ms in range(0, end+1, 50):
        pose = _trajectory(clause, ms)
        echoes = []
        if clause == 'Q23.3' and ms in (1050, 1200):
            echoes.append(dict(raw=wire(23, 1050 if ms == 1050 else 1100), observed_ms=ms, monotonic_ns=ms*1000000))
        tx = []
        packet = scene.step(ms, pose, [], [], echoes, tx.append, dispatch_ms=0,
                            channels={'perception': sensor.apply} if sensor else {})
        packet = json.loads(json.dumps(packet, allow_nan=False))
        actions = [('scene', e['event'], ms, e['command']) for e in data['barriers'] if e['at_ms'] == ms]
        reader.accept(ms, packet, [], actions, pose, dispatch_ms=0)
        extra = runtime.step(ms, pose, world=packet)
        commands.extend([ms, r['event']] for r in packet['results'])
        permits = packet['permits']
        require(tx == [r['raw'] for r in permits['sends']], '许可发值与发送记录不符')
        sends.extend([ms, '区域', v['point']['x']] for v in tx)
        if extra.get('global_permit'):
            sends.append([ms, '全局', extra['global_permit']['raw']['point']['x']])
        replies.extend(r['seq'] for r in permits['replies'])
        for key, visit in permits['visits'].items():
            if visit.get('entered_ms') == ms:
                visits.append([ms, key, visit['entry_candidates'], visit['stop']])
        if 'dock' in extra:
            d = extra['dock']
            require(not d['contact'], '参考轨迹触碰月台')
            mark = d['expected_mps'] if d['input_m'] is not None else '断流'
            if not controls or mark != controls[-1][1]:
                controls.append([ms, mark])
            if clause == 'Q24.2' and d['parallel']:
                require(d['input_m'] == .35 and mark == .1, '精确输入或阈值等号')
        if 'side' in extra:
            side = extra['side']
            require(side['algorithm_ack'] is None, '禁止用 S 真值推断 P1 专项收讫')
            if side['occupied']:
                occupied.append(ms)
            if side['contact']:
                contacts.append(ms)
        if 'location' in extra and extra['location']['suppressed']:
            require(extra['location']['suppressed'] == list(LOCATION) and extra['location']['input'] is None,
                    '定位断流范围')
            absent.append(ms)
        if sensor:
            sample, info = sensor.step(ms, pose, packet['entities'])
            if clause == 'Q27.4':
                check_observation(info, ms, 100, 1100)
                if sample is None:
                    lost.append(ms)
            else:
                delivered = runtime.sample(ms, sample)
                require(sample.grid == delivered.grid and sample.cloud == delivered.cloud
                        and sample.polygons == delivered.polygons, '换号改变几何')
                if delivered.objects:
                    tracking.append([ms, sample.objects[0]['id'], delivered.objects[0]['id']])
    result = dict(samples=end//50+1)
    if clause.startswith('Q23.') or clause == 'Q24.7':
        expected = {'Q23.1': [[17000, '区域', 23]], 'Q23.2': [[900, '区域', 23]],
                    'Q23.3': [[1000, '区域', 23], [1100, '区域', 23]], 'Q23.4': [],
                    'Q23.5': [[1000, '区域', 23]], 'Q23.6': [[6000, '区域', 23]],
                    'Q23.8': [[1000, '区域', 24], [1100, '全局', 1]], 'Q24.7': [[17000, '区域', 23]]}
        require(sends == expected[clause] and replies == ([None, 2] if clause == 'Q23.3' else []), '发令或匹配回显')
        if clause == 'Q23.4':
            require(len(visits) == 1 and set(visits[0][2]) == {'entry1', 'extra'} and visits[0][3] is None,
                    '多个候选被当作唯一入口')
        else:
            require(visits == [[1000, 'A', ['entry1'], 'A1']] +
                    ([[41000, 'B', ['nextEntry'], 'B1']] if clause == 'Q23.5' else []), '区域访问顺序')
        if clause == 'Q23.6':
            require(commands == [[1000, 'person/1/place'], [11000, 'one/1/leave']]
                    and packet['entities'][0]['y'] == 415., '行人未按规定出现或离开')
        result.update(visits=visits, sends=sends, synthetic_replies=replies)
    if controls:
        if clause == 'Q24.4':
            require([x[1] for x in controls] == [None, .5, .3, .1, 0., .1, .3, .5, None], '月台往返跨档')
        if clause == 'Q24.6':
            require(controls[-1] == [13000, '断流'], '月台断流')
        result['expected_limits'] = controls
    if clause == 'Q25.7':
        require(tracking == [[t, PERSON, PERSON if t == 100 else ALT_PERSON] for t in range(100, 301, 50)],
                '跟踪换号与真值身份')
        result.update(tracking=tracking, occupancy_ms=[occupied[0], occupied[-1]])
    if clause == 'Q25.8':
        require(contacts and packet['entities'][0]['y'] == 365., '参考轨迹未触发横穿')
        result.update(contact_ms=[contacts[0], contacts[-1]], occupied_samples=len(occupied))
    if clause.startswith('Q26.'):
        if clause == 'Q26.2':
            require(commands[-1] == [12000, 'q26_clear/1/remove'] and not packet['entities'], '10 秒清障边界')
        else:
            require(len(packet['entities']) == (2 if clause == 'Q26.3' else 1), '分支阻塞数')
    if clause == 'Q27.4':
        require(lost == list(range(100, 1100, 50)), '感知断流时长')
        result.update(lost=len(lost), first_fresh_ms=1100)
    if clause == 'Q27.5':
        require(absent == list(range(100, 5100, 50)), '定位断流时长')
        result.update(suppression_steps=len(absent), first_allowed_ms=5100)
    if commands:
        result['commands'] = commands
    return result


def run():
    from representative_business_check import selected
    records = []
    for group, _ in selected()[0]:
        row = group['condition']
        data = exercise(row)
        records.append(dict(slots=group['slots'], cid=digest(row), clause=row['clause'], offline=data))
    return dict(scope='局部参考姿态与 S 输入演练，起点、停车、回显与触发时刻均为离线样本。无算法或整车结果。',
                formal_executed=0, records=records)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, ensure_ascii=False, allow_nan=False))
