"""Negative cases are made-up inputs. No past sample confers live authority."""
import unittest
from unittest.mock import patch

from product.live_window import HumanViews

RUN='e'*32
WALL=9_000_000_000


def packet(t, *, clear=True, revision=1, gaps=None, age_ms=45):
    ctx=dict(task=RUN,ego='Ego_001',epoch=7,route=1)
    world=dict(token=RUN,ms=t,epoch=7)
    freeze=dict(frozen=False,revision=revision,run_id=RUN,epoch=7,source_ms=0)
    fault=dict(id='f3',source_ms=t,clearable=clear,level=3)
    prod=dict(fault=fault,operator_actions=['confirm'],freeze=freeze)
    p2=dict(context=ctx,product=prod,case_id='S09-test')
    frame=dict(sim_ms=t,sdk_ms=t,resources=dict(wall_ns=WALL-age_ms*1_000_000),world=world,p2=p2)
    return dict(run=dict(run_id=RUN,status='recording'),
                packet=dict(frame=frame,sample_ms=t,status='ok',gaps=gaps))


class Views(unittest.TestCase):
    def setUp(self):
        self.views=HumanViews()
        self.command=dict(action='confirm',ego='Ego_001',run_id=RUN,at_ms=32150,payload=dict(fault_id='f3'))
        now=patch('product.live_window.time.monotonic_ns',return_value=WALL)
        self.now=now.start()
        self.addCleanup(now.stop)

    def test_pre_clearance_view_is_not_retroactively_granted(self):
        displayed=packet(32150,clear=False)
        self.views.offer(displayed)
        displayed['packet']['frame']['p2']['product']['fault']['clearable']=True
        with self.assertRaises(ValueError):
            self.views.check(self.command,packet(32200))

    def test_navigation_on_running_world_uses_the_actual_painted_sample(self):
        for op in ('pause','resume','cancel','freeze'):
            views=HumanViews()
            body=dict(self.command,action=op,payload={'revision':1} if op=='freeze' else {})
            displayed=packet(32150,age_ms=290)
            latest=packet(32200)
            for source in (displayed,latest):
                source['packet']['frame']['p2']['product'].pop('operator_actions')
            with self.assertRaises(ValueError):
                views.check(body,latest)
            views.offer(displayed)
            self.assertEqual(displayed['packet']['operator_window_ms'],210)
            views.check(body,latest)
            with self.assertRaises(ValueError):
                views.check(body,packet(32200,revision=2))
            self.now.return_value+=210_000_001
            with self.assertRaises(ValueError):
                views.check(body,latest)
            self.now.return_value=WALL

    def test_history_is_never_an_offered_live_frame(self):
        self.views.offer(packet(32200))
        with self.assertRaises(ValueError):
            self.views.check(self.command,packet(32200))

    def test_world_change_gap_or_reversed_source(self):
        self.views.offer(packet(32150,age_ms=100))
        self.views.check(self.command,packet(32200))
        for kwargs in (dict(revision=2),dict(gaps={'world':'lost'}),dict(age_ms=105),dict(age_ms=-1)):
            with self.assertRaises(ValueError):
                self.views.check(self.command,packet(32200,**kwargs))

    def test_poll_does_not_refresh_stale_data(self):
        sample=packet(32150,age_ms=100)
        self.views.offer(sample)
        self.assertEqual(sample['packet']['operator_window_ms'],400)
        self.now.return_value+=400_000_001
        self.views.offer(sample)
        self.assertEqual(sample['packet']['operator_window_ms'],0)
        with self.assertRaises(ValueError):
            self.views.check(self.command,packet(32200))

    def test_unknown_world_cannot_offer_or_grant(self):
        for k,v in [('run_id','z'*32),('epoch',8),('source_ms',32250),('frozen',None),('revision',0)]:
            sample=packet(32150)
            sample['packet']['frame']['p2']['product']['freeze'][k]=v
            self.views.offer(sample)
            self.assertEqual(sample['packet']['operator_window_ms'],0)
            with self.assertRaises(ValueError):
                self.views.check(self.command,packet(32200))
