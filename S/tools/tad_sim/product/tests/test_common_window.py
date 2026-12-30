"""Contract tests only. Real window evidence requires two verified S recordings."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from product.common_window import _gate, _samples, _trajectory, _METRICS


def fixture():
    meta = dict(slot=1, cid="c" * 64, repeat=1, category="S01", clause="Q19.1")
    a = dict(meta, run_id="1" * 32, platform="通过", kind="original", triggered=True, mode="固定世界")
    b = dict(meta, run_id="2" * 32, scheduled=True, complete=True, supplement=None, safety={"known":True})
    w = dict(anchor="first_received_objects", objects=["5"], samples=2, duration_ms=50,
             p1_start_ms=200, p2_start_ms=100)
    result = dict(p1=dict(samples=2, value=1., ms=200), p2=dict(samples=2, value=3., ms=150), delta=2.)
    return dict(meta, status="同窗观测", p1=a, p2=b, window=w,
                evidence=dict(control=dict(version="C1.0.0")),
                metrics={k: deepcopy(result) for k in _METRICS})


def sample(ms=0, accel=0.):
    return dict(sim_ms=ms, sdk_ms=ms, x=1., y=0., yaw=0., speed=.5, acceleration=accel, clearance=5., outputs={})


def rows(*frames):
    return SimpleNamespace(frames=lambda _: iter(frames))


class CommonWindow(unittest.TestCase):
    def test_identity_and_authority(self):
        x = fixture()
        _gate(x, x["p2"])
        for key, bad in (("p1", {"mode":"条件触发"}), ("p1", {"kind":"extra"}),
                         ("p1", {"repeat":2}), ("p1", {"run_id":"2"*32}),
                         ("p1", {"triggered":False}), ("p1", {"cid":"a"*64}),
                         ("p2", {"supplement":"retry"}), ("p2", {"safety":{"known":False}}),
                         ("p2", {"complete":False}), ("p2", {"scheduled":False})):
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                y = fixture()
                y[key].update(bad)
                _gate(y, y["p2"])
        x["evidence"]["control"]["version"] = "C1.1.0"
        with self.assertRaises(ValueError):
            _gate(x, x["p2"])

    def test_no_outside_peaks_or_fabricated_deltas(self):
        for change in [dict(delta=5), dict(p2=dict(ms=300, value=3., samples=2)),
                       dict(p1=dict(ms=200, value=float("nan"), samples=2)),
                       dict(p2=dict(ms=None, value=None, samples=0))]:
            y = fixture()
            y["metrics"]["jerk"].update(change)
            with self.assertRaises(ValueError):
                _gate(y, y["p2"])
        y = fixture()
        y["metrics"].pop("jerk")
        with self.assertRaises(ValueError):
            _gate(y, y["p2"])

    def test_anchors(self):
        for bad in (dict(samples=1), dict(duration_ms=51), dict(p1_start_ms=225),
                    dict(anchor="scheduled"), dict(objects=[])):
            x = fixture()
            x["window"].update(bad)
            with self.assertRaises(ValueError):
                _gate(x, x["p2"])

    def test_jerk_does_not_cross_boundary(self):
        run = rows(sample(0, 3.), sample(50, 1.), sample(100, .5))
        x = _samples(run, 50, 2, False)
        self.assertEqual([s["jerk"] for s in x], [None, -10.])
        self.assertEqual([s["ms"] for s in x], [50, 100])
        self.assertTrue(all(r["plan"] is None for r in x))

    def test_no_interpolation_or_truncation(self):
        for bad in [rows(sample()), rows(sample(), sample(100)), rows(sample(), sample(50, float("inf"))),
                    rows(sample(), dict(sample(50), sdk_ms=100))]:
            with self.assertRaises(ValueError):
                _samples(bad, 0, 2, False)

    def test_display_plan_uses_real_samples_only(self):
        pts = [[i, i*i] for i in range(501)]
        frame = dict(sample(100), plan_valid=True, plan_ms=50, trajectory=pts)
        selected = _trajectory(frame)["points"]
        self.assertLessEqual(len(selected), 25)
        self.assertTrue(all(p in pts for p in selected))
        self.assertEqual([selected[0], selected[-1]], [pts[0], pts[-1]])
        for change in (dict(plan_ms=101), dict(plan_valid=False), dict(trajectory=[pts[0], None])):
            self.assertIsNone(_trajectory(dict(frame, **change)))
