"""在 stopped4276 临时夹具加载候选修复。只回放消息，绝不修改部署、补测编号或预算。"""
import base64
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zlib

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[4]
SOURCE=REPO/'S/runs/s-q11-v66j_8rv'
DELTA=HERE/'frame-guard.proposed.diff'
FILES={"S/adapter/tad_ros_runtime.py":["dca31d2b02f3a09f5313feaffbf209c926438e250d4ba707b236a6650bf122a4","0d95f50d83d43e28709ba748627bc2164ad422c8fd1a6d4b37b340cb4c95d268"],"S/tools/tad_sim/representative_lp_restart.py":["7f6d701352d3d78eb1290579decacd5c3300c4836e5bbdbb127442299c675fcb","8aa357b1e0ee3209275469926ccc404cc61ae5d57ed97a12c2f2aaaec106d2a3"],"S/tools/tad_sim/representative_lp_identity.py":["e2d8777197f9a8b670c5707d841e1c0f50ec4452aac45d5199264e89a904ddd6","177233ad2a09267287090a5dbe94797f3a9c1bf8d9c7080178af906888904316"]}
PATCH='2bcd1f3ae4c58aadfd241a97b75bfb63fae3126359523cff8f80df7805b8836e'


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def load_trial(tmp):
    assert __debug__ and Path.cwd()==REPO and sha(DELTA)==PATCH
    for f,(before,_) in FILES.items():
        assert sha(SOURCE/f)==before
        path=tmp/f
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes((SOURCE/f).read_bytes())
    subprocess.run(['/usr/bin/patch','--quiet','--batch','--forward','--fuzz=0','-p1','--directory',str(tmp)],
                   check=True,input=DELTA.read_bytes(),stdout=subprocess.PIPE)
    assert all(sha(tmp/f)==after for f,(_,after) in FILES.items())
    import adapter
    adapter.__path__.insert(0,str(tmp/'S/adapter'))
    sys.path.insert(0,str(tmp/'S/tools/tad_sim'))
    import timing_probe as t
    assert all(Path(m.__file__).resolve().is_relative_to(tmp) for m in (t.lp,t.identity,t.runtime))
    assert all(Path(m.__file__).resolve().is_relative_to(SOURCE/'S') for m in (t.recording,t.receipt,t.dual))
    return t


def sample(t,mode):
    if mode=='trajectory':
        return deepcopy(t.D['raw_changes'][1]['raw'])
    state=deepcopy(t.D['raw_changes'][-1]['raw'])
    if mode in ('input','result'):
        topic=t.lp.INPUT if mode=='input' else t.V
        state['fresh'][topic][0][:2]=t.identity.UNKNOWN
    elif mode=='named':
        old=SOURCE/'S/runs/tad-sim/runs/1203a2c8e4204101a8d750908cf80d2e/lp-rejection.json'
        primary=t.lp.read(old)['observations']['raw']['primary'][t.lp.INPUT]
        known=[r for r in primary if r[1] in ('c1_control','local_decision_node','tad_t100_runtime')]
        assert len(known)==3
        for side in state.values():
            side[t.lp.INPUT]=sorted(side[t.lp.INPUT]+deepcopy(known))
    else:
        raise AssertionError(mode)
    return state


