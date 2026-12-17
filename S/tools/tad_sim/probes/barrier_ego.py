"""隔离 SDK 入口。合并两个来源后沿用原有 T100 执行、感知和存档逻辑。"""
import argparse
import json
import os
from pathlib import Path
import sys

from barrier import OUT, ROOT, TOPIC, ROS_ID, private

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from module import SimModuleService, T100Module, Traffic


class JoinedStep:
    def __init__(self, helper, token):
        self.helper = helper
        self.packet = None
        stamp = round(helper.timestamp())
        payload = helper.get_subscribed_message(TOPIC)
        if not stamp and not payload:
            return
        if not payload:
            raise RuntimeError('路障通道断流')
        data = json.loads(payload)
        if data['token'] != token or data['ms'] != stamp - 50:
            raise RuntimeError(f"路障心跳与主车不同步 {data['ms']} / {stamp}")
        self.packet = data

    def __getattr__(self, name):
        return getattr(self.helper, name)

    def get_subscribed_message(self, topic):
        raw = self.helper.get_subscribed_message(topic)
        if topic != 'TRAFFIC' or not self.packet:
            return raw
        world = Traffic.FromString(raw)
        for item in self.packet['entities']:
            if any(o.id == item['id'] for o in world.staticObstacles):
                raise ValueError('临时静物与原生静物 ID 冲突')
            world.staticObstacles.add(t=self.packet['ms'], **item)
        return world.SerializeToString()


class Trial(T100Module):
    def on_init(self, helper):
        super().on_init(helper)
        helper.subscribe(TOPIC)

    def on_reset(self, helper):
        super().on_reset(helper)
        self.token = json.loads((OUT / 'barrier.json').read_bytes())['token']

    def on_step(self, helper):
        super().on_step(JoinedStep(helper, self.token))

    def _publish(self, helper, t, frame, actors):
        super()._publish(helper, t, frame, actors)
        from mixed import contacts
        frame['script_contacts'] = contacts(actors)
        if helper.packet and helper.packet['event']:
            self.archive.event(t, ROS_ID, helper.packet['event'], helper.packet)
        frame['static_owner_ms'] = helper.packet['ms'] if helper.packet else None
        state = dict(ms=t, actors=actors, **{k: frame[k] for k in (
            'x', 'y', 'yaw', 'speed', 'collision', 'clearance')})
        temp = OUT / 'ego/pending'
        temp.write_text(json.dumps(state))
        temp.replace(OUT / 'ego' / str(t))


if __name__ == '__main__':
    private()
    parser = argparse.ArgumentParser()
    parser.add_argument('--ip_addr_port', default='')
    args = parser.parse_args()
    module = Trial(ROOT, os.environ['T100_STATE'])
    try:
        SimModuleService().serve('Ego_001-P1_Planning', module, args.ip_addr_port)
    finally:
        module.close()
