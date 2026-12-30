"""Q22.15 synthetic contracts. No SDK, deployment, planning or safety credit."""
from copy import deepcopy
from functools import lru_cache
from types import SimpleNamespace
import unittest

from .cases import compile_case
from .evidence import product_frame
from .plant import World
from .restart_rights import rights, verify_route
from .scenarios import STEP, context, digest, header, pose
from .scene_io import build_scene


@lru_cache(None)
def _case(slot):
    return compile_case(slot)


def _reply(ctx):
    samples = [dict(edge='pilot_follow', left=4.5, right=1.5, speed_limit=1.5, borrow_left=True,
                    borrow_right=False, s=.2*i, pose=pose(160.+.2*i,400.,0.)) for i in range(901)]
    return dict(version=1, now_ms=0, check=dict(ok=True, reason=''), elapsed_us=dict(gp=10.,map=5.),
                deployment=dict(planner_instance=ctx['task']+'/20/30',plugins={},planner={},controller={},
                                control_adapter='fixture'),
                permission=dict(context=ctx,grant=1,phase='preparing',move=False,reason='waiting_for_control'),
                route=dict(header=header(ctx,'gp',0,1,300000), edges=['pilot_follow'],
                           samples=samples, goal=pose(340.,400.,0.)),
                summary=dict(cost=180.,distance_m=180.,duration_s=120.,policy=0,method=0,segments=1,
                             digest='e'*32,request_id='gp/1'))


