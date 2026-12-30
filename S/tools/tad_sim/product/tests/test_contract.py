"""Unit fixtures exercise negative paths only. They are not acceptance recordings."""

import copy
import tempfile
from pathlib import Path
import unittest

from product import conditions, ledger
from product.channels import Collected, sample
from product.yard import drawing
from product.contract import Actions, current, request, response
from product.launch import render
from product.service import points_of, route_of

EGO = 'Ego_001'
RUN = 'b'*32


def command(action, **fields):
    return dict(request_id='a'*32, action=action, run_id=RUN, ego=EGO, at_ms=500, payload=fields)


def start(action='check', **fields):
    payload = dict(slot=123, rep=1, record=True,
                   config=dict(vehicle='T100', planning='P2.0.0', controller='C1.0.0'))
    payload.update(fields)
    return dict(command(action, **payload), run_id=None, at_ms=0)


def live(**fields):
    p = dict(context=dict(task=RUN, ego=EGO), product=fields)
    return dict(run=dict(run_id=RUN, status='recording'),
                packet=dict(sample_ms=500, frame=dict(sim_ms=500, p2=p)))


def reply(body, **fields):
    return dict(dict(request_id=body['request_id'], run_id=body['run_id'], action=body['action'],
                status='applied', source_ms=500, reason='单元测试'), **fields)


class Adapter:
    actions = ['check','start','pause','confirm','reset','freeze','reroute_accept']
    def __init__(self):
        self.calls = []

    def command(self, body):
        self.calls.append(body)
        return reply(body, ready=True, run_id=RUN if body['action']=='start' else body['run_id'])


