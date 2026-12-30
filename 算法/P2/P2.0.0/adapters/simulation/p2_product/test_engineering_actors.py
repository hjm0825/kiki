"""Offline protocol and S editable-world component checks. Never start a drive."""
from copy import deepcopy
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch

from .engineering_actors import EngineeringActors, Pending, accept, detection, enabled
from .world_channel import WorldDesk, operation
from .scenarios import header

RUN = '5'*32
CTX = dict(task=RUN,epoch=7,ego='Ego_001')
SHAPE = dict(front=1.768,rear=.4,left=.5,right=.5)
POSE = SimpleNamespace(x=0.,y=0.,yaw=0.,speed=0.)


def action(name, revision, **payload):
    return dict(run_id=RUN,ego='Ego_001',request_id=f'{revision:032x}',action=name,at_ms=0,
                payload=dict(revision=revision,**payload))


def base(ms, state, traffic, **kwargs):
    return dict(token=RUN,epoch=7,ms=ms,entities=[],results=[],script_contacts=[],ego_contacts=[])


class Record:
    run_id = RUN
    status = 'recording'

    def __init__(self):
        self.frames = {}

    def add(self, world, observed=None):
        ms = world['ms']
        p = dict(context=CTX, product={},input=dict(observations=observed or {}))
        frame = dict(sim_ms=ms,sdk_ms=ms,x=0.,y=0.,yaw=0.,objects=world['entities'],world=world,
                     p2=p,sensor_input=observed or {})
        self.frames[ms] = frame
        return frame

    def at(self, ms):
        if ms is None:
            ms = max(self.frames)
        return dict(status='ok',gaps={},sample_ms=ms,frame=self.frames[ms])


