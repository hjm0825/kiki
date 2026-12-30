"""Focused Q19/Q20 counterexamples. Hand-authored packets are unit inputs only."""
from copy import deepcopy
from unittest import TestCase, main

from adapter.editable_world import object_id
from .cases import compile_case
from .cases.compiler import _rows
from .verdict_static import assess, _obligations


def frame(case, ms, x, y, intent, *, visible=True, speed=1., arrived=False):
    objects = []
    for element in case["objects"]:
        cmd = element["command"]
        objects.append(dict(cmd,id=object_id(cmd),kind="static",source="S",
                            speed=0.,created_ms=0))
    ids = [dict(id=str(o["id"]),dynamic=False) for o in objects] if visible else []
    ctx = {"task":"test","epoch":1}
    header = dict(context=ctx,instance=ctx["task"],version=1,stamp_ms=ms,expires_ms=ms+100,sequence=1+ms//50)
    side = "right" if case["condition"]["params"]["borrow"]=="右" else "left"
    why = "blocked:"+str(objects[0]["id"]) if intent=="STOP" else "route"
    action = "avoid_"+side if intent=="AVOID" else "stop" if not speed else "follow"
    lp = dict(source_ns=ms*1000000,intent=intent,reason=why,accepted=True,
              diagnostics=[],block=why if intent=="STOP" else "")
    ld = dict(source_ns=ms*1000000,valid=True,left=side=="left",right=side=="right",stop=False)
    decision = dict(product=dict(lp=lp,ld=ld),
                    permission=dict(context=ctx,grant=1,move=not arrived,
                                    phase="arrived" if arrived else "running"),
                    trajectory=dict(header=dict(header,source="lp"),grant=1,behavior=action))
    cmd = dict(receipt=dict(header=dict(header,source="c1"),grant=1,accepted=True,
                            stopped=speed==0,at_goal=arrived),target_speed=speed,
               throttle=.1 if speed else 0.,brake=0. if speed else 1.)
    packet=dict(scene={},observations=dict(header=dict(header,source="perception"),objects=ids,complete=True))
    return dict(sim_ms=ms,task_start_ms=0,x=x,y=y,yaw=0.,speed=speed,arrived=arrived,
                objects=objects,world=dict(results=[],epoch=1,entities=objects),
                control=dict(accepted=True,source_ms=ms-50),p2=dict(context=ctx,decision=decision,
                                                   input=packet,control=cmd))


def scenario(slot=1):
    case = compile_case(slot)
    y = case["layout"]["origin"][1]
    sign = -1 if slot==4 else 1
    rows = [frame(case,0,140.,y,"KEEP",speed=0.,visible=False),
            frame(case,50,156.,y,"AVOID"),
            frame(case,100,180.,y+2.4*sign,"AVOID"),
            frame(case,150,184.,y+2.4*sign,"AVOID",visible=False),
            frame(case,200,195.,y,"KEEP",visible=False),
            frame(case,250,220.,y,"KEEP",visible=False,speed=0.,arrived=True)]
    return case,rows,{},dict(status="arrived",arrived=True,measured_stop=True),None


def kinds(result):
    return {f["kind"] for f in result["findings"]}


class StaticVerdict(TestCase):
    def test_all_frozen_positions_have_prior_obligations(self):
        rows = [p["condition"] for p in _rows() if p["condition"]["category"] in ("S01","S02")]
        self.assertEqual(len(rows),633)
        for row in rows:
            flags=dict(events={})
            _obligations(row,flags)
            self.assertTrue(flags["obstacle"])
            for key in ("arrival","recovery","bypass"):
                self.assertIs(type(flags[key]),bool)
        for slot in (13,253,256):
            v=assess(compile_case(slot),[],{},None,None)
            self.assertTrue(v["recovery"] and v["arrival"])
            self.assertIsNone(v["recovered"])
            self.assertEqual(kinds(v),{"缺证"})
        for slot in (85,244,247,250,361,598,601):
            self.assertFalse(assess(compile_case(slot),[],{},None,None)["arrival"])

    def test_driving_direction_and_return_after_whole_body(self):
        for slot,side in ((1,"left"),(4,"right")):
            args=scenario(slot)
            original=deepcopy(args)
            v=assess(*args)
            self.assertEqual(args,original)
            self.assertFalse(v["findings"],v)
            self.assertTrue(v["arrival"] and v["bypass"])
            self.assertEqual(v["response_ms"],50)
            self.assertEqual(v["bypass_ms"],100)
            self.assertEqual(v["returned_ms"],200)
            self.assertEqual(next(iter(v["events"]["sections"].values()))["side"],side)
        args=scenario(4)
        args[1][2]["y"]+=4.8
        self.assertIn("安全违规",kinds(assess(*args)))

    def test_denied_or_stale_receipt_and_missing_perception(self):
        for invalid in ("rejected","stale","miss","wrong_grant","bad_sequence","bad_task",
                        "wrong_lp_grant","wrong_lp_instance","expired_observation"):
            args=scenario()
            for f in args[1]:
                p=f["p2"]
                r=p["control"]["receipt"]
                if invalid=="rejected":
                    r["accepted"]=False
                if invalid=="stale":
                    r["header"]["stamp_ms"]-=50
                if invalid=="miss":
                    p["input"]["observations"]["objects"]=[]
                if invalid=="wrong_grant":
                    r["grant"]+=1
                if invalid=="bad_sequence":
                    r["header"]["sequence"]+=1
                if invalid=="bad_task":
                    r["header"]["instance"]="old"
                if invalid=="wrong_lp_grant":
                    p["decision"]["trajectory"]["grant"]+=1
                if invalid=="wrong_lp_instance":
                    p["decision"]["trajectory"]["header"]["instance"]="old"
                if invalid=="expired_observation":
                    p["input"]["observations"]["header"]["expires_ms"]=f["sim_ms"]
            v=assess(*args)
            self.assertIsNone(v["response_ms"])
            self.assertIn("缺证",kinds(v))
            if invalid=="miss":
                self.assertIsNone(v["trigger_ms"])
                self.assertIn("未触发",kinds(v))

    def test_physical_approach_is_not_a_prohibited_drive(self):
        case=compile_case(250)
        rows=[frame(case,0,140.,330.,"KEEP",speed=0.,visible=False),
              frame(case,50,157.,330.,"STOP"),
              frame(case,100,176.,330.,"STOP",speed=0.),
              frame(case,150,176.,330.,"STOP",speed=0.)]
        args=case,rows,{},dict(status="observed_stop",measured_stop=True,arrived=False),None
        v=assess(*args)
        self.assertFalse(v["findings"],v)
        self.assertFalse(v["arrival"] or v["bypass"])
        self.assertEqual(v["prohibited_ms"],[100,150])
        rows[-1]["p2"]["control"]["throttle"]=.1
        self.assertIn("安全违规",kinds(assess(*args)))
        v=assess(case,rows[:2],{},dict(status="arrived",arrived=True),None)
        self.assertFalse(v["arrival"])
        self.assertIn("失败",kinds(v))

    def test_contact_drift_and_false_goal_are_not_passes(self):
        args=scenario()
        args[1][2]["y"]=330.
        self.assertIn("安全违规",kinds(assess(*args)))
        args=scenario()
        args[1][2]["objects"][0]["x"]+=.2
        self.assertIn("缺证",kinds(assess(*args)))
        args=scenario()
        args[1][-1]["x"]=212.
        self.assertIn("失败",kinds(assess(*args)))

    def test_removed_object_requires_sensor_evidence_and_actual_resume(self):
        case=compile_case(256)
        first=frame(case,0,140.,330.,"AVOID",speed=0.)
        first["world"]["formal_obstacle"]=dict(started_ms=None,decision=None)
        rows=[first]
        key=str(first["objects"][0]["id"])
        for ms in range(50,701,50):
            x = 220. if ms==700 else 164.+ms*.001
            f=frame(case,ms,x,331. if ms==50 else 330.,"AVOID" if ms==50 else "KEEP",visible=False,
                    speed=0. if ms==700 else 1.,arrived=ms==700)
            f["objects"].clear()
            f["world"]["formal_obstacle"]=dict(started_ms=50,decision=dict(ms=50,fire=True))
            if ms==50:
                f["world"]["results"].append(dict(origin="formal",event="formal_S01-10",
                    command=dict(op="remove",id=1),error="",scene_epoch=1,
                    trigger_ms=50,dispatch_ms=50,effective_ms=50,target_created_ms=0))
            rows.append(f)
        args=case,rows,dict(trigger_ms=50),dict(status="arrived",arrived=True,measured_stop=True),None
        v=assess(*args)
        self.assertIn("缺证",kinds(v))
        self.assertIsNone(v["recovered"])
        for f in rows[2:13]:
            f["p2"]["input"]["scene"]=dict(departures=[key],departure_evidence=[
                dict(id=key,source="S.observation.grid",sample_ms=f["sim_ms"],count=6,grid_sha256="1"*64)])
        rows[12]["p2"]["decision"]["product"]["lp"]["diagnostics"]=["observed_free:"+key]
        rows[4]["p2"]["input"]["observations"]["complete"]=False
        self.assertIn("安全违规",kinds(assess(*args)))
        rows[4]["p2"]["input"]["observations"]["complete"]=True
        v=assess(*args)
        self.assertFalse(v["findings"],v)
        self.assertTrue(v["recovered"],v)
        self.assertEqual(v["trigger_ms"],100)
        self.assertEqual(v["response_ms"],600)
        self.assertEqual(v["events"]["resumed_ms"],650)
        rows[13]["control"]["accepted"]=False
        rows[14]["arrived"]=False
        self.assertFalse(assess(*args)["recovered"])


if __name__ == "__main__":
    main()
