"""No native scheduler or vehicle is run by these mutation tests."""
from copy import deepcopy
import unittest

from . import deadline_audit as audit
from . import test_route_chain as routes


def callback(expired):
    arm = 1_000_000_000
    deadline = arm + audit.INNER
    read = deadline + (4_000_000 if expired else -1_000_000)
    return dict(arm_ns=arm, arm_done_ns=arm+100, read_before_ns=read, read_after_ns=read+100,
                disarm_before_ns=read+200, disarm_after_ns=read+400, deadline_ns=deadline,
                read_status='count' if expired else 'would_block', timeout=expired,
                reason='timerfd_expired' if expired else 'disarmed_with_remaining',
                remaining_ns=0 if expired else deadline-read-300, expirations=1 if expired else None)


class ClockWitness(unittest.TestCase):
    def test_expiry_requires_one_kernel_read(self):
        ok = callback(False)
        self.assertEqual(audit._timer(ok, audit.INNER), ok['remaining_ns'])
        hit = callback(True)
        self.assertEqual(audit._timer(hit, audit.INNER), 0)
        for field, bad in (('timeout', 1), ('remaining_ns', False), ('remaining_ns', 1),
                           ('expirations', 0), ('expirations', 2), ('expirations', True),
                           ('read_status','would_block'), ('reason','expiry_race_unproven'),
                           ('read_before_ns', hit['deadline_ns']-1), ('unknown', 'other')):
            with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                audit._timer(dict(hit, **{field:bad}), audit.INNER)
        with self.assertRaises(ValueError):
            audit._timer(dict(ok, remaining_ns=0), audit.INNER)
        with self.assertRaises(ValueError):
            audit._timer(dict(hit, deadline_ns=hit['arm_ns']+audit.OUTER), audit.OUTER)

    def test_packet_duration_is_not_a_timeout_signal(self):
        control, plan = audit.ROLES.values()
        expired = {control:False, plan:True}

        def read(elapsed, flags, **native):
            packet = dict(ec=0, stepMessage=dict(timestamp=50), moduleStatus=[
                dict(name='Ego_001-'+control, feedback='', ec=0, elapsedTime=0),
                dict(name='Ego_001-'+plan, feedback='', ec=0, elapsedTime=elapsed, **native)])
            sample = dict(source='coordinator', quality='recorded', gaps={}, sim_ms=50,
                          sample_ms=50, value=dict(packet=packet, monotonic_ns=100))
            step = dict(packet_sha256=audit._digest(packet))
            return audit._packet(sample, step, 50, False, flags)

        self.assertEqual(read(54,expired)[0][plan],54)
        self.assertEqual(read(54,expired,timeout=True)[0][plan],54)
        for value, flags, native in [(54,expired,dict(timeout=False)),
                                     (54,expired,dict(timeout=1)),
                                     (54,{control:False,plan:False},{}),
                                     (49,expired,{}), (True,expired,{})]:
            with self.subTest(value=value,native=native), self.assertRaises(ValueError):
                read(value,flags,**native)


class ServiceRoute(unittest.TestCase):
    def setUp(self):
        case=routes.RouteHistory()
        case.setUp()
        self.frames, self.manifest = case.frames, case.manifest
        self.path='/p2/simulation/v3/run_'+audit._digest(case.old)[:32]+'/control'
        self.bounds=dict(arm_done_ns=100, read_before_ns=1000)
        for seq,f in enumerate(self.frames,1):
            f['resources']=dict(wall_ns=600)
            f['p2']['control']['diagnostics']=dict(
                service=self.path, request_seq=seq, controller_pid=31, wire_version=3, fault='',
                origin='c1_simulation_adapter', ros_domain=156, processing_ns=30, round_trip_ns=90)

    def check_service(self, fs):
        commits = audit._commits(self.manifest, fs)
        context = self.manifest['p2_context']
        for i,f in enumerate(fs):
            ms = f['sim_ms']
            context = commits.get(ms,context)
            audit._service(f,context,ms,i+1,self.path,31,self.bounds)
        return commits

    def test_service_uses_original_endpoint_and_current_route_only(self):
        commits=self.check_service(self.frames)
        self.assertEqual(list(commits),[450])
        self.assertEqual(commits[450]['route'],2)
        for kind in ('ticket','marker','old','endpoint','order','clock','integral'):
            fs=deepcopy(self.frames)
            c=fs[-1]['p2']['control']
            if kind=='ticket':
                fs[9]['p2']['input']['scene']['reroute']['ticket']['digest']='changed'
            if kind=='marker':fs[9].pop('route_transition')
            if kind=='old':c['receipt']['header']['context']=self.manifest['p2_context']
            if kind=='integral':c['receipt']['header']['context']=dict(commits[450],segment=True)
            if kind=='endpoint':c['diagnostics']['service']+='/other'
            if kind=='order':c['diagnostics']['request_seq']=1
            if kind=='clock':fs[-1]['resources']['wall_ns']=150
            with self.subTest(kind=kind),self.assertRaises((ValueError,KeyError)):
                self.check_service(fs)

    def test_other_categories_cannot_switch(self):
        self.manifest['condition']['category']='S01'
        with self.assertRaisesRegex(ValueError,'非改路'):
            self.check_service(self.frames)
        self.assertEqual(self.check_service(self.frames[:9]),{})


if __name__ == '__main__':
    unittest.main()
