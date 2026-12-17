"""仅由 isolated.py 注册的原生全局模块，独立订阅 Traffic。"""
import argparse
import json
from pathlib import Path
import time


def register(root, config, mode):
    traffic = next(item for item in config['configs'] if item['name'] == 'Traffic')
    if mode in ('traffic', 'static'):
        traffic['binArgs'].extend(['--ManualVehicle=true', '--LogLevel_ManualVehicle=true'])
    command = ('export LD_LIBRARY_PATH="$TADSIM/service/simdeps"; '
               'export PYTHONPATH="$1/vendor/tad-python-sdk-1.0.0"; '
               'exec "$1/venv/bin/python" -u "$1/tools/tad_sim/probes/world.py" "${@:2}"')
    config['configs'].append(dict(traffic, name='Readback', initArgs={}, binPath='/bin/bash',
                                  binArgs=['-ec', command, 'probe', str(root), mode]))
    config['scheme']['schemes'][-1]['modules'].append(dict(name='Readback', priority=50))


class Readback:
    def __init__(self, mode):
        self.mode = mode
        self.path = Path(__file__).resolve().parents[4] / 'world.jsonl'
        self.target = None

    def on_init(self, helper):
        helper.subscribe('TRAFFIC')
        if self.mode == 'clock':
            from timing import weather_message
            self.weather = weather_message()
            helper.subscribe('ENVIRONMENTAL')
        if self.mode in ('traffic', 'static'):
            helper.publish('TX_Manual_Vehicle')

    def on_reset(self, helper):
        self.target = None
        self.path.write_text('')

    def on_step(self, helper):
        from traffic_pb2 import Traffic, ManualVehicleControlInfoArray
        stamp = int(helper.timestamp())
        raw = helper.get_subscribed_message('TRAFFIC')
        world = Traffic.FromString(raw)
        cars = {str(c.id): [c.x, c.y, c.heading, c.v] for c in world.cars}
        row = dict(ms=stamp, wall=time.monotonic(), received=bool(raw), cars=cars,
                   native_time=world.time, static={str(c.id): [c.t, c.x, c.y, c.heading, c.type,
                   c.length, c.width, c.height] for c in world.staticObstacles})
        if self.mode == 'clock':
            payload = helper.get_subscribed_message('ENVIRONMENTAL')
            if payload:
                env = self.weather.FromString(payload)
                row['weather'] = [env.fog.visibility, env.precipitation.type,
                                  env.precipitation.intensity]
                row['payload'] = payload.hex()
        if self.mode in ('traffic', 'static'):
            msg = ManualVehicleControlInfoArray()
            if stamp == 9000:
                x, y, heading, _ = cars['1']
                self.target = (x, y - .000018, heading)
            if 9000 <= stamp < 9500:
                for ident in (1, 77):
                    loc = msg.vehicles_control_info.add(id=ident).veh_control_info
                    loc.t = stamp / 1000
                    loc.position.x, loc.position.y, loc.rpy.z = self.target
                row['sent'] = {'ids': [1, 77], 'position_yaw': self.target}
            helper.publish_message('TX_Manual_Vehicle', msg.SerializeToString())
        with self.path.open('a') as stream:
            print(json.dumps(row), file=stream)

    def on_stop(self, helper):
        pass


def rows(out):
    return [json.loads(line) for line in (out / 'world.jsonl').read_text().splitlines()]


def probe(control, mode):
    import xml.etree.ElementTree as ET
    out = control.root.parent
    if mode == 'static':
        path = control.root / 'runs/tad-sim/desktop/userdata/data/scenario/scene/横车穿行_traffic.xml'
        tree = ET.parse(path)
        ET.SubElement(tree.find('obstacles'), 'obstacle', id='77', routeID='1', laneID='-1',
                      start_s='12', start_t='2', end_t='7', l_offset='0', obstacleType='Cone',
                      length='0.4', width='0.4', height='0.7', direction='0', start_angle='0')
        tree.write(path, encoding='utf-8', xml_declaration=True)
    if mode == 'script':
        path = control.root / 'runs/tad-sim/desktop/userdata/data/scenario/scene/横车穿行_traffic.xml'
        tree = ET.parse(path)
        vehicles = tree.find('vehicles')
        events = tree.find('scene_event')
        ET.SubElement(vehicles, 'vehicle', dict(vehicles[0].attrib, id='2', start_t='2',
                                                 start_s='10', eventId='2'))
        ET.SubElement(events, 'event', dict(events[0].attrib, id='2', name='远期启动',
                                             condition1='trigger_time:50.0,equation_op:gte'))
        tree.write(path, encoding='utf-8', xml_declaration=True)
    token = control.prepare({'scene_id': 2, 'record': True})['token']
    job = control.sessions[token]
    control.start(dict(token=token))
    deadline = time.monotonic() + 85
    while not job.completed.wait(.1):
        sample = (control.latest(job).get('packet') or {}).get('sample_ms', -1)
        if sample >= 11000 or time.monotonic() >= deadline:
            control.stop(dict(token=token))
            break
    if job.error:
        raise RuntimeError(job.error)
    frames = rows(out)
    assert frames[-1]['ms'] >= 11000
    assert all(b['ms'] - a['ms'] == 50 for a, b in zip(frames, frames[1:]))
    return dict(run_id=token, frames=len(frames), first_motion=next(
        (r['ms'] for r in frames if r['cars'].get('1', [0])[-1] > .01), None),
        first_seen={k: next(r['ms'] for r in frames if k in r['cars'])
                    for k in sorted({k for r in frames for k in r['cars']})},
        second_moving=sum(r['cars'].get('2', [0])[-1] > .01 for r in frames),
        samples=[r for r in frames if r['ms'] in (0, 2000, 7000, 8050, 9000, 9050, 9500, 11000)])


if __name__ == '__main__':
    from txsim_module import SimModuleService
    parser = argparse.ArgumentParser()
    parser.add_argument('mode')
    parser.add_argument('--ip_addr_port', default='')
    args = parser.parse_args()
    SimModuleService().serve('Readback', Readback(args.mode), args.ip_addr_port)
