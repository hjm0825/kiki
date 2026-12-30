"""Offline fixtures only. LD replies below are explicitly synthetic audit inputs.

Run the ROS case with Humble sourced. Only generated in-memory message support
is loaded. C++ consumption is exercised separately by core/ld/test_rules.cpp.
"""
from base64 import b64decode, b64encode
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
import json
from types import SimpleNamespace
import unittest
import zlib

from adapter.observation import Sensor
from ..scenarios import context, header
from ..scene_io import build_scene
from ..test_verdict_traffic import audit, reasons
from . import compile_case
from .test_narrow_review import wall
from . import wall_prediction as channel


HEADS = tuple(x for x in range(1750,1778,3) if x != 1762)


class Scope(unittest.TestCase):
    def test_only_nine_extension_conditions(self):
        for slot in HEADS:
            for rep in range(3):
                case = compile_case(slot+rep)
                self.assertTrue(channel.enabled(case))
                self.assertFalse(channel.enabled(dict(case,source='S-Q28-R1')))
                self.assertFalse(channel.enabled(dict(case,supplement='extra')))
        for slot in (1747,1762,1763,1764,1780):
            case=compile_case(slot)
            self.assertFalse(channel.enabled(case))
            self.assertIsNone(channel.source(case,{}))


def fixture(slot):
    """Real S sensor+publisher and P2 decoder, a synthetic C++ receipt for verifier tests only."""
    from geometry_msgs.msg import PointStamped
    from rclpy.serialization import deserialize_message
    c,rows,report=wall(slot)
    ctx=context('b'*32,c,'a'*64)
    sensor=Sensor(c['sensor'])
    pub=channel.source(c,ctx)
    samples=[]
    for row in rows:
        ms=row['sim_ms']
        for result in row['world']['results']:
            if result['command']['op']=='perception':
                if sensor.apply(ms,result['event'],result['command']):
                    raise AssertionError('fixture command rejected')
        sample,log=sensor.step(ms,SimpleNamespace(**row),row['objects'])
        wire=row['s03_prediction']=pub.publish(ms,sample,log)
        samples.append((sample,log))
        p=row['p2']
        observed=p['input']['observations']
        scene=build_scene(c,ctx,ms,observed,row,row['world'],None)
        channel.dispatch(scene,c,ctx,ms,row,sample,observed)
        p['input'].update(now_ms=ms,scene=scene)
        if ms==0:
            p['input']['receipt']=None
            p['decision']['product'].pop('ld')
            p['decision']['permission'].update(phase='preparing',move=False)
            continue
        checked=[]
        for record,track in zip(wire['tracks'],scene['static_centres']['tracks']):
            raw=zlib.decompress(b64decode(record['payload']))
            decoded=[]
            for offset in range(0,len(raw),44):
                msg=deserialize_message(raw[offset:offset+44],PointStamped)
                if msg.header.frame_id!='map':
                    raise AssertionError('wrong coordinate frame')
                time=(msg.header.stamp.sec-1)*1000+msg.header.stamp.nanosec//1_000_000
                decoded.append([time,msg.point.x,msg.point.y,msg.point.z])
            if decoded!=track['points'] or len(decoded)!=101:
                raise AssertionError('generated ROS decoder disagrees with the private receiver')
            checked.append(dict(id=record['id'],count=len(decoded),first_ms=decoded[0][0],
                                last_ms=decoded[-1][0],centre=decoded[0][1:]))
        simulated_ld=dict(header=header(ctx,'static_centres',ms,ms//50+1),tracks=checked)
        p['decision']['product']['ld'].update(static_centres=simulated_ld,deadline_ns=(ms+100)*1_000_000)
    return c,json.loads(json.dumps(rows)),report,samples,pub


@unittest.skipUnless(find_spec('geometry_msgs') and find_spec('rclpy'), 'source ROS 2 Humble for actual CDR')
class ActualCDR(unittest.TestCase):
    def test_all_windows_real_serialization_and_independent_decoder(self):
        for slot in HEADS:
            with self.subTest(slot=slot):
                c,rows,report,samples,_=fixture(slot)
                n=c['condition']['params']['drop_frames']
                issue=audit(c,rows,report)
                info=issue['events']['s03_readback']
                self.assertEqual(info['verified_frames'],len(rows),reasons(issue))
                self.assertEqual(info.get('prediction_frames'),len(rows),reasons(issue))
                self.assertEqual(info.get('prediction_ld_frames'),len(rows)-1,reasons(issue))
                self.assertEqual([len(x['ids']) for x in info['prediction_window']],[2]+[1]*n+[2])
                self.assertFalse(any('预测' in s or '复核失败' in s for s in reasons(issue)))
                # Centres really change as the visible part of the wall changes.
                # Never substitute the centre of the 40 m truth rectangle.
                for row,(sample,_) in zip(rows,samples):
                    truth={str(v['id']):v for v in row['objects']}
                    tracks=row['p2']['input']['scene']['static_centres']['tracks']
                    self.assertEqual([x['id'] for x in tracks],[str(o['id']) for o in sample.objects])
                    for track,obj in zip(tracks,sample.objects):
                        self.assertLess(obj['length'],truth[track['id']]['length'])
                        self.assertEqual(track['points'][0][1:3],[obj['x'],obj['y']])

    def test_bad_clocks_old_bodies_and_inconsistent_source_rejected(self):
        c,rows,_,samples,pub=fixture(1750)
        ctx=rows[0]['p2']['context']
        sample,log=samples[1]
        obs=rows[1]['p2']['input']['observations']
        for ms,item,delivery in ((50,sample,log),(0,None,log),(0,samples[0][0],log)):
            with self.assertRaises(ValueError):
                channel.source(c,ctx).publish(ms,item,delivery)
        with self.assertRaises(ValueError):
            pub.publish(50,sample,log)
        for field,value in (('sequence',1),('origin_ms',0),('delivered_ms',0),
                            ('sample_ms',100),('expires_ms',50),('event','old'),
                            ('frame','odom'),('source','truth'),('tracks',[]),
                            ('context',dict(ctx,route=2))):
            with self.subTest(field=field):
                wrong=dict(rows[1]['s03_prediction'],**{field:value})
                with self.assertRaises(ValueError):
                    channel.receive(c,ctx,50,sample,obs,wrong)
        for index in (2,3):
            wrong=dict(rows[index]['s03_prediction'],tracks=rows[1]['s03_prediction']['tracks'])
            with self.assertRaises(ValueError):
                channel.receive(c,ctx,50*index,samples[index][0],rows[index]['p2']['input']['observations'],wrong)
        other=deepcopy(obs)
        other['objects'][0]['pose']['x']+=.001
        with self.assertRaises(ValueError):
            channel.receive(c,ctx,50,sample,other,rows[1]['s03_prediction'])

    def test_damaged_or_forged_cdr_fails_even_with_a_new_digest(self):
        c,rows,_,samples,_=fixture(1750)
        ctx=rows[0]['p2']['context']
        obs=rows[1]['p2']['input']['observations']
        for pos in (0,4,8,12,16,20,44*51+28,44*100+36,-1,-2,-3):
            with self.subTest(pos=pos):
                wire=deepcopy(rows[1]['s03_prediction'])
                record=wire['tracks'][0]
                raw=bytearray(zlib.decompress(b64decode(record['payload'])))
                if pos==-1:raw.pop()
                elif pos==-2:raw.extend(b'x'*100000)
                elif pos>=0:raw[pos]^=1
                record.update(cdr_sha256=sha256(raw).hexdigest(),
                              payload=b64encode(zlib.compress(raw)+(b'tail' if pos==-3 else b'')).decode())
                with self.assertRaises(ValueError):
                    channel.receive(c,ctx,50,samples[1][0],obs,wire)

    def test_no_credit_for_missing_or_mismatched_receipts(self):
        c,original,report,_,_=fixture(1750)
        for mutate in (
            lambda r:r[1].pop('s03_prediction'),
            lambda r:r[2]['p2']['input']['scene'].pop('static_centres'),
            lambda r:r[2]['p2']['input']['scene']['static_centres'].update(tracks=[]),
            lambda r:r[2]['p2']['decision']['product']['ld'].pop('static_centres'),
            lambda r:r[2]['p2']['decision']['product']['ld'].update(deadline_ns=100_000_000),
            lambda r:r[2]['p2']['decision']['product']['ld']['static_centres']['header'].update(sequence=2),
            lambda r:r[3]['p2']['decision']['product']['ld']['static_centres']['tracks'].pop(),
            lambda r:r[3]['p2']['decision']['product']['ld']['static_centres']['tracks'][0].update(count=100),
        ):
            rows=deepcopy(original)
            mutate(rows)
            result=audit(c,rows,report)
            self.assertTrue(any('预测' in s or '复核失败' in s for s in reasons(result)),reasons(result))
            self.assertNotIn('prediction_window',result['events']['s03_readback'])