def check(t,path,mode,point,topics,*,wire_only=False):
    raw=sample(t,mode)
    calls=[]
    events=[]
    rt=t.fixture(path,raw,events)
    r=rt.lp_restart
    def checked(ctx):
        assert ctx.check_endpoints()==t.D['after']
        events.append('confirmed_endpoints')
    r.readback=checked
    expected_pending=mode!='named'
    previous=None
    if point in ('post_spin','at_drain') and expected_pending:
        r.sent['ms']=0
        r.offline['ms']=50
        r.last=rt.sim_ms=r.spawned['ms']=r.stamps['starting']=t.PREVIOUS-50
        rt._spin=rt._drain_ready=lambda *args:None
        with patch.object(t.lp,'born',return_value=10):
            previous=rt.step(t.PREVIOUS,[])['lp_restart']['graph']
        assert previous['pending'] and r.held is None and not r.future
    wire=rt.wire
    received={}
    for k,cls,cb in [(t.U,t.runtime.TrajectoryInfos,rt._on_plan),(t.V,t.runtime.PlanningResult,rt._on_compute)]:
        msg=cls()
        if k==t.U:
            msg.header.stamp=t.runtime._stamp(t.T+t.runtime._CLOCK_ORIGIN_MS)
        else:
            msg.compute_stamp=t.runtime._stamp(t.T+t.runtime._CLOCK_ORIGIN_MS)
            msg.result_stage=cls.CONTROL_STAGE
            msg.compute_result_valid=True
        received[k]=(wire.subscribe(cls,k,cb,10),t.serialize_message(msg),msg)
    phases=iter(['pre_spin','pre_drain','post_spin','post_drain'])
    def deliver(stage):
        events.append(stage)
        if stage!=point:
            return
        for key in topics:
            calls.append(key)
            cb,payload,msg=received[key]
            if wire_only:
                wire.save(key,msg,'S.rx',payload)
            else:
                cb(payload)
            if expected_pending:
                assert rt.plan is None and not rt.pending_plans and not rt.compute_results
    rt._spin=rt._drain_ready=lambda *a,**kw:deliver(next(phases))
    drain=wire.drain
    def finish():
        deliver('at_drain')
        return drain()
    wire.drain=finish
    result=None
    error=None
    with patch.object(t.lp,'born',return_value=10):
        try:
            result=rt.step(t.T,[])
        except ValueError as exc:
            error=str(exc)
            assert 'LP 身份未核实期间收到规划输出' in error
    assert calls==list(topics) and not r.future
    fail=bool(topics) and expected_pending
    file=rt.run_dir/'lp-rejection.json'
    assert fail==r.refused==file.is_file()==(error is not None)==(result is None)
    stage=None
    if fail:
        prior=sha(file)
        report=t.lp.read(file)
        stage=report['stage']
        assert report['prior']==previous and not report['accepted'] and not report['requested']
        assert report['reason']==error and report['ms']==t.T and report['observations']['raw']==raw
        assert report['observations']['pending'] and rt.plan is None and not rt.pending_plans and not rt.compute_results
        assert stage==('raw' if point.startswith('pre') else
               'pending-output-at-frame-end' if point=='at_drain' else 'pending-output-after-spin')
        rows=report['rejected_outputs']
        comparison=dict(lp_restart=dict(phase='starting',receipt=None,graph=report['observations']),wire=rows)
        assert not t.replay_offline(comparison)
        try:
            r.step(rt)
        except ValueError as exc:
            assert '已拒绝' in str(exc)
        else:
            raise AssertionError('拒绝后再次执行')
        assert sha(file)==prior and list(rt.run_dir.iterdir())==[file]
    else:
        assert t.replay_offline(result) and not file.exists() and r.held is None
        assert bool(result['lp_restart']['graph']['pending'])==expected_pending
        assert ('confirmed_endpoints' in events)==(not expected_pending)
        rows=result['wire']
        if topics:
            assert bool(rt.pending_plans or rt.compute_results or rt.plan)
    assert set(rows)==set(topics)
    for i,k in enumerate(topics,1):
        row,=rows[k]
        assert row['sequence']==i and row['source']=='S.rx' and row['type']==t.identity.TYPES[k]
        assert row['observed_sdk_ms']==(t.PREVIOUS if point.startswith('pre') else t.T)
        assert zlib.decompress(base64.b64decode(row['cdr_zlib'],validate=True))==received[k][1]
        if k==t.U and not wire_only:
            assert row['publishers_at_callback']
    return dict(graph=mode,point=point,topics=topics,wire_only=wire_only,refused=fail,
                checked_prior=previous is not None,stage=stage,verified_payloads=len(rows),agrees_with_audit=True)


def inspect():
    cases=[]
    with TemporaryDirectory(prefix='guard-only-',dir=HERE) as directory:
        tmp=Path(directory)
        t=load_trial(tmp)
        def run(*args,**kw):
            cases.append(check(t,tmp/('case-'+str(len(cases))),*args,**kw))
        for mode in ('trajectory','result','input','named'):
            run(mode,'none',())
            for point in ('pre_spin','pre_drain','post_spin','post_drain','at_drain'):
                for topics in ((t.U,),(t.V,),(t.U,t.V),(t.V,t.U)):
                    run(mode,point,topics)
            if mode!='named':
                run(mode,'at_drain',(t.U,t.V),wire_only=True)
    assert len(cases)==87 and sum(v['refused'] for v in cases)==63
    assert not tmp.exists() and all(sha(SOURCE/f)==before for f,(before,_) in FILES.items())
    return dict(diagnostic_only=True,allow_continue=False,signed_off=False,installed=False,
                real_vehicle=False,patch_sha256=PATCH,files=FILES,count=len(cases),
                refused=sum(v['refused'] for v in cases),unchanged_controls=sum(not v['refused'] for v in cases),
                mismatches=0,cases=cases)


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
