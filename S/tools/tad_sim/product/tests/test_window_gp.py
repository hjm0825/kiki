"""Synthetic counterexamples only. No desktop or recorded drive is opened."""
import base64
from copy import deepcopy
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import zlib

import view_messages as wire
from product import common_window, inspect_comparison
from product.window_gp import Routes

BUNDLE = 'b'*64
OLD, NEW = '1'*32, '2'*32


def run(p2=False, path=None):
    version = 'P2.0.0' if p2 else 'P1.0.0'
    m = dict(binding=dict(ego='Ego_001',planning=dict(identity=dict(version=version))),
             snapshot=dict(bundle_id=BUNDLE,p2_product=dict(case_id='S01-x')),
             p2_context=dict(ego='Ego_001',task=NEW,route=1,map=int(BUNDLE[:13],16)))
    return SimpleNamespace(run_id=NEW if p2 else OLD, manifest=m, path=path)


def cdr(points, ms=100, coord='map'):
    buf=bytearray()

    def number(fmt,n):
        buf.extend(b'\0'*(-len(buf)%struct.calcsize('<'+fmt)))
        buf.extend(struct.pack('<'+fmt,n))

    def header(t):
        number('i',t//1000)
        number('I',t%1000*10**6)
        frame=coord.encode()+b'\0'
        number('I',len(frame))
        buf.extend(frame)

    header(1000+ms)
    number('I',len(points))
    for x,y in points:
        header(0)
        for v in [x,y,0,0,0,0,1]:
            number('d',v)
    return base64.b64encode(zlib.compress(b'\0\1\0\0'+buf)).decode()


def p1(t=150, values=None):
    task=OLD+'/1'
    row=dict(source='S.monitor', type='nav_msgs/msg/Path', clock='raw_only', sequence=21, clock_origin_ms=1000,
             observed_sdk_ms=100, sdk_ms=None, ros_ns=None, cdr_zlib=cdr([(1.,2.),(2.,2.)]))
    if values is not None:
        row.update(values)
    return dict(sim_ms=t,sdk_ms=t,navigation=dict(active=True,task=task),
                outputs=dict(applied_task=task,attempt_sdk_ms=100,clock_origin_ms=1000),
                wire_status=dict(watched=[wire.GP],unsupported={},monitor_since_ms={wire.GP:None},last_sequence=t//5),
                wire={wire.GP:[row]} if values is not None else {})


def p2(m):
    ctx=m['p2_context']
    h=dict(context=ctx, source='gp', instance=NEW, sequence=1, stamp_ms=0, expires_ms=500, version=1)
    points=[dict(pose=dict(x=i,y=1,yaw=0),edge='a',s=i) for i in range(3)]
    route=dict(header=h,edges=['a'],goal=deepcopy(points[-1]['pose']),samples=points)
    summary=dict(digest='f'*32,distance_m=2)
    doc=dict(request=dict(request=dict(header=dict(h,source='nav')),now_ms=0),
             reply=dict(route=route, check=dict(ok=True),summary=summary,now_ms=0,permission=dict(context=ctx)))
    module=dict(input=1,instance=NEW,version='P2.0.0',state='planned',source_ms=0,output=summary)
    p=dict(case_id='S01-x',context=ctx,map=dict(id=BUNDLE),gp=dict(ok=True,route_rev=1,edges=['a']),
           product=dict(gp=module),decision=dict(permission=dict(context=ctx)))
    return deepcopy(doc), deepcopy(dict(p2=p,sim_ms=0,sdk_ms=0))


class GPObservation(unittest.TestCase):
    def test_no_early_fill_and_explicit_clear(self):
        source=Routes(run(),BUNDLE,False)
        self.assertIsNone(source.sample(p1(100))['gp'])
        self.assertEqual(source.sample(p1(values={}))['gp'],0)
        entry=source.routes[0]
        self.assertEqual((entry['source_ms'],entry['observed_ms'],entry['committed_ms']),(100,100,150))
        self.assertEqual(source.sample(p1(200))['gp'],0)
        clear=p1(250,dict(sequence=48,observed_sdk_ms=250,cdr_zlib=cdr([],250)))
        self.assertIn('空路线',source.sample(clear)['gp_issue'])
        self.assertIsNone(source.sample(p1(300))['gp'])
        self.assertEqual(len(source.routes),1)

    def test_wrong_envelope_clock_source_frame_and_degenerate_points(self):
        for override in [dict(source='S.rx'),dict(clock_origin_ms=0),dict(clock='sdk'),dict(sequence=True),
                         dict(observed_sdk_ms=200),dict(cdr_zlib=cdr([(0,0),(1,1)],150)),
                         dict(cdr_zlib=cdr([(0,0),(1,1)],100,'odom')),dict(cdr_zlib='invalid'),
                         dict(cdr_zlib=cdr([(1,1),(1,1)])),dict(cdr_zlib=cdr([(0,0),(float('nan'),1)]))]:
            with self.subTest(override=override):
                source=Routes(run(),BUNDLE,False)
                self.assertIsNone(source.sample(p1(values=override))['gp'])
                self.assertFalse(source.routes)

    def test_old_route_is_not_revived_after_missing_or_conflicting_delivery(self):
        for edit in [lambda f:f['wire_status'].update(watched=[]),
                     lambda f:f['wire_status'].update(unsupported={wire.GP:'unsupported'}),
                     lambda f:f['wire_status'].update(monitor_since_ms={wire.GP:200}),
                     lambda f:f['outputs'].update(attempt_sdk_ms=200),
                     lambda f:f['navigation'].update(active=False),
                     lambda f:f['navigation'].update(task=OLD+'/2'),
                     lambda f:f.update(wire=p1(200,dict(sequence=20,observed_sdk_ms=200))['wire'])]:
            source=Routes(run(),BUNDLE,False)
            self.assertEqual(source.sample(p1(values={}))['gp'],0)
            f=p1(200)
            edit(f)
            self.assertIsNone(source.sample(f)['gp'])
            self.assertIsNone(source.sample(p1(250))['gp'])

    def test_commit_before_the_window_is_retained_instead_of_using_lp(self):
        old=run()
        frames=[p1(150,{}),p1(200),p1(250)]
        for f in frames:
            f.update(x=4,y=8,yaw=0,speed=1,acceleration=0,clearance=5,plan_ms=100,
                     plan_valid=True,trajectory=[[99,99],[0,1]])
        old.frames=lambda fields: iter(frames)
        a,r=common_window._with_gp(old,200,2,False,BUNDLE)
        self.assertEqual([x['gp'] for x in a],[0,0])
        self.assertEqual(r[0]['points'],[[1.,2.],[2.,2.]])
        self.assertNotEqual(r[0]['points'],a[0]['plan']['points'])
        self.assertEqual(len(r),1)

    def test_missing_optional_channel_does_not_weaken_mandatory_frame_gate(self):
        old=run()
        def read(fields):
            if 'wire:'+wire.GP in fields:
                raise ValueError('150 ms 录制缺失')
            return iter([dict(p1(),x=0,y=1,yaw=1,speed=1,acceleration=1,clearance=5)])
        old.frames=read
        a,r=common_window._with_gp(old,150,1,False,BUNDLE)
        self.assertEqual((r,a[0]['gp']),([],None))
        self.assertIn('损坏',a[0]['gp_issue'])
        with self.assertRaises(ValueError):
            common_window._with_gp(old,150,2,False,BUNDLE)

    def test_independent_audit_detects_wrong_point_callback_or_premature_commit(self):
        old=run()
        f=p1(values={})
        reader=Routes(old,BUNDLE,False)
        sample=dict(reader.sample(f),ms=150)
        data=dict(gp_paths=dict(p1=reader.routes),proof=dict(comparison=dict(scene=dict(bundle=BUNDLE))),
                  samples=dict(p1=[sample]))
        audit=inspect_comparison._AuditGP(old,'p1',data)
        audit.observe(f)
        audit.check(0)
        for change in [dict(points=[[1.,2.],[2.,3.]]),dict(sequence=40),dict(committed_ms=100),
                       dict(sha256='b'*64),dict(run_id=NEW)]:
            before=reader.routes[0]
            reader.routes[0]=dict(before,**change)
            with self.assertRaises(ValueError):
                audit.check(0)
            reader.routes[0]=before
        sample.update(gp=None,gp_issue='未观测')
        with self.assertRaises(ValueError):
            audit.check(0)


class GPReceipt(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run=run(True,Path(tmp.name))
        self.doc,self.f=p2(self.run.manifest)

    def source(self,doc):
        (self.run.path/'route.json').write_text(json.dumps(doc))
        return Routes(self.run,BUNDLE,True)

    def test_bound_route_uses_full_geometry_and_current_receipt(self):
        reader=self.source(self.doc)
        self.assertEqual(reader.sample(self.f)['gp'],0)
        self.assertEqual(reader.routes[0]['points'],[[0,1],[1,1],[2,1]])
        f=dict(self.f,sim_ms=450,sdk_ms=450)
        self.assertEqual(reader.sample(f)['gp'],0)
        self.assertEqual(len(reader.routes),1)
        self.assertIn('有效期',reader.sample(dict(f,sim_ms=500,sdk_ms=500))['gp_issue'])

    def test_different_task_receipt_revision_bundle_or_context(self):
        reader=self.source(self.doc)
        self.assertEqual(reader.sample(self.f)['gp'],0)
        for edit in [lambda p:p['product']['gp'].update(input=True),
                     lambda p:p['product']['gp'].update(version='P2.1.0'),
                     lambda p:p['product']['gp'].update(instance=OLD),
                     lambda p:p['product']['gp'].update(output=dict(digest='x')),
                     lambda p:p['product']['gp'].update(source_ms=50),
                     lambda p:p['gp'].update(ok=False),lambda p:p['gp'].update(route_rev=2),
                     lambda p:p['map'].update(id='f'*64),lambda p:p.update(case_id='S04-y'),
                     lambda p:p['decision']['permission']['context'].update(map=123)]:
            f=deepcopy(self.f)
            edit(f['p2'])
            self.assertIsNone(reader.sample(f)['gp'])
            self.assertEqual(reader.sample(self.f)['gp'],0)

    def test_missing_or_malformed_route_has_no_geometry_fallback(self):
        self.assertIsNone(Routes(self.run,BUNDLE,True).sample(self.f)['gp'])
        for edit in [lambda d:d['reply']['route'].update(edges=['b']),
                     lambda d:d['reply']['route']['samples'][1].update(s=3),
                     lambda d:d['reply']['route']['samples'][-1]['pose'].update(x=3),
                     lambda d:d['reply']['route']['header'].update(sequence=True),
                     lambda d:d['request']['request']['header'].update(instance=OLD),
                     lambda d:d['reply']['summary'].update(distance_m=10),
                     lambda d:d['reply']['permission']['context'].update(task=OLD),
                     lambda d:d['reply']['check'].update(ok=False)]:
            doc=deepcopy(self.doc)
            edit(doc)
            reader=self.source(doc)
            self.assertIsNone(reader.sample(self.f)['gp'])
            self.assertFalse(reader.routes)

    def test_independent_audit_compares_all_p2_points(self):
        reader=self.source(self.doc)
        data=dict(samples=dict(p2=[dict(reader.sample(self.f),ms=0)]),gp_paths=dict(p2=reader.routes),
                  proof=dict(comparison=dict(scene=dict(bundle=BUNDLE))))
        audit=inspect_comparison._AuditGP(self.run,'p2',data)
        audit.observe(self.f)
        audit.check(0)
        reader.routes[0]['points'][1][0]=1.0001
        with self.assertRaises(ValueError):
            audit.check(0)
