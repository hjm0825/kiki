"""Small offline DDS tests. Real Humble sockets and sensor, synthetic poses and LD receipts."""
from base64 import b64decode, b64encode
from copy import deepcopy
from hashlib import sha256
import json
import os
import socket
import time
from types import SimpleNamespace
import unittest
import zlib

from adapter.observation import Sensor
from ..deadline import StepDeadline
from ..scenarios import digest, header
from ..scene_io import build_scene
from ..test_verdict_traffic import audit, reasons
from . import wall_array as array, wall_dds, wall_prediction, wall_proof
from .test_narrow_review import wall
from .test_wall_prediction import HEADS


def fixture(slot, measured=None):
    from perception_fuse_msgs.msg import DetectedObjectArray
    from rclpy.serialization import deserialize_message
    case, rows, report = wall(slot)
    ctx = rows[0]['p2']['context']
    sensor = Sensor(case['sensor'])
    ch = wall_dds.Channel(case,ctx)
    timer = StepDeadline()
    samples, timings = [], []
    try:
        for row in rows:
            ms = row['sim_ms']
            for result in row['world']['results']:
                if result['command']['op']=='perception':
                    if sensor.apply(ms,result['event'],result['command']):
                        raise AssertionError('fixture command rejected')
            sample, delivery = sensor.step(ms,SimpleNamespace(**row),row['objects'])
            samples.append(sample)
            p = row['p2']
            obs = p['input']['observations']
            scene = build_scene(case,ctx,ms,obs,row,row['world'],None)
            timer.arm()
            try:
                wire = row['s03_prediction'] = ch.publish(ms,sample,delivery,timer.active_deadline_ns)
                wall_prediction.dispatch(scene,case,ctx,ms,row,sample,obs)
                stamp=time.monotonic_ns()
            finally:
                observation = timer.finish()
            if observation['timeout'] is not False:
                raise AssertionError(observation)
            if measured is not None:
                row['sdk_ms']=ms
                row['resources']=dict(wall_ns=stamp)
                measured.append(dict(seq=len(measured)+1,sdk_ms=ms,completed=True,timer=observation))
            timings.append(observation['read_before_ns']-observation['arm_ns'])
            p['input'].update(now_ms=ms,scene=scene)
            raw = zlib.decompress(b64decode(wire['payload']))
            msg = deserialize_message(raw,DetectedObjectArray)
            channel = scene['static_centres']
            if len(msg.objects)!=len(channel['tracks']):
                raise AssertionError('visible set')
            receipts = []
            for det, track in zip(msg.objects,channel['tracks']):
                points = [[(pt.header.stamp.sec-1)*1000+pt.header.stamp.nanosec//1_000_000,
                           pt.point.x,pt.point.y,pt.point.z] for pt in det.predicted_trajectory]
                if (points!=track['points'] or det.label!='static' or str(det.id)!=track['id'] or
                        det.header!=msg.header or len(points)!=101):
                    raise AssertionError('independent generated decoder disagrees')
                receipts.append(dict(id=str(det.id),count=len(points),first_ms=points[0][0],
                                     last_ms=points[-1][0],centre=points[0][1:]))
            if ms == 0:
                p['input']['receipt'] = None
                p['decision']['product'].pop('ld')
                p['decision']['permission'].update(phase='preparing',move=False)
            else:
                p['decision']['product']['ld'].update(
                    static_centres=dict(header=header(ctx,'static_centres',ms,ms//50+1),tracks=receipts),
                    deadline_ns=(ms+100)*1_000_000)
    finally:
        timer.close()
        life = ch.close()
    print('DDS-FIXTURE',json.dumps(dict(slot=slot,min_ns=min(timings),max_ns=max(timings),
          count=len(rows),life=life),sort_keys=True),flush=True)
    return case, json.loads(json.dumps(rows)), report, samples, life


@unittest.skipUnless(os.getenv('P2_DDS_TEST')=='1','requires the dedicated unshare DDS test')
class RealDDS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if (socket.if_nameindex()!=[(1,'lo')] or os.getpid()<=1 or os.environ['ROS_DOMAIN_ID']!='156'
                or os.environ['ROS_LOCALHOST_ONLY']!='1'):
            raise RuntimeError('private network and parent required')
        cls.timers=[]
        cls.fixture = fixture(1750,cls.timers)

    def test_nine_sensor_windows_two_processes_and_exact_restore(self):
        for slot in HEADS:
            with self.subTest(slot=slot):
                case, rows, report, samples, life = self.fixture if slot==1750 else fixture(slot)
                self.assertEqual(life['exit_code'],0)
                self.assertEqual(life['stop']['stopped'],len(rows))
                self.assertNotEqual(life['binding']['publisher']['pid'],os.getpid())
                result=audit(case,rows,report)
                info=result['events']['s03_readback']
                self.assertEqual(info.get('prediction_transport'),array.CHANNEL,reasons(result))
                self.assertEqual(info['prediction_ld_frames'],len(rows)-1)
                self.assertEqual(info['dds_binding_sha256'],digest(life['binding']))
                n=case['condition']['params']['drop_frames']
                self.assertEqual([len(x['ids']) for x in info['prediction_window']],[2]+[1]*n+[2])

    def test_sdk_timer_file_and_publisher_lifecycle(self):
        """Exercise the persisted SDK wrapper, not just individual samples."""
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from ..candidate import ROOT, sha
        from ..deadline import clock_identity
        case, rows, _, _, life = self.fixture
        binding = life['binding']
        ticks = binding['subscriber']['start_ticks']
        ctx = rows[0]['p2']['context']
        task = ctx['task']
        pid = os.getpid()
        runtime = f'{task}/{pid}/{ticks}'
        members = dict(planning=dict(pid=pid,token=task,runtime_instance=runtime),
                       control=dict(pid=-1))
        interval = dict(start_ns=life['start_ns'],end_ns=life['exited_ns'])
        resume = dict(before_resume_ns=life['ready_ns'])
        execution = dict(steps=len(rows),wall_dds=life)
        data = dict(token=task,pid=pid,role='planning',clock=clock_identity(),steps=self.timers)
        msg = ROOT/'adapters/perception_fuse_msgs/msg'
        src = [*msg.glob('*.msg'),*(Path(__file__).parent/(k+'.py')
                                      for k in ('wall_dds','wall_array','wall_proof'))]
        freeze = dict(versions=dict(sources={str(p.relative_to(ROOT)):sha(p) for p in src}),
                      inputs={'S/tools/tad_sim/s03_dds.py':'test fixture'})
        with TemporaryDirectory() as folder:
            path=Path(folder)
            run=SimpleNamespace(path=path,run_id=task,manifest=dict(condition=case,p2_context=ctx))
            (path/'sdk-execution.json').write_text(json.dumps(execution))
            def verify(steps):
                (path/'planning-deadlines.json').write_text(json.dumps(dict(data,steps=steps)))
                return wall_proof.proof(freeze,run,rows,path,members,interval,resume)['wall_dds']
            self.assertEqual(verify(self.timers)['steps'],len(rows))
            for change in (dict(seq=0),dict(completed=False),dict(sdk_ms=1),
                           dict(timer=dict(self.timers[0]['timer'],deadline_ns=1))):
                invalid=deepcopy(self.timers)
                invalid[0].update(change)
                with self.assertRaises(ValueError):
                    verify(invalid)
            with self.assertRaises(ValueError):
                verify(self.timers[:-1])

    def test_publication_metadata_and_receipts(self):
        case, rows, report, samples, life = self.fixture
        for mutate in (
            lambda w:w['binding'].update(topic='other'),
            lambda w:w['proof'].update(sequence=3),
            lambda w:w['proof'].update(expires_ms=50),
            lambda w:w['proof'].update(cdr_sha256='0'*64),
            lambda w:w.update(received_ns=w['submitted_ns']+50_000_000),
            lambda w:w['binding']['graph']['subscriber'].update(gid='0'*48),
            lambda w:w.update(format='geometry_msgs/msg/PointStamped.cdr-le.zlib.v1'),
            lambda w:w.update(payload=b64encode(b64decode(w['payload'])+b'tail').decode()),
            lambda w:w.update(payload=b64encode(zlib.compress(b'x'*400000)).decode())):
            wire=deepcopy(rows[1]['s03_prediction'])
            mutate(wire)
            with self.assertRaises(ValueError):
                array.receive(case,rows[1]['p2']['context'],50,wire,samples[1])
        broken=deepcopy(rows)
        broken[2]['p2']['decision']['product']['ld'].pop('static_centres')
        self.assertNotIn('prediction_window',audit(case,broken,report)['events']['s03_readback'])
        invalid = dict(inputs={'S/tools/tad_sim/s03_dds.py':'x'},versions=dict(sources={}))
        with self.assertRaises(ValueError):
            wall_proof.required(invalid,case)

    def test_forged_inner_fields_rejected_even_with_recomputed_digest(self):
        from perception_fuse_msgs.msg import DetectedObjectArray
        from rclpy.serialization import deserialize_message, serialize_message
        case,rows,_,samples,_=self.fixture
        for mutate in (
            lambda d:setattr(d,'label','vehicle'),
            lambda d:setattr(d,'id',d.id+1),
            lambda d:setattr(d.header,'frame_id','odom'),
            lambda d:setattr(d.dimensions,'x',d.dimensions.x+.01),
            lambda d:setattr(d.velocity.linear,'x',.2),
            lambda d:setattr(d,'pose_reliable',False),
            lambda d:d.user_defined_info.append('truth'),
            lambda d:d.predicted_trajectory.pop(),
            lambda d:setattr(d.predicted_trajectory[61].point,'x',.1),
            lambda d:setattr(d.predicted_trajectory[22].header.stamp,'sec',-1)):
            wire=deepcopy(rows[1]['s03_prediction'])
            old=zlib.decompress(b64decode(wire['payload']))
            msg=deserialize_message(old,DetectedObjectArray)
            mutate(msg.objects[0])
            raw=serialize_message(msg)
            wire['proof'].update(bytes=len(raw),cdr_sha256=sha256(raw).hexdigest())
            wire['payload']=b64encode(zlib.compress(raw)).decode()
            with self.assertRaises(ValueError):
                array.receive(case,rows[1]['p2']['context'],50,wire,samples[1])

    def test_no_private_fallback_when_publisher_disappears(self):
        case,rows,_,samples,_=self.fixture
        ch=wall_dds.Channel(case,rows[0]['p2']['context'])
        try:
            ch.transport.send(ch.sock,dict(stop=0,binding_sha256=ch.fingerprint))
            self.assertEqual(ch.transport.receive(ch.sock)['stopped'],0)
            self.assertEqual(ch.child.wait(timeout=3.),0)
            with self.assertRaisesRegex(ValueError,'退出'):
                ch.publish(0,samples[0],rows[0]['observation'],10**17)
        finally:
            with self.assertRaisesRegex(ValueError,'退出'):
                ch.close()
        self.assertTrue(ch.closed)

    def test_delivery_whitelist_and_duplicate_endpoint(self):
        from perception_fuse_msgs.msg import DetectedObjectArray
        case,rows,_,samples,_=self.fixture
        ch=wall_dds.Channel(case,rows[0]['p2']['context'])
        try:
            bad=deepcopy(samples[0])
            bad.objects=[{'id':123,'truth':True}]
            delivery=dict(rows[0]['observation'],objects=bad.objects,state='observed',
                          capture=dict(ids=[123]))
            with self.assertRaisesRegex(ValueError,'额外字段'):
                ch.publish(0,bad,delivery,10**17)
            with self.assertRaisesRegex(ValueError,'计时窗口'):
                ch.publish(0,samples[0],rows[0]['observation'],1)
            extra=ch.node.create_publisher(DetectedObjectArray,array.TOPIC,2)
            try:
                with self.assertRaisesRegex(ValueError,'additional publisher'):
                    ch.publish(0,samples[0],rows[0]['observation'],10**17)
            finally:
                ch.node.destroy_publisher(extra)
        finally:
            self.assertEqual(ch.close()['stop']['stopped'],0)

    def test_host_namespace_is_unique_and_must_match_start_ticks(self):
        binding=self.fixture[4]['binding']
        item=dict(parent=61,start_ticks=binding['publisher']['start_ticks'],
                  parent_start_ticks=binding['subscriber']['start_ticks'])
        record=dict(processes=dict(s03_dds_pub=1),wall_publishers={'62':item},monotonic_ns=100)
        self.assertEqual(wall_proof.presence(binding,[record]),{100})
        for extra in (dict(record,wall_publishers={'63':item}),
                      dict(record,processes=dict(s03_dds_pub=2)),
                      dict(record,wall_publishers={'62':dict(item,parent_start_ticks=0)})):
            with self.assertRaises(ValueError):
                wall_proof.presence(binding,[record,extra])
