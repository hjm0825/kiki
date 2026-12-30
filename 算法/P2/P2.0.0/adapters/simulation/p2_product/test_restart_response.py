"""Offline tail fragments only. They cannot stand in for a checked window or a real run."""
import hashlib
import json
import struct
import unittest
from functools import lru_cache

from adapter.adapter_core import Pose2D
from p2_product.cases import compile_case
from p2_product.queue_actors import _visible
from p2_product.restart_response import response
from p2_product.scenarios import SPEC, STEP, context, header

_BODY, _SIZE = SPEC['envelope_m'], SPEC['dimensions']
_LEAD = (3 << 30)+1
_ID = str(_LEAD)
_X0 = 160.+_BODY['front']+5.+_SIZE['length_m']/2
_Y0 = 400.+(_BODY['left']-_BODY['right'])/2
_END = 90000
_CASE = lru_cache(maxsize=2)(compile_case)


def _wire(points):
    h = hashlib.sha256()
    for field in ('x','y','yaw','speed'):
        for pt in points:
            value = pt[field] if field == 'speed' else pt['pose'][field]
            h.update(struct.pack('<d',value))
    return h.hexdigest()


def _tail_row(i, t, ctx, allowed, xy):
    n = min(i, 40)
    distance = (n*(n-1)/80.+(i-n))*STEP/1000.
    actor = dict(id=_LEAD, x=_X0+distance, y=_Y0, yaw=0., speed=n/40., source_ms=t,
                 height=_SIZE['height_m'], width=_SIZE['width_m'], length=_SIZE['length_m'])
    x,y = xy(i,actor) if xy else (160.+i*.03,401. if i < 8 else 400.)
    pose = Pose2D(x,y,0.)
    v = .7 if i < 2 else .69
    seq = t//STEP+1
    seen, raw = _visible(pose, {_LEAD:actor})
    capture = dict(ms=t, due_ms=t, expires_ms=t+500, ids=[o['id'] for o in seen],
                   missed=[], offsets_m={}, false_ids=[])
    obs = dict(mode='ideal', seed=1, discarded=[], transitions=[], override=None, delivered_ms=t,
               sample_ms=t, expires_ms=t+500, sample_event=None, capture=capture, pose=vars(pose),
               objects=seen, source='S', state='observed' if seen else 'empty')
    packet = dict(header=header(ctx,'perception',t,seq), complete=True, objects=raw)
    limits = dict(header=header(ctx,'ld',t,seq), objects=[{k:v for k,v in o.items() if k!='kind'} for o in raw])
    ld = dict(valid=True, left=True, right=False, overtake=allowed, reverse=False,
              source_ns=t*1_000_000, deadline_ns=(t+100)*1_000_000)
    active = dict(status=dict(ok=True), stamp_ns=ld['source_ns'], observation=seq, cycle=seq,
                  trial=False, context=ctx, grant=2)
    composition = dict(active=active, published=True)
    reason = 'follow:'+_ID
    pts = [dict(speed=v, pose=vars(pose)), dict(speed=0.,pose=dict(x=x+.345,y=400.,yaw=0.))]
    tr = dict(points=pts, header=header(ctx,'lp',t,seq), behavior='follow', reason=reason, grant=2)
    lp = dict(target=_ID, intent='FOLLOW', reason=reason, safety='NORMAL', accepted=True,
              source_ns=ld['source_ns'], expires_ns=ld['deadline_ns'], observation_sequence=seq,
              headway=[dict(object=_ID, merging=False, lead_mps=actor['speed'])],
              status=2, diagnostics=['observed_velocity_model:'+_ID],
              timed=[[0.,v,0.,0.,1],[1.,0.,-.69,0.,1]],
              scores=[dict(id=reason+'/reference', selected=True, rejection='')])
    lp['pass'] = 'RETURNING_BEHIND'
    decision = dict(now_ms=t, constraints=limits, validation=dict(ok=True), trajectory=tr,
                    permission=dict(context=ctx, grant=2), product=dict(ld=ld,lp=lp,composition=composition))
    z = dict(wire_version=3, trajectory_layout='xy_yaw_speed_columns_f64', trajectory_points=2,
             trajectory_columns_sha256=_wire(pts), request_seq=seq, trajectory_sequence=seq,
             trajectory_stamp_ms=t, behavior='follow', trajectory_reason=reason)
    command = dict(throttle=0., steer=0., brake=.1, reason='tracking')
    control = dict(**command, diagnostics=z, receipt=dict(header=header(ctx,'c1',t,seq), grant=2, accepted=True))
    return dict(sim_ms=t, **vars(pose), speed=v, acceleration=-.2 if i == 2 else 0., objects=[actor],
                observation=obs, sensor_input=packet, control=dict(**command, source_ms=t-STEP,accepted=True),
                p2=dict(context=ctx, input=dict(observations=packet), decision=decision, control=control,
                        protection=[]))