class Inputs(unittest.TestCase):
    def test_required(self):
        for key in command('pause'):
            r = command('pause')
            del r[key]
            with self.assertRaises(ValueError):
                request(r)

    def test_reject_identifiers(self):
        for row in (dict(command('cancel'), ego='Ego_1'), dict(command('pause'), at_ms=True),
                    dict(command('pause'), run_id='1'), dict(command('pause'), request_id=123),
                    command('drive'), command('pause', steps=5)):
            with self.assertRaises(ValueError):
                request(row)

    def test_bounds(self):
        for change in (dict(slot=0), dict(slot=True), dict(slot=4027), dict(scene_id='S01-1234567812345678'),
                       dict(rep=4), dict(rep=0), dict(record='true'), dict(config={}), dict(goal=dict(x=1,y=2)),
                       dict(goal=dict(x=1,y=2,yaw=4)), dict(goal=dict(x=float('nan'),y=2,yaw=0))):
            with self.assertRaises(ValueError):
                request(start(**change))
        self.assertEqual(request(start(slot=4026,rep=3,goal=dict(x=0,y=0,yaw=0))), 'check')
        data = start(scene_id='S01-af65d6ebc7ecd2d3')
        del data['payload']['slot']
        self.assertEqual(request(data),'check')

    def test_recording_modes(self):
        for mode in ['auto','locked','off']:
            body=start(record=mode!='off')
            body['payload']['config']['recording']=mode
            self.assertEqual(request(body),'check')
            bad=copy.deepcopy(body)
            bad['payload']['record']=not body['payload']['record']
            with self.assertRaises(ValueError):
                request(bad)
            channel=Actions(Adapter(),True,lambda: {})
            if mode!='locked':
                with self.assertRaises(ValueError):
                    channel.call(body)
        body=start()
        body['payload']['config']['planning']='P1.0.0'
        with self.assertRaises(ValueError):
            request(body)

    def test_placement(self):
        request(command('place', x=-3, y=2, yaw=0, length=2, width=1))
        for field in (dict(y=float('inf')), dict(yaw=4), dict(length=0), dict(width=-1)):
            with self.assertRaises(ValueError):
                request(command('place', **dict(dict(x=0, y=2, yaw=0, length=2, width=1), **field)))

    def test_relative(self):
        data=dict(reference='boundary',longitudinal=5,lateral=0,yaw=0,length=2,width=1,height=1)
        request(command('place_relative', **data))
        for patch in (dict(reference='map'), dict(height=0), dict(x=8), dict(yaw=True)):
            with self.assertRaises(ValueError):
                request(command('place_relative', **dict(data,**patch)))

    def test_current_only(self):
        data=live()
        for row in (dict(command('pause'), at_ms=550), dict(command('cancel'), run_id='a'*32),
                    dict(command('pause'), ego='Ego_002')):
            with self.assertRaises(ValueError):
                current(row,data)
        data['packet']['frame']['sim_ms']=499
        with self.assertRaises(ValueError):
            current(command('pause'), data)

    def test_route(self):
        bound=dict(candidate_id='R2',revision=7)
        notice=dict(bound,state='pending',expires_ms=501,source_ms=500)
        ready=dict(frozen=False)
        with self.assertRaises(ValueError):
            current(command('reroute_reject',**bound),live(reroute=notice))
        current(command('reroute_reject', **bound),live(reroute=notice,operator_actions=['reroute_reject'],freeze=ready))
        current(command('reroute_accept',**bound),live(reroute=notice,operator_actions=['reroute_accept'],freeze=ready))
        for change in (dict(candidate_id='R3'),dict(revision=9),dict(expires_ms=500),dict(state='accepted'),dict(source_ms=450)):
            with self.assertRaises(ValueError):
                current(command('reroute_accept',**bound), live(reroute=dict(notice,**change),operator_actions=['reroute_accept'],freeze=ready))

    def test_fault(self):
        request(command('confirm',fault_id=RUN+'/3'))
        for grade,action,other in [(3,'confirm','reset'),(4,'reset','confirm')]:
            fault=dict(id='fault-1',level=grade,clearable=True,source_ms=500)
            ready=dict(frozen=False)
            with self.assertRaises(ValueError):
                current(command(action,fault_id='fault-1'),live(fault=fault))
            with self.assertRaises(ValueError):
                current(command(action,fault_id='fault-1'),live(fault=fault,operator_actions=[action],freeze=dict(frozen=True)))
            for missing in (None,{},dict(frozen=None)):
                with self.assertRaises(ValueError):
                    current(command(action,fault_id='fault-1'),live(fault=fault,operator_actions=[action],freeze=missing))
            current(command(action,fault_id='fault-1'),live(fault=fault,operator_actions=[action],freeze=ready))
            with self.assertRaises(ValueError):
                current(command(other,fault_id='fault-1'),live(fault=fault,operator_actions=[other],freeze=ready))
            with self.assertRaises(ValueError):
                current(command(action,fault_id='fault-2'),live(fault=fault,operator_actions=[action],freeze=ready))
            with self.assertRaises(ValueError):
                current(command(action,fault_id='fault-1'),live(fault=dict(fault,clearable=False),operator_actions=[action],freeze=ready))

    def test_world_freeze(self):
        for act in ['freeze','unfreeze','step']:
            payload={'steps':1} if act=='step' else {}
            current(command(act,**payload),live(freeze=dict(frozen=act!='freeze')))
            with self.assertRaises(ValueError):
                current(command(act,**payload),live())
        with self.assertRaises(ValueError):
            current(dict(command('step',steps=1),at_ms=499),live(freeze=dict(frozen=True)))

    def test_unbound_reply(self):
        body=command('pause')
        for delta in (dict(source_ms=None),dict(action='cancel'),dict(run_id='other'),dict(status='success'),
                      dict(reason=''),dict(request_id=None)):
            with self.assertRaises(ValueError):
                response(body,reply(body,**delta))

    def test_unavailable(self):
        for adapter,enabled in [(Adapter(),False),(object(),True)]:
            ch=Actions(adapter,enabled,live)
            with self.assertRaises(ValueError):
                ch.call(command('pause'))
            self.assertEqual(getattr(adapter,'calls',[]),[])

    def test_at_most_once(self):
        adapter=Adapter()
        ch=Actions(adapter,True,live)
        ch.call(command('pause'))
        with self.assertRaises(ValueError):
            ch.call(command('pause'))
        self.assertEqual(len(adapter.calls),1)

    def test_immutable_preflight(self):
        adapter=Adapter()
        ch=Actions(adapter,True,lambda: {})
        ch.call(start())
        with self.assertRaises(ValueError):
            ch.call(dict(start('start',slot=124),request_id='c'*32))
        with self.assertRaises(ValueError):
            ch.call(dict(start('start'),request_id='d'*32))
        self.assertEqual(len(adapter.calls),1)
        ch.call(dict(start(),request_id='e'*32))
        self.assertEqual(ch.call(dict(start('start'),request_id='f'*32))['run_id'],RUN)

    def test_no_implicit_preflight(self):
        adapter=Adapter()
        adapter.command=lambda body: reply(body,status='accepted',ready=True)
        ch=Actions(adapter,True,lambda: {})
        ch.call(start())
        with self.assertRaises(ValueError):
            ch.call(dict(start('start'),request_id='e'*32))


    def test_only_declared_actions(self):
        adapter=Adapter()
        adapter.actions=()
        with self.assertRaises(ValueError):
            Actions(adapter,True,live).call(command('pause'))
        self.assertFalse(adapter.calls)

    def test_no_parallel_start(self):
        adapter=Adapter()
        with self.assertRaises(ValueError):
            Actions(adapter,True,live).call(start())
        self.assertFalse(adapter.calls)

    def test_rerun_binding(self):
        adapter=Adapter()
        adapter.actions=['rerun']
        meta=dict(complete=True,ego=EGO)
        record=dict(snapshot=dict(p2_product=meta),run_id=RUN,ego=EGO,status='complete')
        adapter.rows=lambda **_: [(None,record),(None,record)]
        with self.assertRaises(ValueError):
            Actions(adapter,True,lambda: {}).call(command('rerun',baseline_id=RUN))
        adapter.rows=lambda **_: [(None,record)]
        meta['complete']=False
        with self.assertRaises(ValueError):
            Actions(adapter,True,lambda: {}).call(command('rerun',baseline_id=RUN))
        self.assertFalse(adapter.calls)


