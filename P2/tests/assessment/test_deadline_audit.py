"""In-memory records for the independent deadline verifier. No kernel timer or SDK."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID

from P2.tests.assessment.deadline_audit import _timer, verify


def encode(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


def digest(v):
    return sha256(encode(v)).hexdigest()


def timer(start, end, budget):
    return dict(arm_ns=start, arm_done_ns=start+10, deadline_ns=start+budget,
                read_before_ns=end-40, read_after_ns=end-30, read_status='would_block',
                disarm_before_ns=end-20, disarm_after_ns=end, remaining_ns=start+budget-end+10,
                expirations=None, timeout=False, reason='disarmed_with_remaining')


def inputs():
    names = {'control':'C1MVP_Control', 'planning':'P2MVP_Planning'}
    token, n, ready, resume = '1'*32, 10, 1_000_000_000, 2_000_000_000
    context = dict(task=token, ego='Ego_001')
    path = '/p2/simulation/v3/run_'+digest(context)[:32]+'/control'
    ids = dict(control=22, planning=23)
    meta = dict(case_id='M01', repeat=1)
    manifest = dict(run_id=token, request_id=token, status='complete', scheme_id=1, condition=meta,
                    p2_context=context, version=dict(id=names['planning']), control=dict(id=names['control']),
                    binding={r:dict(identity={'role':r}) for r in names}, snapshot=dict(p2_mvp=meta),
                    frame_count=n, step_ms=50, last_ms=(n-1)*50)
    run = SimpleNamespace(path=Path('/test/runs')/token, run_id=token, status='complete',
                          manifest=manifest, sdk_error=None)
    cfg = dict(coordinationMode=1, configs=[dict(name=k, execPeriod=50, stepTimeout=60000)
                                           for k in names.values()],
               scheme=dict(active=1, schemes=[dict(id=1, modules=[dict(name=k, priority=50)
                                                                   for k in names.values()])]))
    clock = dict(kind='CLOCK_MONOTONIC', namespace='time:[123]', resolution_ns=1, offset_ns=0)
    outer = dict(token=token, pid=1, clock=clock, coordinator_time_ns=clock['namespace'], coordinator_pid=3,
                 mode=1, period_ms=50, timeout_ms=60000, scheme='C1MVP_Control:50\nP2MVP_Planning:50',
                 config_sha256=digest(cfg), window=8, resumes=1, steps=[])
    members = {}
    docs = {'local_service.config':cfg, 'dispatch-deadlines.json':outer, 'sdk-members.json':members,
            'interval.json':dict(start_ns=ready-100, end_ns=resume+2_000_000_000),
            'resume.json':dict(token=token, before_resume_ns=resume),
            'service-ready.json':dict(token=token,pid=23,path=path,wire_version=3,ready=True,
                                      domain=156,start_ns=ready-50,end_ns=ready),
            'control-stop.json':dict(pid=22,steps=n,ros_requests=n,service_error=None,
                                     first_sdk_ms=0,last_sdk_ms=(n-1)*50)}
    counts = dict(meta, run_id=token, frames=n, setup_line=10, reset_line=57, status_line=113)
    for r, name in names.items():
        docs[r+'-deadlines.json'] = dict(token=token, role=r, pid=ids[r], clock=clock.copy(), steps=[])
        members[r] = dict(token=token, role=r, scheme_id=1, pid=ids[r], registration=name, identity={'role':r})
        counts[r] = dict(module='Ego_001-'+name, instance=str(UUID(int=ids[r])), step_count=n, time_out=0,
                         cumulative_steps=n+5, cumulative_time_out=1)
    frames, diagnostics = [], []
    for i in range(n):
        ms, seq, last = i*50, i+1, i==n-1
        t = resume + (i+1)*50_000_000
        rx = t+6_000_000
        pkt = dict(ec=900 if last else 0, stepMessage=dict(timestamp=ms),
                   moduleStatus=[dict(name=k, ec=int(last and r=='planning'), elapsedTime=j,
                                      feedback='', msg='完成' if last and j else '')
                                 for j, (r,k) in enumerate(names.items())])
        diagnostics.append(dict(source='coordinator', quality='recorded', gaps={}, sim_ms=float(ms),
                                sample_ms=float(ms), value=dict(packet=pkt, monotonic_ns=rx+1000)))
        item = dict(seq=seq, sdk_ms=ms, received_ns=rx, packet_sha256=digest(pkt))
        outer['steps'].append(item)
        for j, role in enumerate(names):
            start = t+j*1_000_000
            docs[role+'-deadlines.json']['steps'].append(dict(seq=seq, sdk_ms=ms, completed=True,
                timer=timer(start, start+100_000+j*1_000_000, 50_000_000)))
            arm = ready+1_000_000*i if i<8 else outer['steps'][i-8]['received_ns']+700
            item[role] = timer(arm+j*100, rx+500+j*100, 60_000_000_000)
        z = dict(request_seq=seq, service=path, controller_pid=22, wire_version=3, fault='',
                 origin='c1_simulation_adapter', ros_domain=156, processing_ns=200, round_trip_ns=500)
        header = dict(context=context, instance=token, source='c1', sequence=seq, stamp_ms=ms)
        ctrl = dict(receipt=dict(accepted=True, header=header), diagnostics=z)
        frames.append(dict(sim_ms=ms, sdk_ms=ms, p2=dict(context=context, control=ctrl),
                           resources=dict(wall_ns=t+1_500_000)))
    return run, frames, diagnostics, counts, docs


def review(run, frames, diag, counts, docs):
    def read(p):
        v = docs[p.name]
        return v if isinstance(v,bytes) else encode(v)
    with patch.object(Path, 'is_symlink', lambda p:False), patch.object(Path, 'is_file', lambda p:p.name in docs), \
         patch.object(Path, 'read_bytes', read):
        return verify(run, frames, diag, counts)


class DeadlineAudit(unittest.TestCase):
    def test_complete_independent_and_immutable(self):
        args = inputs()
        original = deepcopy(args)
        result = review(*args)
        self.assertEqual(args,original)
        self.assertEqual(result['flags'],{'control':[False]*10,'planning':[False]*10})
        self.assertEqual(result['summary']['sha256']['dispatch-deadlines.json'],
                         digest(args[-1]['dispatch-deadlines.json']))
        json.dumps(result, allow_nan=False)

    def test_kernel_and_clock_contradictions(self):
        for layer in ('inner','outer'):
            for error in [dict(remaining_ns=0),dict(remaining_ns=True),dict(timeout=0),dict(errno=5),
                          dict(expirations=1),dict(read_status='count',expirations=1,timeout=True),
                          dict(reason='expiry_race_unproven'),dict(read_after_ns=0),dict(deadline_ns=1),
                          dict(arm_done_ns=0),dict(disarm_after_ns=1),dict(timeout=None),dict(remaining_ns=2_000_000)]:
                with self.subTest(layer=layer,error=error):
                    args=inputs()
                    key, field = ('planning','timer') if layer=='inner' else ('dispatch','control')
                    args[-1][key+'-deadlines.json']['steps'][3][field].update(error)
                    with self.assertRaises(ValueError):
                        review(*args)

    def test_margin_requires_more_than_two_ms_even_with_consistent_kernel_receipt(self):
        budget, begin = 60_000_000_000, 50_000_000
        for margin in (1_999_999, 2_000_000, 2_000_001):
            row = timer(begin, begin+budget-margin+10, budget)
            self.assertEqual(row['remaining_ns'], margin)
            if margin <= 2_000_000:
                with self.assertRaises(ValueError):
                    _timer(row, budget)
            else:
                self.assertEqual(_timer(row, budget), margin)

    def test_cloned_window_or_stale_source_is_not_a_second_receipt(self):
        for case in ('cloned','source','last','line','arm','service-fault','zero-arm'):
            with self.subTest(case=case):
                args=inputs()
                first=args[-1]['dispatch-deadlines.json']['steps'][0]
                if case=='cloned': first['control']=deepcopy(first['planning'])
                if case=='source': args[2][0]['value']['monotonic_ns']=2_050_000_000
                if case=='last': args[-1]['control-deadlines.json']['steps'][-1]['completed']=False
                if case=='line': args[3]['reset_line']=args[3]['status_line']
                if case=='arm': first['control']=timer(2_000_000_000,first['received_ns']+50,60_000_000_000)
                if case=='service-fault': args[1][1]['p2']['control']['diagnostics']['fault']='late_response'
                if case=='zero-arm': first['control']['arm_done_ns']=first['control']['arm_ns']
                with self.assertRaises(ValueError):
                    review(*args)

    def test_dispatch_archive_and_rearm_order(self):
        for case in ('before-finish', 'last-finish', 'before-both-disarmed', 'rearm-reversed',
                     'rearm-at-archive', 'rearm-after-archive', 'overlap', 'finish-reversed'):
            with self.subTest(case=case):
                args = inputs()
                steps = args[-1]['dispatch-deadlines.json']['steps']
                first, future = steps[0], steps[8]
                rx = first['received_ns']
                archive = args[2][0]['value']
                if case == 'before-finish':
                    archive['monotonic_ns'] = rx + 550
                if case == 'last-finish':
                    args[2][-1]['value']['monotonic_ns'] = steps[-1]['planning']['disarm_after_ns']
                if case == 'overlap':
                    archive['monotonic_ns'] = steps[1]['received_ns'] + 1
                if case == 'finish-reversed':
                    first['control'] = timer(first['control']['arm_ns'], rx+650, 60_000_000_000)
                if case in ('before-both-disarmed', 'rearm-reversed'):
                    arm = rx + (550 if case == 'before-both-disarmed' else 850)
                    future['control'] = timer(arm, future['control']['disarm_after_ns'], 60_000_000_000)
                if case in ('rearm-at-archive', 'rearm-after-archive'):
                    arm = archive['monotonic_ns'] + (-10 if case == 'rearm-at-archive' else 10)
                    future['planning'] = timer(arm, future['planning']['disarm_after_ns'], 60_000_000_000)
                with self.assertRaisesRegex(ValueError, '归档时序冲突'):
                    review(*args)

    def test_window_edges_and_source_integrity(self):
        for case in ('early-reuse','late-arm','before-resume','receive-before-inner','wrong-hash',
                     'service-gap','count','missing-count','clock','pid','step-omitted','duplicate',
                     'missing-file','config','order','repeat','wrong-ns','step-ordinal','sdk-error','replay'):
            with self.subTest(case=case):
                r, f, d, c, docs=inputs()
                out=docs['dispatch-deadlines.json']
                steps=out['steps']
                inner=docs['planning-deadlines.json']
                if case=='early-reuse':
                    steps[8]['control']=timer(1_999_000_000,steps[8]['received_ns']+50,60_000_000_000)
                if case=='late-arm':
                    steps[9]['planning']=timer(2_451_000_000,steps[9]['received_ns']+50,60_000_000_000)
                if case=='before-resume':
                    steps[3]['control']=timer(2_000_000_100,steps[3]['received_ns']+50,60_000_000_000)
                if case=='receive-before-inner': steps[0]['received_ns']=2_051_000_000
                if case=='wrong-hash': d[1]['value']['packet']['ec']=7
                if case=='service-gap': f[3]['p2']['control']['receipt']['accepted']=False
                if case=='count': c['control']['time_out']=1
                if case=='missing-count': c=None
                if case=='clock': inner['clock']['offset_ns']=10
                if case=='pid': inner['pid']=22
                if case=='step-omitted': steps.pop()
                if case=='duplicate': docs['control-deadlines.json']=b'{"steps":[],"steps":[]}'
                if case=='missing-file': del docs['planning-deadlines.json']
                if case=='config':
                    docs['local_service.config']['configs'][1]['stepTimeout']=0
                    out['config_sha256']=digest(docs['local_service.config'])
                if case=='order': d.reverse()
                if case=='repeat': out['resumes']=2
                if case=='wrong-ns': out['coordinator_time_ns']='time:[2]'
                if case=='step-ordinal': inner['steps'][0]['seq']=True
                if case=='sdk-error': r.sdk_error='partial'
                if case=='replay': out['token']='2'*32
                with self.assertRaises(ValueError):
                    review(r,f,d,c,docs)

    def test_contradictory_native_status_with_fresh_packet_hash(self):
        for case in ('no-control','feedback-only','stop','ec','time','timeout','duplicate','order','stamp'):
            with self.subTest(case=case):
                args=inputs()
                pkt=args[2][-1]['value']['packet']
                mods=pkt['moduleStatus']
                if case=='no-control': mods.pop(0)
                if case=='feedback-only': mods[0]['feedback']='stop'
                if case=='stop': pkt['ec']=0
                if case=='ec': mods[1]['ec']=2
                if case=='time': mods[1]['elapsedTime']=51
                if case=='timeout': mods[0]['timeout']=True
                if case=='duplicate': mods.append(dict(mods[1],name='Ego_001-P2MVP_Planning'))
                if case=='order': mods.reverse()
                if case=='stamp': pkt['stepMessage']['timestamp']=0
                args[-1]['dispatch-deadlines.json']['steps'][-1]['packet_sha256']=digest(pkt)
                with self.assertRaises(ValueError):
                    review(*args)


if __name__ == '__main__':
    unittest.main()
