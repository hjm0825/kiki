"""离线注入失联、错代、重复和冲突包，确保不会被当作清障。"""
import json
import sys
from pathlib import Path

import pytest

root = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(root / 'vendor/tad-python-sdk-1.0.0'), str(root / 'maps'), str(root)]
from barrier import TOPIC
from barrier_ego import JoinedStep, Traffic
from check_barrier import hold_cases


class Step:
    def __init__(self, packet):
        self.raw = json.dumps(packet).encode() if packet is not None else b''
        self.native = Traffic()
        self.native.staticObstacles.add(id=12)
        self.native.cars.add(id=77)

    def timestamp(self):
        return 1500

    def get_subscribed_message(self, name):
        return self.raw if name == TOPIC else self.native.SerializeToString()


@pytest.mark.parametrize('packet', [
    None, dict(ms=1450, token='other', entities=[]),
    dict(ms=1400, token='id', entities=[]), dict(ms=1500, token='id', entities=[])])
def test_untrusted_state(packet):
    with pytest.raises(RuntimeError):
        JoinedStep(Step(packet), 'id')


@pytest.mark.parametrize('ids', [[12], [77, 77]])
def test_static_conflict(ids):
    step = Step(dict(ms=1450, token='id', entities=[dict(id=i) for i in ids]))
    with pytest.raises(ValueError):
        JoinedStep(step, 'id').get_subscribed_message('TRAFFIC')


def test_native_unchanged():
    for items in ([dict(id=77)], []):
        step = Step(dict(ms=1450, token='id', entities=items))
        world = Traffic.FromString(JoinedStep(step, 'id').get_subscribed_message('TRAFFIC'))
        assert [o.id for o in world.cars] == [77]
        assert [o.id for o in world.staticObstacles] == [12] + [o['id'] for o in items]
        assert [o.id for o in step.native.staticObstacles] == [12]


def test_wait_restarts():
    hold_cases()