class Crossing(unittest.TestCase):
    def setUp(self):
        self.record = Record()
        self.pending = Pending(RUN,7,SHAPE,11)
        # No named socket or SDK is needed to exercise geometry and receipt checks.
        with patch('socket.socket'):
            self.actors = EngineeringActors(SimpleNamespace(step=base),RUN,7,SHAPE)
        self.actors.incoming = lambda ms: None
        self.record.add(self.actors.step(0,POSE,[]))
        self.preview = action('preview_pedestrian',2,reference='boundary',longitudinal=5,lateral=-2,
                              speed=1,travel=4)
        self.release = action('step',3,steps=1)
        self.frozen = dict(run_id=RUN,frozen=True,source_ms=0,revision=2,can_edit=True)

    def stage(self):
        operation(self.preview,RUN,self.frozen)
        change = self.pending.edit(self.preview,self.record)
        self.assertEqual(change['phase'],'previewed')
        return dict(token=RUN,epoch=7,draft=self.pending.draft,release=self.release,sent_ns=time.monotonic_ns())

    def apply(self, actor, state=POSE):
        due = accept(actor,RUN,7,50,self.actors.seen)
        self.actors.incoming = lambda ms: due if ms==50 else None
        frame = self.record.add(self.actors.step(50,state,[]))
        self.actors.observe(frame)
        return frame

    def test_retained_pedestrian_has_actual_pose_receipt_and_no_route_in_observations(self):
        msg = self.stage()
        self.assertAlmostEqual(msg['draft']['x'],7.068)
        self.assertFalse(msg['draft']['overlap'])
        moved = SimpleNamespace(x=.1,y=0.,yaw=0.,speed=1.)
        f = self.apply(msg,moved)
        proof = self.pending.confirm(self.release,self.record)
        self.assertEqual(proof['effective_ms'],50)
        self.assertIsNone(proof['first_sensor_ms'])
        obj, = f['objects']
        self.assertAlmostEqual(obj['x'],7.168)
        self.assertNotIn('route',obj)
        self.assertEqual(obj['id'],proof['object_id'])
        source = dict(header=header(CTX,'perception',100,3),complete=True,
                      objects=[dict(id=str(obj['id']),kind='pedestrian')])
        later = self.record.add(self.actors.step(100,moved,[]),source)
        self.actors.observe(later)
        self.assertEqual(later['world']['results'],[])
        self.assertAlmostEqual(later['objects'][0]['y'],-1.95)
        seen = later['p2']['product']['pedestrian']['last']
        self.assertEqual((seen['first_sensor_ms'],seen['first_input_ms']),(100,100))
        self.assertIsNone(f['p2']['product']['pedestrian']['last']['first_sensor_ms'])
        self.assertEqual(self.record.frames[0]['objects'],[])

    def test_overlap_rejected_by_s_owner_and_receiver(self):
        self.preview['payload'].update(reference='axle',longitudinal=0,lateral=0)
        msg = self.stage()
        self.assertTrue(msg['draft']['overlap'])
        frame = self.apply(msg)
        proof = self.pending.confirm(self.release,self.record)
        self.assertEqual(proof['status'],'rejected')
        self.assertIn('冲突',proof['error'])
        self.assertIsNone(proof['effective_ms'])
        self.assertEqual(frame['objects'],[])

    def test_undo_cannot_modify_the_frozen_frame_or_another_request(self):
        original = deepcopy(self.record.frames)
        msg = self.stage()
        state = dict(self.frozen,draft=msg['draft'],revision=3)
        undo = action('undo_pedestrian',3,preview_id='a'*32)
        with self.assertRaises(ValueError):
            operation(undo,RUN,state)
        undo['payload']['preview_id'] = msg['draft']['preview_id']
        operation(undo,RUN,state)
        self.assertEqual(self.pending.edit(undo,self.record)['phase'],'withdrawn')
        self.assertIsNone(self.pending.draft)
        self.assertEqual(original,self.record.frames)
        self.assertEqual(self.actors.step(50,POSE,[])['entities'],[])

    def test_overlapping_release_with_other_object_rejected(self):
        msg = self.stage()
        def occupied(ms,state,traffic,**kwargs):
            return dict(base(ms,state,traffic), entities=[dict(id=7,kind='static',x=7.,y=-2.,yaw=0.,
                                                              length=.5,width=.5,speed=0.)])
        self.actors.trigger.step = occupied
        f = self.apply(msg)
        self.assertEqual(len(f['objects']),1)
        self.assertEqual(self.pending.confirm(self.release,self.record)['status'],'rejected')

    def test_stale_unauthorized_and_replay_are_not_executed(self):
        msg = self.stage()
        with self.assertRaises(ValueError):
            operation(self.preview,RUN,dict(self.frozen,can_edit=False))
        for change in (dict(token='e'*32),dict(epoch=6),dict(sent_ns=1),
                       dict(draft=dict(msg['draft'],object_id=44)),dict(release=action('freeze',3)),
                       dict(release=action('step',6,steps=1))):
            with self.assertRaises(ValueError):
                accept(dict(msg,**change),RUN,7,50,self.actors.seen)
        accept(msg,RUN,7,50,self.actors.seen)
        with self.assertRaises(ValueError):
            accept(msg,RUN,7,50,self.actors.seen)
        with self.assertRaises(ValueError):
            accept(msg,RUN,7,100,set())

    def test_missing_or_mutated_commit_is_not_a_receipt(self):
        frame = self.apply(self.stage())
        f = frame['world']['pedestrian_edit']
        f['release_id']='a'*32
        with self.assertRaises(ValueError):
            self.pending.confirm(self.release,self.record)
        f['release_id']=self.release['request_id']
        frame['objects'][0]['x'] += 1.
        with self.assertRaises(ValueError):
            self.pending.confirm(self.release,self.record)

    def test_world_desk_requires_the_original_sdk_result_for_release(self):
        msg = self.stage()
        self.apply(msg)
        proof = self.pending.confirm(self.release,self.record)
        desk = WorldDesk.__new__(WorldDesk)
        desk.state = dict(self.frozen,draft=msg['draft'],revision=3,epoch=7)
        desk.pending = self.release
        desk.replies = {}
        state = dict(self.frozen,draft=None,revision=4,epoch=7,source_ms=50)
        reply = dict(request_id=self.release['request_id'],run_id=RUN,action='step',samples_ms=[50],
                     status='applied',source_ms=50,reason='recorded',edit_result=proof)
        for invalid in ({},dict(proof,object_id=42),dict(proof,release_id='0'*32),
                        dict(proof,preview_id='0'*32),dict(proof,dispatch_ms=100),
                        dict(proof,effective_ms=None),dict(proof,status='rejected')):
            with self.assertRaises(ValueError):
                desk._update(RUN,dict(state=state,reply=dict(reply,edit_result=invalid)))
            self.assertEqual(desk.replies,{})
        desk._update(RUN,dict(state=state,reply=reply))
        self.assertEqual(desk.replies[self.release['request_id']],reply)

    def test_protection_or_control_failure_blocks_a_new_preview(self):
        frame = self.record.frames[0]
        for target,key,bad in ((frame,'failed','control_rejected'),
                               (frame['p2'],'protection','stale'),
                               (frame['p2']['product'],'fault',dict(level=3))):
            target[key] = bad
            with self.assertRaises(ValueError):
                self.stage()
            self.assertIsNone(self.pending.draft)
            del target[key]

    def test_ui_cannot_relabel_an_sdk_rejection(self):
        self.preview['payload'].update(reference='axle',longitudinal=0,lateral=0)
        frame = self.apply(self.stage())
        frame['p2']['product']['pedestrian']['last']['status'] = 'applied'
        with self.assertRaises(ValueError):
            self.pending.confirm(self.release,self.record)

    def test_no_detections_from_truth_or_wrong_epoch(self):
        packet = dict(header=header(CTX,'perception',100,3),complete=True,
                      objects=[dict(id='4',kind='pedestrian')])
        self.assertEqual(detection(packet,4,100,50,RUN,7),100)
        for bad in ({},dict(packet,complete=False),dict(packet,objects=packet['objects']*2),
                    dict(packet,header=dict(packet['header'],expires_ms=100))):
            self.assertIsNone(detection(bad,4,100,50,RUN,7))
        self.assertIsNone(detection(packet,4,100,50,RUN,8))

    def test_scripted_or_missing_geometry_is_excluded(self):
        c = dict(program={},clause='Q19.1')
        self.assertTrue(enabled(c))
        self.assertFalse(enabled(dict(c,supplement='S-operator-v1')))
        self.assertFalse(enabled(dict(c,operator_actions=['reset'])))
        self.assertFalse(enabled(dict(c,program=dict(formal_walls={}))))
        self.assertFalse(enabled(dict(c,clause='Q26.8',condition=dict(params=dict(freeze_clock=True)))))
