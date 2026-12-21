"""Independent rendering regressions using only disposable v2 blocks."""
import base64
import struct
import zlib
from types import SimpleNamespace

from history import RunArchive, read_run
from test_history import frame, manifest
from view_messages import GP, SPARSE, archived, latest, project


def row(topic, observed=250):
    # A real empty map is a valid sparse publication, even when S has no delivery.
    blob = bytearray(b'\0\1\0\0')

    def pack(code,*values):
        align = struct.calcsize('<'+code[0])
        blob.extend(bytes((4-len(blob))%align))
        blob.extend(struct.pack('<'+code,*values))

    def text(s):
        pack('I',len(s)+1)
        blob.extend(s.encode()+b'\0')

    if topic==SPARSE:
        name = 'ld_local_decision_output_msgs/msg/ObstacleMapContextMsg'
        pack('Qd',0,1.2)
        text('map')
        text('occupancy_grid')
        text('map')
        pack('dddd',5.,3.,0.,.05)
        pack('iiIII',600,400,0,0,0)
        pack('dd',0.,0.)
        pack('B',1)
        text('')
    else:
        name = 'nav_msgs/msg/Path'
        pack('iI',1,200000000)
        text('map')
        pack('I',2)
        for x in (1.,2.):
            pack('iI',0,0)
            text('map')
            pack('ddddddd',x,0.,0.,0.,0.,0.,1.)
    return dict(source='S.monitor',type=name,observed_sdk_ms=observed,clock_origin_ms=1000,
                cdr_zlib=base64.b64encode(zlib.compress(blob)).decode())


def test_offset_and_expiry_are_per_source(tmp_path):
    a = RunArchive(tmp_path,manifest())
    live = {}
    expected = []
    for i,state in enumerate(('pending','empty','between_samples','interrupted','pending','pending')):
        t = i*100
        obs = dict(state=state)
        if state=='empty':
            obs.update(sample_ms=200,delivered_ms=250,expires_ms=300,pose=dict(x=0,y=0,yaw=0))
        f = dict(frame(t),sdk_ms=t+150,observation=obs,navigation=dict(task=1 if i<4 else 2))
        if i==1:
            f['wire'] = {k:[row(k)] for k in (GP,SPARSE)}
        a.append(f)
        live = latest(live,f)
        expected.append(live)
    a.finish({})
    run = read_run(tmp_path,a.run_id)
    for i in (5,2,0,1,3,4):
        packet = run.at(i*100)
        inputs = archived(run,packet)
        assert inputs==expected[i]
        for timeout in (.1,0):
            m = dict(run.manifest,binding=dict(planning=dict(values={
                'local_decision_node/input_timeout.obstacle_map':timeout})))
            packet['native'] = {}
            project(packet,m,SimpleNamespace(points=lambda pts:pts),run)
            layers = packet['layers']
            assert bool(packet['native']['gp'])==(1<=i<4)
            if 1<=i<3:
                assert layers['sample']==50 and layers['delivered']==100
                assert layers['expired']==(i==2)
            else:
                assert 'sample' not in layers
            if i:
                assert layers['sparse']['sample']==50 and layers['sparse']['observed']==100
                assert layers['sparse']['expired']==bool(timeout and i>2)
                assert layers['sparse']['cells']==[]
            else:
                assert 'sparse' not in layers
