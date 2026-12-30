"""Synthetic consumer fixtures only. These tests never start the simulator or a ROS runtime."""
from base64 import b64decode, b64encode
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from product import sensor_layers as layers

ROOT = Path(__file__).resolve().parents[5]
SIM = ROOT/'算法/P2/P2.0.0/adapters/simulation'
if SIM.is_dir() and str(SIM) not in sys.path:
    sys.path.insert(0, str(SIM))
if str(SIM.parents[1]/'tools') not in sys.path:
    sys.path.append(str(SIM.parents[1]/'tools'))

TASK = 'a'*32
CONTEXT = dict(task=TASK, ego='Ego_001', epoch=int(TASK[:13],16), scene=int('1'*13,16),
               map=int('2'*13,16), route=1, segment=1, stage=1, composition=1, vehicle=22)
GRID = dict(width=4,height=2,resolution=.5,origin_x=-1.,origin_y=-.5)
SENSOR = dict(grid=GRID,ttl_ms=500)
CASE = dict(case_id='s03', category='S03', clause='Q21.15', source='P2-Q28-R1', layer='扩展',
            condition=dict(cases=['S03-12'],params=dict(drop_frames=1)), slot=1750, step_ms=50,
            cid='cid', case_sha256='1'*64, bundle_id='2'*64, sensor=SENSOR,
            program=dict(formal_obstacle=dict(commands=dict(wall_drop=dict(target_id=11)))))
POSE = dict(x=150.,y=270.,yaw=.3)


def _header(source,t):
    return dict(context=CONTEXT, source=source, instance=TASK, sequence=t//50+1, stamp_ms=t,
                expires_ms=t+100, version=1)


def _row(t, *, empty=False):
    dropped = t == 100
    ids = [] if empty else ([23] if dropped else [11,23])
    event = 's03_wall_drop' if dropped else None
    objects, bound, tracks, receipts, wire_rows = [], [], [], [], []
    for i in ids:
        xyz = [150.15,270.+(.2 if i == 23 else -.2),.5]
        pose = dict(x=xyz[0],y=xyz[1],yaw=0.)
        dims = dict(length=.5,width=.1)
        objects.append(dict(id=i,**pose,**dims,height=1.,kind='static',speed=0.))
        bound.append(dict(id=str(i),pose=pose,**dims,dynamic=False,vx=0.,vy=0.,kind='static'))
        points = [[t+j*100,*xyz] for j in range(101)]
        tracks.append(dict(id=str(i),height=1.,points=points))
        receipts.append(dict(id=str(i),first_ms=t,last_ms=t+10000,count=101,centre=xyz))
        raw = b''.join(struct.pack('<4siII4sddd',b'\0\1\0\0',1+ms//1000,(ms%1000)*1000000,
                                   4,b'map\0',x,y,z) for ms,x,y,z in points)
        wire_rows.append(dict(id=str(i),yaw=0.,**dims,height=1.,count=101,
                              payload=b64encode(zlib.compress(raw)).decode(),cdr_sha256=sha256(raw).hexdigest()))
    capture = dict(ms=t, due_ms=t, expires_ms=t+500, ids=ids, missed=[11] if dropped else [])
    log = dict(state='empty' if empty else 'observed', source='S', sample_ms=t, delivered_ms=t,
               expires_ms=t+500, pose=POSE, sample_event=event, objects=objects, capture=capture)
    if dropped:
        log['override'] = dict(effective_ms=t)
    if t == 150:
        log['recovered_delivery_ms'] = t
    wire = dict(source='S.s03_static_predictions',format='geometry_msgs/msg/PointStamped.cdr-le.zlib.v1',
                frame='map',context=CONTEXT,case_sha256=CASE['case_sha256'],sensor_sha256=layers._digest(SENSOR),
                sequence=t//50+1,sample_ms=t,due_ms=t,delivered_ms=t,expires_ms=t+500,event=event,
                origin_ms=1000,tracks=wire_rows,encode_ns=10)
    header = _header('static_centres',t)
    obs = dict(complete=True,header=_header('perception',t),objects=bound)
    channel = dict(frame='map',header=header,tracks=tracks)
    scene = dict(static_centres=channel, tracks=[dict(id=str(i),kind='unknown',occluded=False,
                                                      visible_fragment=True) for i in ids])
    ld = dict(valid=True,source_ns=t*1000000,deadline_ns=(t+100)*1000000,
              static_centres=dict(header=header,tracks=receipts))
    planner = dict(input=dict(now_ms=t,observations=obs,scene=scene,receipt=None),context=CONTEXT,
                   case_id='s03',decision=dict(product=dict(ld=ld)))
    if t == 0:
        planner['decision'] = dict(permission=dict(phase='preparing',move=False,context=CONTEXT))
    frame = dict(sim_ms=t, **POSE, p2=planner, observation=log, s03_prediction=wire, s03_decode_ns=5)
    packet = dict(sample_ms=t,status='ok',gaps={},layers={},frame=frame)
    raster = b'\xff\0\0\0\0\0\0\0' if empty else b'\xff\0\x64\x64\0\0\0\0'
    raw = raster + b''.join(struct.pack('<ddd',.1,i/100,.5) for i in ids)
    meta = dict(source='S.adapter.observation.Sensor',format='grid-i8+xyz-f64le/zlib-1',token=TASK,
                epoch=CONTEXT['epoch'],slot=1750,case_sha256=CASE['case_sha256'],sensor_sha256=layers._digest(SENSOR),
                expected_ms=t,recorded_ms=max(t,100),sample_ms=t,due_ms=t,expires_ms=t+500,
                target_id=11,valid=True,sample_event=event,pose=POSE,ids=ids,grid=GRID,grid_bytes=8,
                xyz_count=len(ids),raw_sha256=sha256(raw).hexdigest(),payload=b64encode(zlib.compress(raw)).decode())
    return deepcopy(packet),deepcopy(meta)