def _feedback(ctx, ms, reply):
    tracks = []
    def pair(src, t, ttl, code, cause, ref):
        for kind in ('health','business'):
            tracks.append(dict(source=src, instance=ctx['task'], sequence=t//STEP+1, source_ns=t*1000000,
                               deadline_ns=(t+ttl)*1000000, track=kind, cause=cause, reference=ref,
                               code=code if kind=='business' else 'response', usable=True,
                               latency_ns=50000000 if src=='c1' else 0))
    pair('map',0,300000,'installed','map_active',f"{ctx['map']}/{ctx['scene']}")
    pair('gp',0,300000,'committed','gp/1',reply['summary']['digest'])
    grant = 1 if ms == STEP else 2
    if ms:
        pair('ld',ms,100,'0','clear',str(ms//STEP+1))
        pair('lp',ms,100,'2/3','follow',str(ms//STEP+1))
        pair('c1',ms-STEP,100,'accepted','',str(grant))
    # The initial map and GP, then the first LD, LP and C1. At 100 ms
    # only the control reference changes. This is not a new business event.
    emitted = tracks[1:4:2] if not ms else tracks[5::2] if ms==STEP else []
    events = [dict(t,track='event',acknowledged=True,duplicate=False,attempts=1,
                   disposition='observed',event=f"{t['source']}/1/{t['sequence']}") for t in emitted]
    def status(reason):
        return dict(ok=bool(ms),reason='' if ms else reason)
    return dict(context=ctx,map=ctx['map'],scene=ctx['scene'],route_digest=reply['summary']['digest'],
                tracks=tracks,grant=grant if ms else 0,evaluated=bool(ms),events=events,notification=1,
                business=status('ld_business'),health=status('ld_health'),evidence=status('no_publication'))


def _frame(case, ctx, ms, reply, *, visible=True, weather=False):
    seq = ms//STEP+1
    token = ctx['task']
    world = dict(ms=ms,token=token,epoch=ctx['epoch'],permits=dict(visits={}, sends=[], replies=[],
                                                                last_send=None, last_reply=None))
    lead = dict(id=3221225473, kind='vehicle',x=168.,y=400.,yaw=0.,speed=0.,length=2.5,width=1.4)
    sample = SimpleNamespace(ms=ms,expires=ms+100,objects=[lead] if visible else [])
    observed = World.observe(None,ctx,sample,ms)
    x = 160.+ms*.001
    frame = dict(sim_ms=ms,sdk_ms=ms+1000,task_start_ms=0,x=x,y=400.15,yaw=.01,speed=.1,
                 world=world,sensor_input=deepcopy(observed))
    if weather:
        frame['weather'] = dict(native=dict(quality='valid', received_ms=ms+1000, topic='ENVIRONMENTAL',
                                            values=dict(rain_mmh=0.,visibility_m=500.)))
    scene = build_scene(case,ctx,ms,observed,frame,world,None)
    prior = dict(header=header(ctx,'c1',ms-STEP,seq-1),grant=1 if ms==STEP else 2,accepted=True,
                 stopped=False,at_goal=False) if ms else None
    frame['execution_receipt'] = deepcopy(prior)
    ego = dict(header=header(ctx,'vehicle',ms,seq), pose=pose(x,400.15,.01),speed=.1,measured=True)
    packet = dict(version=1,op='step',now_ms=ms,ego=ego,observations=observed,events=[],receipt=prior,
                  scene=scene,stationary_ms=0 if ms else None)
    if ms:
        packet['controller_instance'] = token+'/50/60'
    raw = dict(commit=1,operation='not_requested',events=[],constraints=[],feedback=_feedback(ctx,ms,reply),
               composition=dict(planner_instance=reply['deployment']['planner_instance'],
                                controller_instance=packet.get('controller_instance')))
    decision = dict(version=1,now_ms=ms,product=raw,event_results=[],pauses=[],trajectory=None,
                    permission=deepcopy(reply['permission']))
    if ms:
        decision['permission'].update(grant=2,phase='running',move=True,reason='route_activated')
        raw['ld'] = dict(valid=True,state=0,station=x-160.,route_index=0,source_ns=ms*1000000,
                         deadline_ns=(ms+100)*1000000,reason='clear',overtake=scene['overtake'],avoid=True,
                         reverse=False,left=True,right=False,speed_limit=1.5,headway_s=1.5,margin_m=.1,
                         stop=False,events=[],visits=[],dock=[])
        raw['lp'] = dict(accepted=True,status=2,state=3,intent='FOLLOW',reason='follow',station=x-160.,source_ns=ms*1000000,
                         expires_ns=(ms+100)*1000000,observation_sequence=seq)
        decision['constraints'] = dict(header=header(ctx,'ld',ms,seq),stop=False,reason='clear',speed_limit=1.5,
            objects=[{k:v for k,v in obj.items() if k!='kind'} for obj in observed['objects']])
    gp = dict(**reply['check'], edges=reply['route']['edges'], route_rev=1, elapsed_us=reply['elapsed_us'])
    view = product_frame(ms,frame,decision,packet,{},reply)
    frame['p2'] = dict(input=packet,decision=decision,gp=gp,product=view,case_id=case['case_id'],context=ctx)
    # A recording deserialized from JSON has no shared references.
    import json
    return json.loads(json.dumps(frame,allow_nan=False))


def _fixture(slot=2278, **kwargs):
    case = deepcopy(_case(slot))
    ctx = context('a'*32,case,'b'*64)
    reply = _reply(ctx)
    return case,ctx,reply,[_frame(case,ctx,t,reply,**kwargs) for t in (0,50,100)]


def _set(obj, path, value):
    parts = path.split('.')
    for key in parts[:-1]:
        obj = obj[int(key) if key.isdecimal() else key]
    obj[parts[-1]] = value


class RestartRightsTests(unittest.TestCase):
    def test_eight_groups(self):
        for slot in range(2278,2302,3):
            with self.subTest(slot=slot):
                case,ctx,reply,frames = _fixture(slot)
                before = digest([case,ctx,reply,frames])
                self.assertIsNone(rights(case,ctx,frames[0],0))
                for f in frames[1:]:
                    got = rights(case,ctx,f,f['sim_ms'])
                    self.assertEqual(got['source_ms'],f['sim_ms'])
                    self.assertEqual(got['actual'],dict(left=True,right=False,overtake=slot<2290,avoid=True))
                    self.assertEqual(got['op'],'overtake_permission' if slot<2290 else 'borrowing_permission')
                    got['requested']['borrow'] = False
                self.assertIsNone(verify_route(case,reply,frames,ctx))
                self.assertEqual(digest([case,ctx,reply,frames]), before)

    def test_wrong_case_and_permissions(self):
        case,ctx,_,frames = _fixture(2290)
        for path,value in [('clause','Q22.14'),('condition.cases',['S04-02-07']),('slot',2289),
                           ('condition.params.borrow',1),('condition.params.overtake',True)]:
            c = deepcopy(case)
            _set(c,path,value)
            c['cid'] = digest(c['condition'])
            with self.subTest(path=path), self.assertRaises(ValueError):
                rights(c,ctx,frames[1],50)
        f = frames[1]
        scene = f['p2']['input']['scene']
        scene['overtake'] = scene['road_policy']['overtake'] = True
        f['p2']['decision']['product']['ld']['overtake'] = True
        f['p2']['product']['ld']['output']['overtake'] = True
        with self.assertRaises(ValueError):
            rights(case,ctx,f,50)

    def test_invalid_packets(self):
        case,ctx,_,frames = _fixture(weather=True)
        p = 'p2.input.'
        s = p+'scene.'
        r = 'p2.decision.product.'
        bad = [(p+'events',[{}]),(p+'ego.header.stamp_ms',0),(p+'observations.header.sequence',1),
               (p+'receipt.header.source','ld'),(p+'stationary_ms',1),(p+'future_ms',5000),
               (s+'overtake',False),(s+'road_policy.borrow',1),(s+'road_policy.overtake',False),
               (s+'road_policy.occupy_opposite',True),(s+'road_policy.source','script'),
               (s+'left_opposing',True),(s+'allow_opposing',True),(s+'forbid_avoid',True),
               (s+'lane_right',4.5),(s+'speed_limit',1.6),(s+'permit_inbox',[{}]),(s+'zones',[{}]),
               (s+'actor_drive',{}),(s+'phase','script'),(s+'reroute',{}),(s+'departures',['3221225473']),
               (s+'weather.modeled',True),('weather.native.received_ms',1051),
               ('world.permits.replies',[{}]),('sensor_input.objects.0.vx',1.),
               ('p2.decision.constraints.header.context.scene',1),('p2.decision.constraints.objects.0.vx',2.),
               ('p2.decision.permission.context.epoch',0),('p2.decision.permission.move',False),
               ('p2.product.ld.output.left',False),
               (r+'lp.observation_sequence',1),(r+'lp.expires_ns',50000000),(r+'feedback',None),
               (r+'feedback.tracks.4.cause','script'),(r+'constraints',[{}])]
        bad += [(r+'ld.'+k,v) for k,v in dict(valid=1, right=True, left=False, overtake=False, reverse=True,
                avoid=False, stop=True, state=1, margin_m=.09, headway_s=1., speed_limit=1.6, station=1.,
                source_ns=0, deadline_ns=100000000, events=['prior'], visits=[{}], stop_before_s=5.).items()]
        self.assertTrue(rights(case,ctx,frames[1],50)['borrow_left'])
        for path,value in bad:
            f = deepcopy(frames[1])
            _set(f,path,value)
            with self.subTest(path=path), self.assertRaises(ValueError):
                rights(case,ctx,f,50)

    def test_empty_start_and_no_target(self):
        case,ctx,reply,frames = _fixture(2290,visible=False)
        self.assertIsNone(rights(case,ctx,frames[0],0))
        self.assertFalse(rights(case,ctx,frames[1],50)['overtake'])
        for path,v in [('p2.decision.product.ld',{}),('p2.decision.constraints',{}),
                       ('p2.input.stationary_ms',0),('p2.decision.permission.move',True)]:
            f = deepcopy(frames[0])
            _set(f,path,v)
            with self.subTest(path=path), self.assertRaises(ValueError):
                rights(case,ctx,f,0)
        with self.assertRaises(ValueError):
            rights(case,ctx,frames[0],False)
        with self.assertRaises(ValueError):
            verify_route(case,reply,frames[:1],ctx)

    def test_gp_delivery_and_both_tracks(self):
        case,ctx,reply,frames = _fixture()
        for path,v in [('check.ok',1),('route.samples.455.left',3.),('route.samples.900.borrow_left',False),
                       ('route.samples.0.borrow_right',True),('route.samples.1.pose.y',400.1),
                       ('route.samples.5.s',1.1),('route.header.expires_ms',5000),
                       ('summary.digest','f'*32),('summary.duration_s',100.),('summary.request_id','gp/2')]:
            q = deepcopy(reply)
            _set(q,path,v)
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify_route(case,q,frames,ctx)
        a = '1.p2.decision.product.'
        b = a+'feedback.tracks.'
        for path,v in [('1.p2.gp.route_rev',2),('0.p2.product.gp.output.digest','a'*32),
                       ('1.p2.input.ego.pose.x',170.),('2.sim_ms',50),(a+'ld.route_index',1),
                       (a+'lp.station',.5),(a+'feedback',None),(a+'feedback.route_digest','a'*32),
                       (b+'2.cause','gp/2'),(b+'2.track','business'),(b+'3.usable',False),
                       (b+'3.source_ns',50000000),(b+'3.deadline_ns',400000000000),
                       (b+'3.reference','other'),(b+'2.code','committed'),(b+'4.instance','other'),
                       (b+'1.cause','changed'),(b+'7.code','0/0'),(b+'6.reference','3'),
                       (b+'9.reference','2'),(b+'8.latency_ns',0),(b+'9.code','stopped'),
                       (a+'feedback.events.0.acknowledged',False),(a+'feedback.events.1.duplicate',True),
                       ('0.p2.decision.product.feedback.events',[]),('0.p2.product.map.elapsed_ms',0.),
                       ('1.p2.product.installation.planner_instance','different'),
                       ('0.p2.decision.product.feedback.tracks.2.sequence',2)]:
            fs = deepcopy(frames)
            _set(fs,path,v)
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify_route(case,reply,fs,ctx)

    def test_one_task_cannot_mix_controller_instances_or_forge_state_changes(self):
        case,ctx,reply,frames = _fixture()
        fs = deepcopy(frames)
        p = fs[2]['p2']
        p['input']['controller_instance'] = ctx['task']+'/51/100'
        p['decision']['product']['composition']['controller_instance'] = p['input']['controller_instance']
        with self.assertRaises(ValueError):
            verify_route(case,reply,fs,ctx)
        fb = [f['p2']['decision']['product']['feedback'] for f in frames]
        fb[2]['events'] = deepcopy(fb[1]['events'])
        with self.assertRaises(ValueError):
            verify_route(case,reply,frames,ctx)
