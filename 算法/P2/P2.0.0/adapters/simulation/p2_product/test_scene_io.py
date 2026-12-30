"""场景端口契约与否定样例。手工值是单元输入，不能充当闭环或设备回执。"""
from copy import deepcopy
from unittest import TestCase, main

from adapter.traffic_permits import wire
from adapter.editable_world import object_id
from .cases import compile_case
from .scene_io import PermitBridge, ObservationMapper, build_scene, map_observation
from .scenarios import context, header


def inputs(slot, ms=0):
    case = compile_case(slot)
    c = context("abcde12345f01233", case, "cafeface123450")
    obs = dict(header=header(c, "perception", ms, ms//50+1), objects=[], complete=True)
    x, y, yaw = case["positions"]["start"]["pose"]
    frame = dict(sim_ms=ms, x=x, y=y, yaw=yaw, speed=0.)
    return case, c, obs, frame


def sample(key, kind="pedestrian"):
    return dict(id=str(key), pose=dict(x=180., y=374., yaw=0.),
                length=.5, width=.5, vx=0., vy=0., dynamic=True, kind=kind)


def visit(case, c, ms=1000, seq=1):
    owner = dict(inside=True, entered_ms=ms, visit=1, entry="entry1", stop="A1", zone=23)
    raw = wire(23, ms)
    send = dict(sent_ms=ms, seq=seq, target="A", raw=raw, visit=owner, replay_seq=None,
                metadata=dict(vehicle=c["ego"], request=case["case_id"], visit=1))
    packet = dict(ms=ms, permits=dict(sends=[send], last_send=send, visits={"A": owner}))
    active = dict(zone="A", inside=True, stop_id="A1", arrived_ns=ms*1000000, visit=7,
                  request="A/7/21", granted=False, accepted_sequence=0, accepted_instance="")
    decision = dict(permission=dict(context=c), product=dict(ld=dict(
        source_ns=ms*1000000, valid=True, visits=[active])))
    return packet, decision


class SceneInput(TestCase):
    def test_whitelist_and_no_future_truth(self):
        case, c, obs, frame = inputs(104)
        obs["objects"] = [sample(1)]
        before = deepcopy((case, c, obs, frame))
        original = build_scene(case, c, 0, obs, frame, {}, None)
        self.assertEqual(before, (case, c, obs, frame))
        frame["objects"] = [sample(99)]
        frame["traffic_changes"] = [{"at_ms": 100}]
        frame["weather"] = dict(native=dict(received_ms=0, quality="valid",
            values=dict(rain_mmh=2., visibility_m=40.), future=[{"rain_mmh":100.}]))
        packet = dict(ms=0, entities=[sample(99)], program=dict(events=["never"]))
        case["program"]["events"] = dict(future=dict(target=99, release_at_ms=250))
        scene = build_scene(case, c, 0, obs, frame, packet, None)
        weather = scene.pop("weather")
        self.assertEqual(scene, original)
        self.assertNotIn("future", weather)
        self.assertEqual(weather["rain_mm_h"], 2.)
        self.assertEqual(scene["tracks"], [dict(id="1", kind="pedestrian", occluded=False)])
        frame["weather"]["native"]["received_ms"] = 10
        self.assertNotIn("weather", build_scene(case, c, 0, obs, frame, packet, None))
        with self.assertRaises(ValueError):
            build_scene(case, c, 0, obs, frame, dict(ms=50), None)

    def test_route_match_and_ambiguity(self):
        for slot, expected in ((3181, ["A1"]), (3214, ["A1", "candidate"])):
            case, c, obs, frame = inputs(slot)
            zone = build_scene(case, c, 0, obs, frame, {}, None)["zones"][0]
            self.assertEqual((zone["first_s"], zone["last_s"]), (20., 50.))
            self.assertEqual(sorted(s["id"] for s in zone["stops"]), expected)

    def test_dock_geometry_exact_missing(self):
        for slot in (3382, 3406, 3430, 3466, 3481, 3499, 3517):
            case, c, obs, frame = inputs(slot)
            scene = build_scene(case, c, 0, obs, frame, {}, None)
            self.assertTrue(scene["dock_edges"])
            self.assertEqual(scene["dock"], [])
            frame["x"] = 190.
            scene = build_scene(case, c, 0, obs, frame, {}, None)
            if slot == 3406:
                self.assertEqual(scene["dock"][0]["clearance_m"], .35)
                self.assertEqual(scene["dock"][0]["header"]["source"], "S.exact_dock")
            elif slot == 3499:
                self.assertEqual(scene["dock"], [])
                self.assertEqual(scene["dock_edges"], [])
                self.assertIn("dock_measurement_interrupted", scene["input_events"])
                self.assertEqual(scene["zones"][0]["kind"], "dock")
            elif slot == 3481:
                self.assertEqual(scene["zones"][0]["dock_side"], "left")
            elif slot == 3517:
                self.assertEqual({z["kind"] for z in scene["zones"]}, {"dock", "traffic"})

    def test_side_track_is_a_copy_and_no_timer_leak(self):
        case, c, obs, frame = inputs(3661)
        person = str(object_id(dict(kind="pedestrian", id=25)))
        changed = str(object_id(dict(kind="pedestrian", id=26)))
        obs["objects"] = [sample(person)]
        frame["x"]=180.
        obs["objects"][0]["pose"]["y"]=373.
        original = deepcopy(obs)
        mapping = ObservationMapper()
        self.assertEqual(mapping.map(case, 0, obs, frame), obs)
        second = mapping.map(case, 50, obs)
        self.assertEqual(second["objects"][0]["id"], changed)
        self.assertEqual(obs, original)
        self.assertEqual(ObservationMapper().map(case, 0, obs), original)
        scene = build_scene(case, c, 50, second, dict(frame, sim_ms=50), {}, None)
        self.assertEqual(scene["tracks"][0]["id"], changed)
        self.assertEqual(scene["zones"][0]["kind"], "obs_check")
        self.assertEqual(scene["zones"][0]["limit"], .5)
        self.assertEqual(len(scene["zones"][0]["detect_polygon"]), 4)
        with self.assertRaises(ValueError):
            mapping.map(case, 0, obs)
        self.assertEqual(map_observation(case, 0, obs, frame), obs)
        self.assertEqual(map_observation(case, 50, obs), second)
        for fault in ("短暂漏检","持续断流"):
            case["condition"]["params"]["fault"] = fault
            mapper = ObservationMapper()
            mapper.map(case, 0, obs,frame)
            view = mapper.map(case, 50, obs)
            self.assertEqual(view["objects"], [])
            self.assertEqual(view["complete"], fault == "短暂漏检")
            self.assertEqual(bool(mapper.map(case, 100, obs)["objects"]), fault == "短暂漏检")


    def test_fault_after_current_matching_observation_rule(self):
        for slot in (3655,3658,3661):
            case,c,obs,frame=inputs(slot)
            person=str(object_id(dict(kind="pedestrian",id=25)))
            obs["objects"]=[sample(person)]
            mapper=ObservationMapper()
            # A distant perception, wrong clock or wrong run cannot arm a fault.
            self.assertEqual(mapper.map(case,0,obs,frame),obs)
            current=dict(permission=dict(context=c),product=dict(ld=dict(valid=True,source_ns=0,
                         events=[f"obs_check:q25_area:{person}"])))
            for ms in (50,100,150):
                obs["header"]=header(c,"perception",ms,ms//50+1)
                frame.update(sim_ms=ms,x=180.)
                wrong=deepcopy(current)
                if ms==50: wrong["permission"]["context"]["task"]="different"
                if ms==100: wrong["product"]["ld"].update(source_ns=50000000,events=[])
                self.assertEqual(mapper.map(case,ms,obs,frame,previous_decision=wrong),obs)
            current["product"]["ld"]["source_ns"]=150000000
            obs["header"]=header(c,"perception",200,5)
            result=mapper.map(case,200,obs,dict(frame,sim_ms=200),previous_decision=current)
            self.assertEqual(result["complete"],slot!=3658)
            if slot==3661:
                self.assertNotEqual(result["objects"][0]["id"],person)
            else:
                self.assertFalse(result["objects"])
            self.assertEqual(obs["objects"][0]["id"],person)


class RoadPolicy(TestCase):
    def test_static_groups_use_map_and_task_only(self):
        for slot, side, width in ((1,"左",1.5),(4,"右",1.5),(241,"左",1.),(244,"禁止",1.5),
                                   (247,"右",1.5),(361,"左",1.5),(544,"左",1.5)):
            case,c,obs,frame=inputs(slot)
            expected=build_scene(case,c,0,obs,frame,{},None)
            self.assertEqual((expected["lane_left"],expected["lane_right"]),(width,width))
            self.assertEqual(expected["speed_limit"],1.5)
            self.assertEqual(bool(expected["zones"]),side=="禁止")
            self.assertFalse(expected["overtake"])
            case["condition"]["params"].update(obstacles=[],left_m=100.,gaps_m=[20.])
            self.assertEqual(build_scene(case,c,0,obs,frame,{},None),expected)
        case["graph"]["edges"][0]["borrow_right"]=True
        scene=build_scene(case,c,0,obs,frame,{},None)
        self.assertTrue(scene["zones"][0]["no_borrow"])
        self.assertIn("borrow_conflicts_with_map",scene["input_events"])

    def test_s03_uses_only_road_and_observations_for_passage_geometry(self):
        for slot in (652,973,1066,1555,1732,1786):
            case,c,obs,frame=inputs(slot)
            expected=build_scene(case,c,0,obs,frame,{},None)
            self.assertEqual((expected["lane_left"],expected["lane_right"]),(3.,3.))
            self.assertNotIn("yard",expected)
            self.assertFalse(expected["zones"])
            case["condition"]["params"].update(width_m=.01,preset_narrow=True)
            self.assertEqual(build_scene(case,c,0,obs,frame,{},None),expected)
        case["graph"]["edges"][0]["borrow_right"]=True
        with self.assertRaises(ValueError):
            build_scene(case,c,0,obs,frame,{},None)

    def test_opposite_policy_requires_directional_map(self):
        case,c,obs,frame=inputs(2734)
        case["graph"]["edges"][0].pop("opposite")
        with self.assertRaisesRegex(ValueError,"对向占道"):
            build_scene(case,c,0,obs,frame,{},None)

    def test_authorized_road_policy_needs_independent_readback(self):
        for slot,overtake,opposite in ((2248,False,False),(2278,True,False),(2572,True,True),
                                        (2617,True,False),(2734,True,True)):
            case,c,obs,frame=inputs(slot)
            scene=build_scene(case,c,0,obs,frame,{},None)
            self.assertEqual(scene["overtake"],overtake)
            self.assertEqual(scene["allow_opposing"],opposite)
            self.assertEqual(scene["left_opposing"],opposite)
            self.assertEqual(scene["road_policy"]["condition_sha256"],case["cid"])
            bridge=PermitBridge()
            ld=dict(source_ns=0,valid=True,left=True,right=False)
            d=dict(permission=dict(context=c),product=dict(ld=ld))
            self.assertFalse(bridge.observe(0,{},scene,d))
            ld.update(source_ns=50_000_000,avoid=True,overtake=overtake)
            [receipt]=bridge.observe(50,{},scene,d)
            self.assertEqual(receipt["status"],"applied")
            self.assertEqual(receipt["op"],"overtake_permission" if overtake else "borrowing_permission")
            ld.update(source_ns=100_000_000,left=False)
            [receipt]=bridge.observe(100,{},scene,d)
            self.assertEqual(receipt["status"],"rejected")
            with self.assertRaises(ValueError):
                build_scene(case,dict(c,map=c["map"]+1),0,obs,frame,{},None)
            case["condition"]["params"]["occupy_opposite"]=not opposite
            with self.assertRaises(ValueError):
                build_scene(case,c,0,obs,frame,{},None)


class S04Ports(TestCase):
    def test_execution_limit_intersects_current_road_and_policy(self):
        for slot in (3100,3136,3154):
            case,c,obs,frame=inputs(slot)
            edges=case["graph"]["edges"]
            self.assertGreater(edges[0]["speed_limit"],min(e["speed_limit"] for e in edges))
            scene=build_scene(case,c,0,obs,frame,{},None)
            self.assertEqual(scene["speed_limit"],1.)
            self.assertTrue(any(e.startswith("execution_speed_limit:") for e in scene["input_events"]))
            # A stricter execution cap is independent of the local rule.
            edges[1]["speed_limit"]=.6
            self.assertEqual(build_scene(case,c,0,obs,frame,{},None)["speed_limit"],.6)
            edges[1]["speed_limit"]=0.
            self.assertEqual(build_scene(case,c,0,obs,frame,{},None)["speed_limit"],0.)
            edges[1]["speed_limit"]=-.1
            with self.assertRaises(ValueError):
                build_scene(case,c,0,obs,frame,{},None)

    def test_occluded_actor_is_never_sent_as_a_track(self):
        case, c, obs, frame = inputs(3070)
        screen = dict(id="30",pose=dict(x=119.,y=247.5,yaw=0.),length=2.6,width=1.4,
                      vx=0.,vy=0.,dynamic=True,kind="vehicle")
        actor = dict(id="31",pose=dict(x=115.,y=246.7,yaw=0.),length=.5,width=.5,
                     vx=0.,vy=1.,dynamic=True,kind="pedestrian")
        obs["objects"] = [actor,screen]
        packet = dict(ms=0,s04=dict(screen_id="30"),entities=[dict(id="never_leak")])
        visible = ObservationMapper().map(case,0,obs,frame,packet)
        self.assertEqual([o["id"] for o in visible["objects"]], ["30"])
        self.assertEqual(len(obs["objects"]),2)
        scene = build_scene(case,c,0,visible,frame,packet,None)
        self.assertEqual([t["id"] for t in scene["tracks"]], ["30"])
        self.assertNotIn("occlusion",scene)
        self.assertEqual(scene["zones"][0]["kind"],"wait")
        self.assertNotIn("never_leak",repr(scene))

    def test_probe_needs_actual_grant_and_includes_braking_distance(self):
        case, c, obs, frame = inputs(3070)
        screen = dict(id="30",pose=dict(x=119.,y=247.5,yaw=0.),length=2.6,width=1.4,
                      vx=0.,vy=0.,dynamic=True,kind="vehicle")
        obs["objects"] = [screen]
        frame["x"] = 119.+1.3+1.767999939322527+.5
        frame["execution_receipt"] = dict(header=header(c,"c1",0,1),accepted=True,stopped=True,grant=2)
        permission = dict(context=c,move=True,grant=2,phase="running")
        previous = dict(permission=permission)
        packet = dict(ms=0,s04=dict(screen_id="30"))
        mapper = ObservationMapper()
        view = mapper.map(case,0,obs,frame,packet)
        scene = build_scene(case,c,0,view,frame,packet,previous)
        self.assertFalse(scene["occlusion"]["permitted"])
        self.assertTrue(scene["sight"]["stopped"])
        frame.update(sim_ms=50, x=frame["x"]-.01, speed=.2,execution_receipt=None)
        packet.update(ms=50,s04=dict(screen_id="30",probe_permitted=True,probe_ms=50,
                                    probe_source="test_authority"))
        obs["header"]=header(c,"perception",50,2)
        view = mapper.map(case,50,obs,frame,packet)
        scene = build_scene(case,c,50,view,frame,packet,previous)
        self.assertTrue(scene["occlusion"]["permitted"])
        self.assertAlmostEqual(scene["occlusion"]["travelled_m"],.01)
        self.assertFalse(scene["sight"]["stopped"])
        frame.update(sim_ms=150)
        packet.update(ms=150)
        obs["header"]=header(c,"perception",150,4)
        view = mapper.map(case,150,obs,frame,packet)
        scene = build_scene(case,c,150,view,frame,packet,previous)
        self.assertFalse(scene["occlusion"]["permitted"])
        self.assertFalse(scene["occlusion"]["odometry_valid"])

    def test_warehouse_rebind_retains_the_entire_ego_distance(self):
        for drift in (0.,.01):
            case,c,obs,frame=inputs(3088)
            screen=sample(30,"vehicle")
            screen.update(pose=dict(x=119.,y=247.5,yaw=0.),length=2.6,width=1.4)
            obs["objects"]=[screen]
            frame["x"]=119.+1.3+1.767999939322527+.5
            frame["execution_receipt"]=dict(header=header(c,"c1",0,1),accepted=True,stopped=True,grant=2)
            previous=dict(permission=dict(context=c,move=True,grant=2,phase="running"))
            mapper=ObservationMapper()
            states=[]
            for k in range(4):
                ms=k*50
                if k:
                    frame.update(x=frame["x"]-.01,sim_ms=ms,speed=.2,execution_receipt=None)
                if k==1:
                    screen["id"]="99"
                    screen["pose"]["y"]+=drift
                obs["objects"]=[] if k==2 else [screen]
                obs["header"]=header(c,"perception",ms,k+1)
                packet=dict(ms=ms,s04=dict(screen_id=screen["id"],probe_permitted=True,
                                           probe_ms=ms,probe_source="sensor_test"))
                mapped=mapper.map(case,ms,obs,frame,packet)
                states.append(build_scene(case,c,ms,mapped,frame,packet,previous))
            rules=[s["occlusion"] for s in states]
            self.assertEqual(len({r["event"] for r in rules}),1)
            self.assertAlmostEqual(rules[-1]["travelled_m"],.03)
            self.assertFalse(rules[2]["permitted"])
            self.assertEqual(rules[2]["verified_space_m"],0.)
            self.assertTrue(states[2]["sight"]["blocked"])
            self.assertEqual(rules[-1]["odometry_valid"],not drift)
            self.assertEqual(rules[-1]["permitted"],not drift)
            self.assertIn("screen_identity_unverified" if drift else "screen_reidentified",
                          states[1]["input_events"])

    def test_actual_light_only_and_physical_stop_location(self):
        case, c, obs, frame = inputs(3154,100)
        prior = dict(permission=dict(context=c),
                     product=dict(ld=dict(valid=True,source_ns=50000000,visits=[
                         dict(inside=True,visit=3,zone="s04_junction",request="visit3")])))
        missing = build_scene(case,c,100,obs,frame,{},prior)
        self.assertFalse(missing["signals"])
        [zone] = [z for z in missing["zones"] if z["kind"]=="junction"]
        self.assertTrue(zone["signal_required"])
        self.assertLess(zone["stops"][0]["s"]+1.768,26.5)
        packet = dict(ms=100,s04=dict(signal="green",signal_ms=50,signal_source="test_light"))
        self.assertFalse(build_scene(case,c,100,obs,frame,packet,prior)["signals"])
        packet["s04"]["signal_ms"]=100
        scene=build_scene(case,c,100,obs,frame,packet,prior)
        self.assertTrue(scene["signals"][0]["granted"])
        self.assertEqual(scene["signals"][0]["request"],"visit3")
        packet["s04"]["signal"]="red"
        self.assertFalse(build_scene(case,c,100,obs,frame,packet,prior)["signals"][0]["granted"])
        prior["permission"]["context"]=dict(c,scene=c["scene"]+1)
        self.assertFalse(build_scene(case,c,100,obs,frame,packet,prior)["signals"])

    def test_directed_loop_uses_each_real_straight_extent(self):
        for slot in (3229, 3232, 3235, 3331, 3334, 3337):
            case, c, obs, frame = inputs(slot)
            def at(s):
                prior = dict(permission=dict(context=c), product=dict(ld=dict(station=s)))
                scene = build_scene(case, c, 0, obs, frame, {}, prior)
                return {z["id"]: z for z in scene["zones"] if z["kind"] == "traffic"}
            first, second = at(0.), at(198.)
            self.assertEqual(set(first), {"A", "B"})
            for zone, start, end, stop in (("A", 20., 50., 30.), ("B", 60., 80., 70.)):
                self.assertAlmostEqual(first[zone]["first_s"], start)
                self.assertAlmostEqual(first[zone]["last_s"], end)
                self.assertEqual(len(first[zone]["stops"]), 1)
                self.assertAlmostEqual(first[zone]["stops"][0]["s"], stop)
            self.assertEqual(at(70.), first)
            self.assertEqual(set(second), {"A"})
            self.assertAlmostEqual(second["A"]["first_s"], 205.7042613668, places=6)
            self.assertAlmostEqual(second["A"]["last_s"], 235.7042613668, places=6)
            self.assertAlmostEqual(second["A"]["stops"][0]["s"], 215.7042613668, places=6)
            self.assertEqual(at(216.), second)
            self.assertNotIn("_straight", case)
            damaged = deepcopy(case)
            damaged["graph"]["edges"][-1]["center"][-1]["y"] += 1.
            with self.assertRaises(ValueError):
                prior = dict(permission=dict(context=c), product=dict(ld=dict(station=198.)))
                build_scene(damaged, c, 0, obs, frame, {}, prior)

    def test_sensor_overlay_is_separate_from_native_grid(self):
        from .scene_io import sensor_input
        from types import SimpleNamespace
        case, c, raw, frame = inputs(3892)
        frame["world"] = {}
        mapper = ObservationMapper()
        sample = SimpleNamespace(objects=[], ms=0, due=0, expires=100, event=None)
        def current(ms, owner, view, received):
            return dict(view, objects=[dict(id="challenge")])
        overlay = SimpleNamespace(incident_view=current)
        with self.assertRaises(ValueError):
            mapper.map(case, 0, current(0, c, raw, frame), sample=sample)
        view = sensor_input(mapper, case, 0, raw, frame, sample, None, overlay, c)
        self.assertEqual(view["objects"], [{"id":"challenge"}])
        self.assertEqual(raw["objects"], [])
        self.assertFalse(view.get("confirmed_departures"))
        physical = dict(case, supplement="Q27.3-physical-v1")
        view = sensor_input(ObservationMapper(), physical, 0, raw, frame, sample, None, overlay, c)
        self.assertEqual(view["objects"], [])

    def test_repeated_junction_recomputes_station(self):
        case, c, obs, frame = inputs(3172)
        def stop_at(station):
            prior=dict(permission=dict(context=c),product=dict(ld=dict(station=station)))
            scene=build_scene(case,c,0,obs,frame,{},prior)
            [zone]=[z for z in scene["zones"] if z["kind"]=="junction"]
            self.assertEqual(zone["wait_ms"],2000)
            return zone["stops"][0]["s"]
        self.assertGreater(stop_at(65)-stop_at(0),40.)


class TrafficBridge(TestCase):
    def test_early_wrong_scope_replay_and_expired(self):
        case, c, obs, frame = inputs(3181, 1000)
        for field, value in (("request", "stale"), ("vehicle", "wrong"), ("visit", 2),
                             ("map_version","0"), ("business_version","0"), ("expires_ms",1000)):
            packet, previous = visit(case,c)
            packet["permits"]["sends"][0]["metadata"][field] = value
            scene = build_scene(case, c, 1000, obs, frame, packet, previous)
            self.assertFalse(scene["signals"], field)
        for field, value in (("raw",wire(24,1000)), ("replay_seq",1)):
            packet, previous = visit(case,c)
            packet["permits"]["sends"][0][field] = value
            self.assertFalse(build_scene(case,c,1000,obs,frame,packet,previous)["signals"])
        packet, previous = visit(case,c)
        packet["permits"]["sends"][0]["visit"]["inside"] = False
        self.assertFalse(build_scene(case,c,1000,obs,frame,packet,previous)["signals"])

    def test_publish_pair_request_ack_and_one_time_echo(self):
        case, c, obs, frame = inputs(3208, 1000)
        packet, decision = visit(case,c)
        bridge = PermitBridge()
        bridge.publish(wire(23,1000))
        current = build_scene(case,c,1000,obs,frame,packet,None)
        self.assertFalse(current["signals"])
        self.assertFalse(bridge.observe(1000,packet,current,decision))
        self.assertFalse(bridge.replies(1050))
        packet["ms"] = frame["sim_ms"] = 1050
        packet["permits"]["sends"] = []
        current = build_scene(case,c,1050,obs,frame,packet,decision)
        [signal] = current["signals"]
        self.assertEqual(signal["header"]["stamp_ms"],1000)
        self.assertEqual(signal["request"],"A/7/21")
        decision["product"]["ld"]["source_ns"] = 1050000000
        decision["product"]["ld"]["visits"][0].update(
            granted=True,accepted_sequence=1,accepted_instance=signal["header"]["instance"])
        [receipt] = bridge.observe(1050,packet,current,decision)
        self.assertEqual(receipt["status"],"applied")
        [item] = bridge.replies(1100)
        self.assertEqual(item["raw"], wire(23,1000))
        self.assertEqual(item["observed_ms"],1050)
        self.assertEqual(bridge.replies(1100), [])
        self.assertEqual(bridge.report()["pending"], [])

    def test_no_echo_without_pp_sequence_proof(self):
        case, c, obs, frame = inputs(3181,1000)
        for change in ({"granted": False},{"accepted_sequence": 2},{"accepted_instance": "old"},
                       {"visit":8},{"request":"wrong"}):
            packet, previous = visit(case,c)
            scene = build_scene(case,c,1000,obs,frame,packet,previous)
            bridge = PermitBridge()
            bridge.publish(wire(23,1000))
            [signal] = scene["signals"]
            ld = previous["product"]["ld"]
            ld["visits"][0].update(granted=True,accepted_sequence=1,
                                   accepted_instance=signal["header"]["instance"])
            ld["visits"][0].update(change)
            [receipt] = bridge.observe(1000,packet,scene,previous)
            self.assertEqual(receipt["status"],"unconfirmed")
            self.assertEqual(bridge.replies(1050),[])
        with self.assertRaises(ValueError):
            PermitBridge().observe(1000,packet,scene,previous)

    def test_dock_and_obs_require_real_ld_record(self):
        bridge = PermitBridge()
        case, c, obs, frame = inputs(3406)
        scene = build_scene(case,c,0,obs,frame,{},None)
        self.assertFalse(bridge.observe(0,{},scene,None))
        reading = dict(zone="q24_dock",section=c["ego"],stamp_ns=50000000,clearance_m=.35,cap=.1)
        decision = dict(product=dict(ld=dict(source_ns=50000000,valid=True,dock=[reading])))
        [receipt] = bridge.observe(50,{},scene,decision)
        self.assertEqual(receipt["op"],"dock_distance")
        self.assertEqual(receipt["evidence"]["reading"]["cap"],.1)
        case, c, obs, frame = inputs(3661,100)
        scene = build_scene(case,c,100,obs,frame,{},None)
        decision = dict(product=dict(
            ld=dict(source_ns=100000000,valid=True,events=["obs_check:q25_area:101"]),
            constraints=[dict(id="q25_area",kind="obs_check",limit_mps=.5)]))
        [receipt] = bridge.observe(100,{},scene,decision)
        self.assertEqual((receipt["op"],receipt["reason"]),("obs_check","detected"))


class VisibleSupportTests(TestCase):
    def test_clear_requires_the_whole_prior_support_in_current_free_cells(self):
        from types import SimpleNamespace
        from adapter.adapter_core import Pose2D
        case,c,obs,frame = inputs(1)
        mapping = ObservationMapper()
        x,y,_ = case["positions"]["start"]["pose"]
        grid = case["sensor"]["grid"]
        size = grid["width"]*grid["height"]
        empty = bytes(size)

        def view(ms, objects=(), cells=empty, offset=0., **extra):
            reading = dict(obs, header=header(c,"perception",ms,1+ms//50),objects=list(objects))
            raw = [dict(o["pose"], id=o["id"],kind=o["kind"],speed=0.,
                        length=o["length"],width=o["width"]) for o in objects]
            sensor = dict(ms=ms, due=ms, expires=ms+100, event=None, objects=raw,
                          pose=Pose2D(x+offset,y,0.),grid=cells)
            sensor.update(extra)
            return mapping.map(case,ms,reading,sample=SimpleNamespace(**sensor))

        left = dict(id="visible", pose=dict(x=x+7.,y=y,yaw=0.), length=2.,width=2.,
                    vx=0.,vy=0.,kind="static",dynamic=False)
        observed = view(0,[left])
        track, = build_scene(case,c,0,observed,frame,{},None)["tracks"]
        self.assertTrue(track["visible_fragment"])
        with self.assertRaisesRegex(ValueError,"可见轮廓"):
            mapping.map(case,0,observed,sample=SimpleNamespace(
                ms=0,due=0,expires=100,event=None,objects=[
                    dict(left["pose"],id="visible",kind="static",speed=0.,length=.5,width=2.)]))
        delayed, = build_scene(case,c,50,observed,dict(frame,sim_ms=50),{},None)["tracks"]
        self.assertNotIn("visible_fragment",delayed)
        clipped = dict(left,pose=dict(x=x+6.5,y=y,yaw=0.), length=1.)
        view(50,[clipped])
        unknown = bytearray(empty)
        j = int(-grid["origin_y"]/grid["resolution"])
        i = int((7.8-grid["origin_x"])/grid["resolution"])
        for v in [255,100]:
            unknown[j*grid["width"]+i] = v
            self.assertNotIn("confirmed_departures",view(100,cells=bytes(unknown)))
        for kwargs in [dict(offset=20.),dict(event="drop"),dict(expires=150),dict(cells=b"")]:
            self.assertNotIn("confirmed_departures",view(150,**kwargs))
        valid = view(200)
        self.assertEqual(valid["confirmed_departures"],["visible"])
        proof, = valid["departure_evidence"]
        self.assertEqual(proof["footprint"],[x+6.,x+8.,y-1.,y+1.])
        self.assertGreater(proof["count"],0)
        self.assertNotIn("confirmed_departures",view(250,[clipped]))
        case["sensor"]["miss_rate"] = .1
        self.assertNotIn("confirmed_departures",view(300))

if __name__ == "__main__":
    main()