class Evidence(unittest.TestCase):
    def setUp(self):
        slot=conditions.resolve(dict(slot=4026,rep=3))['slot']
        self.meta=dict(complete=True, case_id=slot['id'], repeat=3, slot=4026, condition_hash=slot['cid'],
                       controller_version='C1.0.0', ego=EGO)
        self.report=dict(self.meta,run_id=RUN,verdict='失败')
        self.entry=dict(snapshot=dict(p2_product=self.meta,bundle_id='ABC'),ego=EGO,run_id=RUN,status='complete')

    def test_non_acceptance(self):
        observed=ledger.assessment([(self.report,self.entry)])[0]
        self.assertTrue(observed['engineering'])
        self.assertTrue(observed['complete'])
        self.assertEqual(observed['verdict'],'失败')
        self.assertFalse(observed['condition_issue'])
        self.assertNotIn('engineering',self.entry)
        self.assertNotIn('engineering',self.report)

    def test_missing_and_duplicate(self):
        for pairs in [[(self.report,None)],[(self.report,self.entry)]*2]:
            for row in ledger.assessment(pairs):
                self.assertFalse(row['complete'])
                self.assertEqual(row['verdict'],'缺证')
                self.assertEqual(row['original'],self.report)

    def test_inherited_condition_cannot_admit_a_supplement_as_an_original(self):
        meta=self.meta
        c=dict(case_id=meta['case_id'],cid=meta['condition_hash'],slot=meta['slot'],rep=3,
               layer='新增',supplement='test-version')
        data=dict(cases=[c],supplement=c['supplement'])
        class Catalog:
            freeze=data
            def rows(inner):
                return [(self.report,self.entry)]
        self.meta['layer']='新增'
        scoped=ledger.assessment(ledger.scoped_rows(Catalog()))[0]
        self.assertTrue(scoped['complete'])
        self.assertEqual((scoped['layer'],scoped['supplement']),('新增','test-version'))
        for mutated,key,val in ((self.meta,'layer','核心'),(c,'supplement','other'),
                                (data,'supplement',None),(c,'layer','扩展')):
            original=mutated[key]
            mutated[key]=val
            row=ledger.assessment(ledger.scoped_rows(Catalog()))[0]
            self.assertFalse(row['complete'])
            self.assertEqual(row['verdict'],'缺证')
            mutated[key]=original

    def test_missing_manifest_is_not_proof_of_interruption(self):
        import hashlib
        import json
        from types import SimpleNamespace
        row=dict(self.report,complete=False,verdict='无完整录制')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            planning=dict(build_sha256='version')
            freeze=dict(acceptance=True,versions=dict(planning=planning,control={}))
            def write(name,value):
                data=(value if isinstance(value,str) else json.dumps(value)).encode()
                (root/name).write_bytes(data)
                return hashlib.sha256(data).hexdigest()
            catalog=SimpleNamespace(state=root,freeze=freeze,header_hash=write('freeze.json',freeze))
            self.assertIs(ledger.interruption(catalog,row),row)
            order=dict(case_id=row['case_id'],slot=row['slot'],cid=row['condition_hash'],repeat=3,run_id=RUN)
            dispatch=write('dispatch.jsonl',order)
            original=dict(order,complete=False,passed=False,focus_ms=None,verdict='缺证',
                          reason='测试清单缺失',candidate='version')
            span=dict(start_ns=10,end_ns=20)
            report=dict(freeze_sha256=catalog.header_hash,dispatch_sha256=dispatch,
                        campaign=root.name,acceptance=True,source=freeze['versions'],runs=[original],
                        host=dict(intervals=[dict(span,run_id=RUN)]))
            directory=root/'sessions'/RUN
            directory.mkdir(parents=True)
            progress=('START '+repr(order)+'\nValueError: TAD Sim run 调度失败 · 仅反例'
                      '\nOSError: 正式录制写入失败 · 协调器结束时缺少 SDK 录制清单')
            evidence={'assessment.json':report,'active.json':dict(token=None),'progress.log':progress,
                      directory/'interval.json':span,
                      directory/'control-reset.json':dict(token=RUN,pid=1),
                      directory/'control-stop.json':dict(pid=1,steps=0,ros_requests=0,first_sdk_ms=None,last_sdk_ms=None),
                      directory/'dispatch-deadlines.json':dict(token=RUN,steps=[])}
            for file,value in evidence.items():
                write(file,value)
            shown=ledger.interruption(catalog,row)
            self.assertEqual((shown['verdict'],shown['status'],shown['complete']),('缺证','录制中断',False))
            for file,value in [('progress.log',progress.replace(RUN,'c'*32)),
                    ('progress.log',progress+'\nEND 4026 complete'),('active.json',dict(token=RUN)),
                    ('assessment.json',dict(report,dispatch_sha256='different')),
                    (directory/'control-stop.json',dict(evidence[directory/'control-stop.json'],steps=1)),
                    (directory/'interval.json',dict(span,end_ns=21)),
                    (directory/'dispatch-deadlines.json',dict(token='d'*32,steps=[]))]:
                with self.subTest(file=file):
                    write(file,value)
                    self.assertIs(ledger.interruption(catalog,row),row)
                    write(file,evidence[file])
            self.assertNotIn('interruption',ledger.interruption(catalog,dict(row,complete=True)))
            self.assertNotIn('interruption',ledger.interruption(catalog,dict(row,run_id=None)))

    def test_playlist_keeps_bound_time_or_drops_stale_reference(self):
        entry=dict(self.entry,first_ms=0,last_ms=100,report_focus={'at_ms':75})
        row=dict(self.report,at_ms=50)
        self.assertEqual(next(ledger.playlist([(row,entry)]))['report_focus']['at_ms'],50)
        for changes in ({'at_ms':True},{'at_ms':55},{'at_ms':150},{'repeat':1},
                        {'condition_hash':'stale'},{'complete':False}):
            changed=next(ledger.playlist([(dict(row,**changes),entry)]))
            self.assertNotIn('report_focus',changed)
        self.assertTrue(all('report_focus' not in r for r in ledger.playlist([(row,entry)]*2)))
        self.assertEqual(entry['report_focus'],{'at_ms':75})

    def test_only_live_engineering_recompute_can_supply_review_label(self):
        self.meta.update(acceptance=False)
        entry=dict(self.entry,first_ms=0,last_ms=100,review_result={'verdict':'符合'})
        row=dict(self.report,at_ms=50,recomputed=True,passed=False,verdict='工程实录 · 缺证',
                 evidence=dict(review=dict(mode='engineering-only')))
        valid=next(ledger.playlist([(row,entry)]))
        self.assertNotIn('report_result',valid)
        self.assertEqual(valid['review_result'],dict(valid['report_focus'],passed=False,verdict=row['verdict']))
        for change in ({'passed':True},{'complete':False},{'recomputed':1},{'at_ms':55},
                       {'receipt_issue':'unbound'},{'verdict':'符合'},{'evidence':{}}):
            self.assertNotIn('review_result',next(ledger.playlist([(dict(row,**change),entry)])))
        self.assertEqual(entry['review_result'],{'verdict':'符合'})

    def test_report_mismatch(self):
        for field in ledger.BINDINGS:
            row=ledger.assessment([(dict(self.report,**{field:'other'}),self.entry)])[0]
            self.assertFalse(row['complete'])
            self.assertEqual(row['verdict'],'缺证')

    def test_changed_conditions_still_replay(self):
        self.report['condition_hash']=self.meta['condition_hash']='changed'
        row=ledger.assessment([(self.report,self.entry)])[0]
        self.assertTrue(row['complete'])
        self.assertIn('不可比',row['verdict'])
        self.assertEqual(row['original']['verdict'],'失败')


