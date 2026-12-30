"""Offline Q22.12 counterexamples. Fixtures never count as a captured drive."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from adapter.traffic_permits import Permits
from .cases import compile_case
from .queue_permit import audit
from .scene_io import PermitBridge, build_scene
from .scenarios import context, digest, header


def _trace(name, key, cmd, ms, x, permit=False):
    a = dict(command=cmd, status='done', requested_ms=ms, sent_ms=ms,
             effective_ms=None if permit else ms, observed_ms=None,
             completed_ms=ms, error=None, waiting_for=None)
    if permit:
        a['send_count'] = 1
    return dict(event=name, occurrence=1, trigger_ms=ms, xy=[x,400.],
                time_drift_ms=None, position_drift_m=None, actions={key:a})


def _inputs(slot=2224):
    """Synthetic observations and LD outputs, real S wire codec and bridge."""
    case = compile_case(slot)
    ctx = context('c'*32, case, '3'*64)
    data = case['program']
    owner, bridge = Permits(data['elements']), PermitBridge()
    frames, prev = [], None
    receipts = []
    for ms in range(0,90001,50):
        seq = ms//50+1
        x = 160.+min(ms,19950)/1000.+max(0,ms-42100)/1000.
        v = float(0 < ms < 20000 or ms > 42100)
        lead = dict(id=3221225494, script_id=22, kind='vehicle', created_ms=0, source_ms=ms,
                    x=168.+min(ms,22000)/1000.+max(0,ms-37000)/1000.,
                    speed=float(ms < 22000 or ms >= 37000))
        owner.begin(ms, SimpleNamespace(x=x,y=400.), bridge.replies(ms), bridge.publish)
        events, results = [], []
        if ms == 22000:
            events.append(_trace('brake_22_32', 'v8', dict(speed=0.), ms, x))
        if ms == 37000:
            cmd = data['events']['resume_22']['actions']['go']['command']
            events.append(_trace('resume_22', 'go', cmd, ms, x))
            results.append(dict(origin='event', event='resume_22/1/go', command=cmd, dispatch_ms=ms,
                                effective_ms=ms, trigger_ms=ms, scene_epoch=ctx['epoch'], error=''))
        if ms == 42000:
            cmd = data['events']['permission']['actions']['send']['command']
            owner.tick(('permission',1,'send'),cmd,dict(sent_ms=ms),False,False)
            events.append(_trace('permission','send',cmd,ms,x,True))
        world = dict(ms=ms, permits=owner.frame, token=ctx['task'], epoch=ctx['epoch'],
                     events=events, results=results, entities=[lead])
        f = dict(sim_ms=ms,x=x,y=400.,speed=v,world=world,objects=[lead],
                 control=dict(accepted=True,source_ms=ms-50,throttle=.02 if ms>=42150 else 0.,brake=0.))
        sensor = dict(complete=True,objects=[],header=header(ctx,'perception',ms,seq))
        scene = build_scene(case,ctx,ms,sensor,f,world,prev)
        ego = dict(header=header(ctx,'vehicle',ms,seq), measured=True, speed=v, pose=dict(x=x,y=400.))
        stamp = ms*1000000
        visits, restrictions, news = [], [], []
        held = 168 <= x < 180 and ms < 42000
        if ms == 62200:
            news.append('ended:A:traffic')
        if 168 <= x <= 200:
            inside, granted = 170 <= x, ms >= 42000
            req = 'A/7/201' if inside else ''
            if ms == 10000:
                news.append('entered:'+req)
            visits.append(dict(zone='A', visit=7 if inside else 0, stop_id='stop', inside=inside,
                               arrived_ns=10000000000 if inside else 0, request=req, granted=granted,
                               decision='rule_satisfied' if granted else 'matching_current_authorization',
                               accepted_sequence=int(granted),
                               accepted_instance='S.Traffic/'+ctx['task'] if granted else ''))
            restrictions.append(dict(kind='traffic',source='traffic',id='A',reason='traffic',start=10.,end=40.,
                                     stop_s=None if granted else 20., stop=False,
                                     release='leave_region' if granted else 'matching_current_authorization',
                                     since_ns=stamp, expires_ns=stamp+100000000, revision=ctx['scene']))
        ld = dict(visits=visits, events=news, reason='A:traffic' if restrictions else 'clear',
                  station=x-160., speed_limit=1.5, valid=True, source_ns=stamp,deadline_ns=stamp+100000000,stop=False)
        p = dict(ld=ld,constraints=restrictions,guard=dict(stop=False),
                 lp=dict(intent='FOLLOW',reason='follow:3221225494',request_stop=False))
        limits = dict(header=header(ctx,'ld',ms,seq),stop=False,reason=ld['reason'])
        if held:
            limits['stop_before_s'] = 20.
        d = dict(product=p, permission=dict(context=ctx, move=True, phase='running', grant=2),
                 constraints=limits, trajectory=dict(behavior='stop' if held and not v else 'follow'))
        receipts.extend(bridge.observe(ms,world,scene,d))
        prev = d
        ctl = dict(receipt=dict(header=header(ctx,'c1',ms,seq),grant=2,accepted=True),target_speed=1.,
                   throttle=.02 if ms>=42100 else 0.,brake=0.)
        f['p2'] = dict(input=dict(ego=ego,scene=scene,now_ms=ms), context=ctx,decision=d,protection='',control=ctl)
        frames.append(f)
    trigger = dict(case_sha256=case['case_sha256'],cid=case['cid'],slot=slot,program_sha256=digest(data),
                   events_first_ms=dict(permission=42000,resume_22=37000), permit_sends=1,permit_replies=1,
                   receipts=receipts,missing_external_ops=[],unconfirmed=[],rejected=[])
    return case,frames,trigger,bridge.report()


class QueuePermit(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _inputs()

    def test_current_visit_and_actuation(self):
        proof = audit(*self.source)
        self.assertEqual(proof,audit(*self.source[:2]))
        self.assertEqual(proof,audit(*self.source[:3]))
        expected = dict(motion_clear_ms=42000, ld_exit_ms=62200, visit=1,ld_visit=7,request='A/7/201',entered_ms=10000,lead_stop_ms=22000,
                        lead_release_ms=37000,sent_ms=42000,accepted_ms=42000,released_ms=42000,
                        reply_ms=42050,first_drive_ms=42100,actual_start_ms=42150,start_delay_ms=150,
                        max_unreleased_x_m=179.95,crossing_ms=42200,exit_ms=62150)
        for k,v in expected.items():
            self.assertEqual(proof[k],v,k)
        self.assertEqual(proof['speed_samples']['lead_release_ms']['lead_mps'],1)
        self.assertEqual(proof['speed_samples']['sent_ms']['ego_mps'],0)
        self.assertEqual(proof['speed_samples']['actual_start_ms']['ego_mps'],1)
        self.assertEqual(proof['on_release']['ld_stops'],[])

    def test_another_stop_does_not_disappear_with_permission(self):
        case, rows, trigger, permits = self.source
        rows = rows.copy()
        for n in (839,840):
            f = rows[n] = deepcopy(rows[n])
            d = f['p2']['decision']
            d['product']['constraints'].append(dict(id='other',kind='external_stop',stop=True,
                stop_s=None,reason='stop_requested',release='all_sources_cleared'))
            d['constraints']['stop'] = d['product']['ld']['stop'] = True
            d['trajectory']['behavior'] = 'stop'
        proof = audit(case,rows,trigger,permits)
        self.assertEqual(proof['on_release']['ld_stops'][0]['id'],'other')
        self.assertEqual(proof['released_ms'],42000)
        self.assertEqual(proof['motion_clear_ms'],42050)
        d['constraints']['stop'] = d['product']['ld']['stop'] = False
        with self.assertRaisesRegex(ValueError,'42000 ms'):
            audit(case,rows,trigger,permits)

    def test_previously_moving_is_not_zero_start_delay(self):
        case, rows, trigger, permits = self.source
        rows = rows.copy()
        f = rows[840] = deepcopy(rows[840])
        f['speed'] = f['p2']['input']['ego']['speed'] = .01
        report = audit(case,rows,trigger,permits)
        self.assertTrue(report['already_moving_at_release'])
        self.assertIsNone(report['actual_start_ms'])
        self.assertIsNone(report['start_delay_ms'])

    def test_reject_frame_mutations(self):
        case, source, trigger, permits = self.source
        for t, path, value in [
            (10000,'world.permits.visits.A.entry_candidates',[]),
            (10000,'p2.decision.product.ld.visits.0.arrived_ns',0),
            (22000,'world.events.0.actions.v8.completed_ms',22050),
            (37000,'world.results.0.error','not applied'),
            (37000,'objects.0.speed',0.),
            (41950,'p2.decision.product.constraints.0.stop_s',None),
            (41950,'p2.decision.product.ld.visits.0.granted',True),
            (42000,'world.events.0.actions.send.effective_ms',42000),
            (42000,'world.permits.sends.0.metadata.vehicle','Ego_002'),
            (42000,'world.permits.sends.0.seq',True),
            (42000,'world.permits.sends.0.raw.point.x',48.),
            (42000,'world.permits.sends.0.metadata.visit',2),
            (42000,'world.permits.sends.0.replay_seq',1),
            (42000,'p2.input.scene.signals.0.request','A/1/201'),
            (42000,'p2.input.scene.signals.0.header.expires_ms',42000),
            (42000,'p2.input.scene.signals',[]),
            (42000,'p2.decision.product.ld.visits.0.accepted_sequence',2),
            (42000,'p2.decision.product.ld.visits.0.accepted_instance','wrong'),
            (42000,'p2.decision.product.constraints.0.stop_s',20.),
            (42000,'p2.decision.constraints.stop_before_s',20.),
            (42050,'world.permits.replies.0.candidates',[1,2]),
            (42050,'world.permits.replies.0.observed_ms',42050),
            (42050,'p2.input.scene.permit_inbox.0.reason','delivered'),
            (42150,'control.source_ms',42050),
            (42200,'p2.decision.product.ld.visits.0.granted',False),
            (50000,'p2.decision.product.ld.visits.0.visit',12),
            (62200,'world.permits.visits.A.inside',True),
            (62200,'p2.decision.product.ld.events',[]),
            (70000,'p2.input.scene.signals',[{}]),
        ]:
            with self.subTest(t=t, field=path):
                rows = source.copy()
                item = rows[t//50] = deepcopy(rows[t//50])
                *keys, field = path.split('.')
                for key in keys:
                    item = item[int(key) if key.isdigit() else key]
                item[field] = value
                with self.assertRaisesRegex(ValueError,r'\d+ ms'):
                    audit(case,rows,trigger,permits)

    def test_no_crossing_on_reception_tick(self):
        case, rows, trigger, permits = self.source
        rows = rows.copy()
        f = rows[840] = deepcopy(rows[840])
        f['x'] = f['p2']['input']['ego']['pose']['x'] = 180.001
        f['world']['events'][0]['xy'][0] = f['x']
        with self.assertRaisesRegex(ValueError,'42000 ms.*越过'):
            audit(case,rows,trigger,permits)

    def test_raw_records_are_required_when_supplied(self):
        case, rows, trigger, permits = self.source
        for field in ('received','receipts','sends','pending','replies_pending','publications_pending'):
            raw = deepcopy(permits)
            raw[field] = None
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'42000 ms'):
                audit(case,rows,trigger,raw)
        broken = deepcopy(trigger)
        broken['receipts'][0]['status']='unconfirmed'
        with self.assertRaisesRegex(ValueError,'42000 ms'):
            audit(case,rows,broken,permits)
        with self.assertRaises(ValueError):
            audit(case,rows[:-1],trigger,permits)
        with self.assertRaises(ValueError):
            audit(dict(case,slot=2227),rows,trigger,permits)