class Inset(unittest.TestCase):
    def setUp(self):
        self.catalog = SimpleNamespace(freeze=dict(versions=dict(sources={}),inputs={}))
        self.calls = []
        self.frames = {}
        for t in range(0,250,50):
            self.frames[t],original = _row(t)
            if t == 50:
                previous = original
            if t == 100:
                self.frames[t]['frame']['observation']['s03_samples'] = [previous,original]
            if t == 150:
                self.frames[t]['frame']['observation']['s03_samples'] = [original]
        meta = dict(case_id='s03',slot=1750,ego='Ego_001')
        manifest = dict(request_id=TASK,step_ms=50,p2_context=CONTEXT,condition=CASE,snapshot=dict(p2_product=meta))
        self.run = SimpleNamespace(run_id=TASK,manifest=deepcopy(manifest),status='complete',at=self.read)
        self.trigger = dict(slot=1750,cid='cid',case_sha256=CASE['case_sha256'],trigger_ms=100)
        meta = patch.object(layers,'_metadata',return_value=self.trigger)
        meta.start()
        self.addCleanup(meta.stop)

    def read(self, t):
        self.calls.append(t)
        return self.frames[t]

    def view(self,t):
        packet = self.frames[t]
        original = deepcopy(packet['frame'])
        layers.attach(self.catalog,self.run,packet)
        self.assertEqual(original,packet['frame'])
        return packet['layers']['perception']

    def test_loss_backstep_and_later_record_are_separate(self):
        for t,n in ((150,2),(50,2),(100,1),(200,2),(50,2)):
            layer = self.view(t)
            self.assertEqual(layer['loss'],t==100)
            self.assertEqual(layer['recovery'],t==150)
            self.assertEqual(layer['prediction']['state'],'ok')
            self.assertEqual(len(layer['prediction']['centres']),n)
            if t == 200:
                self.assertEqual(layer['sensor'],dict(state='missing'))
            else:
                raw = layer['sensor']
                self.assertEqual(raw['state'],'ok')
                self.assertEqual(raw['grid']['spans'],[[0,1,-1],[2,4,100]])
                self.assertEqual(len(raw['cloud']),n)
                self.assertEqual(raw['sample_ms'],t)
                self.assertNotIn('target_id',raw)
                self.assertNotIn('recorded_ms',raw)
        self.assertEqual(self.calls,[100,100])

    def test_live_never_fetches_future_frame(self):
        self.run.status = 'recording'
        self.assertEqual(self.view(50)['sensor']['state'],'missing')
        for t in (100,150):
            self.assertEqual(self.view(t)['sensor']['state'],'ok')
        self.assertFalse(self.calls)

    def test_damaged_carrier_does_not_contribute(self):
        self.frames[100]['gaps'] = {'motion':'damaged'}
        proof = self.view(50)
        self.assertEqual(proof['sensor'],dict(state='invalid'))
        self.assertEqual(proof['prediction']['state'],'ok')
        self.frames[100]['gaps'] = {}
        self.frames[100]['frame']['observation']['s03_samples'].reverse()
        self.assertEqual(self.view(50)['sensor'],dict(state='invalid'))
        self.assertEqual(self.view(100)['sensor'],dict(state='invalid'))

    def test_empty_and_initial_handshake(self):
        packet,sample = _row(150,empty=True)
        packet['frame']['observation']['s03_samples'] = [sample]
        self.frames[150] = packet
        proof = self.view(150)
        self.assertEqual([proof['objects'],proof['sensor']['state'],proof['prediction']['state']],['empty']*3)
        self.assertEqual(proof['sensor']['cloud'],[])
        self.assertEqual(proof['prediction']['centres'],[])
        self.assertFalse(self.view(0)['prediction']['ld'])

    def test_frame_and_sensor_states(self):
        original = deepcopy(self.frames[150])
        for state in ('interrupted','pending','expired'):
            self.frames[150]['frame']['observation']['state'] = state
            self.assertEqual(self.view(150)['sensor'],dict(state=state))
        for keys,value in [(('p2','context','task'),'b'*32),(('sim_ms',),100),
                           (('p2','case_id'),'other'),(('observation','expires_ms'),150)]:
            self.frames[150] = deepcopy(original)
            row = self.frames[150]['frame']
            for key in keys[:-1]:
                row = row[key]
            row[keys[-1]] = value
            self.assertEqual(self.view(150)['state'],'invalid')

    def test_payload_and_provenance(self):
        row = self.frames[150]['frame']['observation']['s03_samples']
        untouched = deepcopy(row[0])
        encoded = b64decode(untouched['payload'])
        raw = zlib.decompress(encoded)
        variants = [dict(payload=b64encode(payload).decode()) for payload in
                    (encoded[:-1],encoded+b'data',zlib.compress(raw+b'!'),zlib.compress(raw[:-1]))]
        for data in (b'\x02'+raw[1:],raw[:8]+struct.pack('<d',float('inf'))+raw[16:]):
            variants.append(dict(payload=b64encode(zlib.compress(data)).decode(),raw_sha256=sha256(data).hexdigest()))
        for change in variants+[dict(valid=False),dict(payload='!'),dict(token='b'*32),dict(epoch=4),
                                dict(raw_sha256='0'*64),dict(sample_ms=100),dict(target_id=23),dict(slot=1753),
                                dict(ids=[11]),dict(sensor_sha256=''),dict(grid_bytes=9),dict(xyz_count=999999)]:
            with self.subTest(change=change):
                row[0] = dict(untouched,**change)
                proof = self.view(150)
                self.assertEqual(proof['sensor'],dict(state='invalid'))
                self.assertEqual(proof['prediction']['state'],'ok')

    def test_wire_input_receipt_or_schema_damage_is_local(self):
        original = deepcopy(self.frames[100])
        for key in ('payload','ld','wrong_version','input','partial_binding','missing','expiry','object'):
            with self.subTest(key=key):
                self.frames[100] = deepcopy(original)
                self.catalog.freeze['versions']['sources'] = {}
                frame = self.frames[100]['frame']
                if key == 'payload':
                    frame['s03_prediction']['tracks'][0]['payload'] = '!'
                if key == 'ld':
                    frame['p2']['decision']['product']['ld']['static_centres']['tracks'] = []
                if key == 'wrong_version':
                    frame['s03_prediction']['format'] = 'S.ros2.DetectedObjectArray.cdr-le.zlib.v2'
                if key == 'input':
                    frame['p2']['input']['scene']['static_centres']['tracks'][0]['points'].pop()
                if key == 'partial_binding':
                    self.catalog.freeze['versions']['sources']['adapters/simulation/p2_product/cases/wall_dds.py'] = ''
                if key == 'missing':
                    del frame['s03_prediction']
                if key == 'expiry':
                    frame['p2']['input']['observations']['header']['expires_ms'] = 100
                if key == 'object':
                    frame['p2']['input']['observations']['objects'][0]['id'] = '11'
                proof = self.view(100)
                self.assertEqual(proof['prediction'],dict(state='missing' if key=='missing' else 'invalid'))
                self.assertEqual(proof['sensor']['state'],'ok')

    def test_non_target_cases_unchanged(self):
        self.run.manifest['condition']['layer'] = '核心'
        layers.attach(self.catalog,self.run,self.frames[100])
        self.assertEqual(self.frames[100]['layers'],{})


if __name__ == '__main__':
    unittest.main()