class Observations(unittest.TestCase):
    def test_timelines(self):
        row = dict(t=500, values={'speed':0.6}, states=[None]*7, marks=[])
        current=sample(copy.deepcopy(row),dict(gp=dict(source_ms=300,state='A',elapsed_ms=0.01),
          control=dict(state='requested', source_ms=501),events=[dict(source_ms=500, state='pause', id=7)]))
        self.assertEqual(current['states'],['pause',None,None,'A',None,None,None])
        self.assertEqual(current['values'],{'speed':0.6, 'gp_ms':0.01})
        self.assertEqual(current['marks'][0]['event_id'],7)
        self.assertEqual(sample(copy.deepcopy(row),None),row)
        self.assertEqual(sample(copy.deepcopy(row),dict(events=[dict(source_ms=450,state='prior')])),row)

    def test_foreign_channel_receipt(self):
        from types import SimpleNamespace
        meta=dict(case_id='one',ego=EGO,version='P2.0.0')
        data=dict(instance=RUN,state='moving',version='P2.0.0',source_ms=200,elapsed_ms=.7)
        raw=dict(context=dict(task=RUN,ego=EGO),case_id='one',product=dict(ld=dict(data,instance='other'),
                 gp=dict(data,version='P1.0.0'), lp=data))
        row=dict(t=200,marks=[],states=[None]*7,values=dict(ld_ms=60,gp_ms=20))
        run=SimpleNamespace(manifest=dict(snapshot=dict(p2_product=meta)),run_id=RUN,
             _sample=lambda *a: (dict(sim_ms=200,p2=raw),{}))
        source=Collected(run)
        source._sample(None,200,None,None)
        result=sample(row,source.frames[200])
        self.assertEqual(result['values'],{'lp_ms':.7})
        self.assertEqual(result['states'][3:6],[None,None,'moving'])
        self.assertEqual(raw['product']['ld']['instance'],'other')

    def test_bad_coordinates(self):
        for pair in [[],[['1', 2]],[[1,float('inf')]],[[1]],[[True,2]]]:
            with self.assertRaises(ValueError):
                points_of(pair)
        self.assertEqual(points_of([[1,2,3]]),[[1,2]])

    def test_route_origin(self):
        gp=dict(ok=True,source_ms=501,points=[[0,1],[2,3]])
        self.assertIsNone(route_of(None,dict(gp=gp),500))
        self.assertIsNone(route_of(None,dict(gp=dict(gp,ok=False)),550))
        self.assertEqual(route_of(None,dict(gp=gp),550)['observed'],501)

    def test_q28_positions(self):
        data=conditions.index()['conditions']
        self.assertEqual(len(data),1342)
        self.assertEqual(sorted(i for c in data for i in c['slots']),list(range(1,4027)))
        slot=conditions.resolve(dict(slot=4026,rep=3))['slot']
        self.assertEqual(slot['id'],'S09-9e065b595c2841c2')
        self.assertEqual(conditions.resolve(dict(scene_id=slot['id'],rep=3))['slot'],slot)
        with self.assertRaises(ValueError):
            conditions.resolve(dict(slot=4026,rep=1))
        m=dict(case_id=slot['id'],repeat=3,condition_hash=slot['cid'],slot=4026)
        self.assertFalse(conditions.status(m))
        self.assertTrue(conditions.status(dict(m,repeat=2)))
        self.assertTrue(conditions.status(dict(m,condition_hash='mismatch')))

    def test_published_surface(self):
        ref=dict(id='R',width=dict(stations=[[0,4.5,1.5],[.5,3,1],[1,4.5,1.5]]),markings=['broken'])
        p=drawing(ref,dict(leftlanenum=1,rightlanenum=0),[[0,0],[10,0]])
        self.assertEqual(p['left'],[[0,4.5],[5,3],[10,4.5]])
        self.assertEqual(p['right'],[[0,-1.5],[5,-1],[10,-1.5]])
        self.assertEqual(p['marks'][0]['points'],[[0,1.5],[5,1],[10,1.5]])
        with self.assertRaises(ValueError):
            drawing(ref,dict(leftlanenum=1,rightlanenum=0),[[0,0],[0,0]])

    def test_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            for legacy in [False,True]:
                overlay=Path(tmp)/str(int(legacy))
                render(overlay,legacy)
                for path in overlay.glob('*.js'):
                    self.assertNotIn('p2_product' if legacy else 'p2_mvp',path.read_text())
                self.assertEqual('window.t100Engineering=(()=>' in (overlay/'p2.js').read_text(), not legacy)
                self.assertEqual('product-bind-modules' in (overlay/'modules.js').read_text(), not legacy)
                self.assertIn('t100Product.connect',(overlay/'entry.js').read_text())
                self.assertIn('t100ProductModel',(overlay/'p2.js').read_text())
                self.assertEqual('details.dataset.metricCount' in (overlay/'p2.js').read_text(), not legacy)
                self.assertEqual('模块原始回执:modules' in (overlay/'comparison.js').read_text(), not legacy)
                self.assertIn('Math.max(8,100-(performance.now()-started))',(overlay/'native-replay.js').read_text())


if __name__ == '__main__':
    unittest.main()