def _fixture(slot=2278, ticks=40, xy=None):
    """Analytic fragments after the crossing. Only the first context is read before it."""
    c = _CASE(slot)
    ctx = context('9'*32,c,'6'*64)
    trigger = _END-ticks*STEP
    p = c['condition']['params']
    phase = dict(triggered=True, trigger_ms=trigger, phase=p['phase'], observed_ms=_END, leader=_ID,
                 first_line_crossing_ms=trigger, projections={p['phase']:dict(first_eligible_ms=trigger)},
                 ramp_samples=min(ticks,40), frames=_END//STEP+1, lead_restarted_ms=None,
                 lead_displaced_ms=None, lead_at_target_ms=None)
    for k,i in (('lead_restarted_ms',1), ('lead_displaced_ms',2), ('lead_at_target_ms',40)):
        if i <= ticks:
            phase[k] = trigger+i*STEP
    tail = [_tail_row(i, trigger+i*STEP, ctx, p['overtake'], xy) for i in range(ticks+1)]
    for a, b in zip(tail, tail[1:]):
        b['execution_receipt'] = a['p2']['control']['receipt'].copy()
    prefix = [dict(p2=dict(context=ctx))]+[None]*(trigger//STEP-1)
    return c, prefix+tail, phase, tail


def _lp(row):
    return row['p2']['decision']['product']['lp']


def _codes(report, key='missing'):
    return {issue['code'] for issue in report[key]}


class RestartResponse(unittest.TestCase):
    def test_partial_crossing_abort_has_separate_read_and_applied_times(self):
        case, frames, phase, tail = _fixture()
        result = response(case, frames, phase)
        json.dumps(result,allow_nan=False)
        self.assertFalse(result['complete'])
        self.assertEqual(result['violations'], [])
        self.assertEqual(_codes(result), {'comparison_unavailable'})
        self.assertEqual(result['return_side'], 'behind')
        self.assertEqual(result['returned_ms'], tail[8]['sim_ms'])
        self.assertIsNone(result['fully_out_ms'])
        self.assertIsNone(result['reentry_ms'])
        for key in ('lead_received_ms','review_ms','accepted_ms'):
            self.assertEqual(result[key], tail[1]['sim_ms'])
        self.assertEqual(result['applied_ms'], tail[2]['sim_ms'])
        self.assertEqual(result['deceleration_ms'], tail[2]['sim_ms'])
        self.assertFalse(result['already_decelerating'])
        self.assertEqual(result['observed_mps'], .025)
        self.assertTrue(result['prediction']['clear'])
        self.assertEqual(result['prediction']['projected_return']['side'], 'behind')

    def test_tail_keeps_only_observed_edges(self):
        for ticks in (0,1,2,39):
            with self.subTest(ticks=ticks):
                c, frames, p, tail = _fixture(ticks=ticks)
                r = response(c,frames,p)
                self.assertFalse(r['complete'])
                self.assertIn('incomplete_ramp',_codes(r))
                self.assertEqual(r['ramp_samples'],ticks)
                self.assertEqual(r['lead_restarted_ms'],p['lead_restarted_ms'])
                self.assertEqual(r['lead_displaced_ms'],p['lead_displaced_ms'])
                self.assertIsNone(r['lead_at_target_ms'])
                self.assertEqual(r['applied_ms'],tail[2]['sim_ms'] if ticks >= 2 else None)
                self.assertEqual(r['review_ms'],tail[1]['sim_ms'] if ticks >= 1 else None)

    def test_reject_untriggered_foreign_and_forged_edges(self):
        c, frames, p, tail = _fixture()
        for k,v in (('triggered',False),('triggered',1),('phase','other'),('leader','1'),
                    ('ramp_samples',39),('lead_restarted_ms',p['trigger_ms']),('observed_ms',89950)):
            with self.subTest(k=k), self.assertRaises(ValueError):
                response(c,frames,dict(p,**{k:v}))
        with self.assertRaises(ValueError):response(c,frames[:-1],p)
        with self.assertRaises(ValueError):response(dict(c,slot=2290),frames,p)
        with self.assertRaises(ValueError):response(_CASE(2290),frames,p)
        tail[1]['objects'][0]['speed'] = .1
        with self.assertRaises(ValueError):response(c,frames,p)

    def test_delayed_input_has_its_own_first_sample(self):
        c, frames, p, tail = _fixture()
        tail[1]['sensor_input']['objects'][0]['vx'] = .1
        r = response(c,frames,p)
        self.assertEqual(r['lead_received_ms'],tail[2]['sim_ms'])
        self.assertIn('late_or_missing_receipt',_codes(r))
        self.assertIn('broken_intake',_codes(r))

    def test_lp_commit_cannot_erase_ld_or_replace_a_new_observation(self):
        for mutation in ('old_seq','trial','stale_timer','other_target','missing_model'):
            with self.subTest(mutation=mutation):
                c,frames,p,tail = _fixture()
                lp = _lp(tail[1])
                if mutation == 'old_seq':lp['observation_sequence'] -= 1
                if mutation == 'trial':tail[1]['p2']['decision']['product']['composition']['active']['trial'] = True
                if mutation == 'stale_timer':lp['diagnostics'].append('standstill_ms:5000/5000')
                if mutation == 'other_target':lp['target'] = '3221225474'
                if mutation == 'missing_model':lp['diagnostics'] = []
                r = response(c,frames,p)
                self.assertEqual(r['lead_received_ms'],tail[1]['sim_ms'])
                self.assertEqual(r['review_ms'],tail[2]['sim_ms'])
                self.assertIn('late_or_missing_review',_codes(r))

    def test_c1_or_next_tick_mismatch_cannot_substitute_a_later_pair(self):
        for mutation in ('receipt','wire','steer','clock','readback'):
            with self.subTest(mutation=mutation):
                c,frames,p,tail = _fixture()
                ctl = tail[1]['p2']['control']
                if mutation == 'receipt':ctl['receipt']['accepted'] = False
                if mutation == 'wire':ctl['diagnostics']['trajectory_columns_sha256'] = '0'*64
                if mutation == 'steer':tail[2]['control']['steer'] = .1
                if mutation == 'clock':tail[2]['control']['source_ms'] += STEP
                if mutation == 'readback':tail[2]['execution_receipt']['accepted'] = False
                r = response(c,frames,p)
                self.assertIsNone(r['applied_ms'])
                self.assertIsNone(r['deceleration_ms'])
                self.assertIn('no_application',_codes(r))
                self.assertEqual(r['accepted_ms'] is None,mutation in ('receipt','wire'))

    def test_already_decelerating_is_not_a_new_onset(self):
        c,frames,p,tail = _fixture()
        tail[1]['acceleration'] = -.2
        r = response(c,frames,p)
        self.assertTrue(r['already_decelerating'])
        self.assertEqual(r['reduction_ms'],tail[2]['sim_ms'])
        self.assertIsNone(r['deceleration_ms'])

    def test_unsafe_merge_preserved_despite_no_command(self):
        def early(i,obj):
            return obj['x'], 402.5 if i < 3 else 402. if i == 3 else 400.
        c,frames,p,tail = _fixture(xy=early)
        del tail[1]['p2']['control']
        seen = []
        r = response(c,frames,p,on_violation=lambda code,ms:seen.append((code,ms)))
        self.assertIn('broken_chain',_codes(r))
        self.assertIn(('reentry_before_clear',tail[3]['sim_ms']),seen)
        self.assertIn(('return_before_clear',tail[4]['sim_ms']),seen)
        self.assertEqual(r['return_side'],'overlap')

    def test_interval_lower_bound_does_not_establish_impact(self):
        def edge(i,obj):
            x = obj['x']+obj['length']/2+_BODY['rear']+(.08 if i < 3 else .2)
            return x, 402.5 if i < 3 else 402. if i == 3 else 400.
        c,frames,p,tail = _fixture(xy=edge)
        r = response(c,frames,p)
        self.assertLess(r['reentry_lower_m'],.1)
        self.assertGreater(r['reentry_gap_m'],.1)
        self.assertIn('reentry_interval',_codes(r))
        self.assertFalse(r['violations'])
        self.assertEqual(r['return_side'],'ahead')

    def test_perm_denial_detects_observed_pass_without_plan_claim(self):
        def passed(i,obj):
            return obj['x']+4., 402.5 if i < 4 else 400.
        c,frames,p,tail = _fixture(2290,xy=passed)
        r = response(c,frames,p)
        self.assertEqual(_codes(r,'violations'),{'unauthorized_return_ahead'})

    def test_denial_reverse_and_risk_stay_distinct(self):
        c,frames,p,tail = _fixture(2290)
        _lp(tail[1])['intent'] = 'OVERTAKE'
        _lp(tail[2])['timed'][0][-1] = -1
        tail[3]['x'] = tail[2]['x']-1.
        _lp(tail[4])['pass'] = 'NO_RETURN'
        _lp(tail[5])['pass'] = 'ABANDONED'
        _lp(tail[6])['pass'] = 'COMPLETED'
        r = response(c,frames,p)
        self.assertEqual(r['risk_stop_ms'],tail[4]['sim_ms'])
        self.assertTrue({'risk_confirmation','abandoned_outside','premature_completion'} <= _codes(r))
        self.assertEqual(_codes(r,'violations'),{'unauthorized_overtake','reverse_motion','reverse_requested'})

    def test_prediction_uses_only_current_sensor_and_keeps_conflict_separate(self):
        c,frames,p,tail = _fixture()
        a = response(c,frames,p)['prediction']
        tail[12]['sensor_input']['objects'][0]['pose']['x'] += 10.
        self.assertEqual(response(c,frames,p)['prediction'],a)
        tr = tail[1]['p2']['decision']['trajectory']
        tr['points'][1]['pose']['x'] = _X0
        tail[1]['p2']['control']['diagnostics']['trajectory_columns_sha256'] = _wire(tr['points'])
        r = response(c,frames,p)
        self.assertIn('unconfirmed_sweep',_codes(r))
        self.assertFalse(r['prediction']['clear'])
        self.assertFalse(r['violations'])

    def test_stale_following_speed_or_timer_is_not_reassessment(self):
        c,frames,p,tail = _fixture()
        _lp(tail[1])['headway'][0]['lead_mps'] = 0.
        _lp(tail[3])['diagnostics'].append('standstill_ms:8000/5000')
        r = response(c,frames,p)
        self.assertEqual(r['lead_received_ms'],tail[1]['sim_ms'])
        self.assertEqual(r['review_ms'],tail[2]['sim_ms'])
        self.assertTrue({'headway_mismatch','late_or_missing_review','stale_wait'} <= _codes(r))

    def test_first_return_must_not_be_replaced_by_subsequent_pass(self):
        def twice(i,obj):
            if i < 8:return 160.+.03*i, 401. if i < 4 else 400.
            return obj['x']+4., 402.5 if i < 18 else 400.
        c,frames,p,tail = _fixture(xy=twice)
        r = response(c,frames,p)
        self.assertEqual(r['returned_ms'],tail[4]['sim_ms'])
        self.assertEqual(r['return_side'],'behind')
        self.assertIn('return_not_sustained',_codes(r))
        self.assertEqual(r['return_count'],2)
        c,frames,p,tail = _fixture(2290,xy=twice)
        r = response(c,frames,p)
        self.assertEqual(r['return_side'],'behind')
        self.assertEqual(r['return_count'],2)
        self.assertEqual(_codes(r,'violations'),{'unauthorized_return_ahead'})
        self.assertEqual(r['violations'][0]['ms'],tail[18]['sim_ms'])

    def test_return_side_does_not_supply_a_missing_decision(self):
        def passed(i,obj):
            return obj['x']+4., 402.5 if i < 4 else 400.
        c,frames,p,tail = _fixture(xy=passed)
        r = response(c,frames,p)
        self.assertEqual(r['return_side'],'ahead')
        self.assertIn('continuation_unconfirmed',_codes(r))
        c,frames,p,tail = _fixture()
        for f in tail:_lp(f)['pass'] = 'ABANDONED'
        r = response(c,frames,p)
        self.assertTrue({'abort_unconfirmed','abandoned_outside'} <= _codes(r))

    def test_missing_actuator_keeps_selected_path_observation(self):
        c,frames,p,tail = _fixture()
        del tail[1]['p2']['control']
        r = response(c,frames,p)
        self.assertIsNotNone(r['prediction'])
        self.assertIsNone(r['accepted_ms'])
        self.assertIsNone(r['applied_ms'])
        self.assertIn('broken_chain',_codes(r))

    def test_terminal_return_is_not_a_stable_return(self):
        c,frames,p,tail = _fixture(ticks=8)
        r = response(c,frames,p)
        self.assertEqual(r['returned_ms'],_END)
        self.assertTrue({'return_at_end','incomplete_ramp'} <= _codes(r))

    def test_partly_visible_target_is_not_a_full_vehicle_prediction(self):
        def clipped(i,obj):
            return obj['x']+5.,402.5
        c,frames,p,tail = _fixture(xy=clipped)
        r = response(c,frames,p)
        self.assertEqual(r['lead_received_ms'],tail[1]['sim_ms'])
        self.assertIs(r['prediction']['partial_track'],True)
        self.assertIn('partial_track',_codes(r))

    def test_lead_outside_sensor_cannot_be_claimed_from_world(self):
        def invisible(i,obj):
            return obj['x']+8.,402.5
        c,frames,p,tail = _fixture(xy=invisible)
        r = response(c,frames,p)
        self.assertIsNone(r['lead_received_ms'])
        self.assertIsNone(r['review_ms'])
        self.assertIsNone(r['accepted_ms'])
        self.assertIsNone(r['prediction'])
        self.assertIn('late_or_missing_receipt',_codes(r))
