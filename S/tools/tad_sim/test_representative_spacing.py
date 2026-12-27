"""只用关闭副本的只读小凭证，验证前车结束和下一车采样互斥。"""
import json
from types import SimpleNamespace

import pytest

from formal import digest
from probes import representative_post as post, representative_run as cli, representative_server as server
from representative import ROOT, EVIDENCE, read
from representative_guard import events, usage


@pytest.fixture
def recorded(tmp_path):
    old=ROOT/'runs/s-q11-svbugocf'
    out=tmp_path/old.name
    evidence=tmp_path/'evidence'
    evidence.mkdir()
    ticket=read(old/'dispatch')
    token=read(old/'verified/replay-4120.json')['token']
    for name in ('verified/replay-4120.json','verified/position-4120.json','timing/4120.json','dispatch',
                 f'S/runs/tad-sim/runs/{token}/manifest.json'):
        target=out/name
        target.parent.mkdir(exist_ok=True,parents=True)
        target.write_bytes((old/name).read_bytes())
    (evidence/'log-receipt-4120.json').write_bytes((EVIDENCE/'log-receipt-4120.json').read_bytes())
    log=server.Journal(out)
    log.capacity=SimpleNamespace(evidence=evidence)
    log('开始',slot=4120,token=token)
    log('回读',slot=4120,token=token,audit='verified')
    log('归档对账',result=dict(completed=1,warning=''))
    return out,evidence,log,ticket,token


def test_wait_gate_stops_on_ambiguous_tail_before_next_car(recorded,monkeypatch):
    import representative_wait_window as window
    out,evidence,log,ticket,token=recorded
    pos=out/'verified/position-4120.json'
    replay=out/'verified/replay-4120.json'
    doc=read(pos)
    doc['result']['review']['details']['waiting']={'after_frame':{'stamp':123}}
    pos.write_text(json.dumps(doc))
    replay.write_text(json.dumps(dict(read(replay),proof=digest(doc))))
    post.complete(out,evidence,4120,token)
    def reject(root,slot,run,waiting):
        assert (root,slot,run,waiting['after_frame']['stamp'])==(out,4120,token,123)
        raise ValueError('两路时钟冲突')
    monkeypatch.setattr(window,'verify_after',reject)
    with pytest.raises(ValueError,match='两路时钟冲突'):
        server.wait_for_review(out,log,ticket,4120,lambda:None)
    assert events(out)[-1]['event']=='等待前车复核'


def test_wait_after_seal_before_next_probe(recorded,monkeypatch):
    out,evidence,log,ticket,token=recorded
    before=usage(events(out),0)
    def finish(seconds):
        assert events(out)[-1]['event']=='等待前车复核'
        assert not (out/'timing/4120.ready').exists()
        post.complete(out,evidence,4120,token)
    monkeypatch.setattr(server.time,'sleep',finish)
    seen=[]
    assert server.wait_for_review(out,log,ticket,4120,lambda: seen.append(1)) is None
    items=events(out)
    assert len(seen)>=3 and items[-1]['event']=='前车复核完成'
    assert items[-1]['proof']==digest(read(out/'timing/4120.ready'))
    assert usage(items,0)==before
    for order in [[0,2,1,3,4], [0,1,3,2,4], [0,1,2,3,3,4], [0,1,3,4], [0,2,3,4]]:
        with pytest.raises(ValueError):
            cli.verify_review_order(out,ticket,[items[i] for i in order],evidence)
    for event in ['派发预算','发车写盘检查','开始']:
        with pytest.raises(ValueError,match='前车尚未'):
            cli.verify_review_order(out,ticket,items[:-1]+[dict(event=event)],evidence)
    log('派发预算',slot=4117)
    cli.verify_review_order(out,ticket,events(out),evidence)
    with pytest.raises(FileExistsError):
        post.complete(out,evidence,4120,token)


@pytest.mark.parametrize('change',['slot','origin','token','timing','log','archive','position','mapping',
                                   'manifest','ticket','ready','missing','symlink'])
def test_wrong_receipt_prevents_dispatch(recorded,change):
    out,evidence,log,ticket,token=recorded
    post.complete(out,evidence,4120,token)
    ready=out/'timing/4120.ready'
    if change=='ticket':
        ticket['next']+=1
    elif change=='missing':
        (out/'verified/position-4120.json').unlink()
    elif change=='manifest':
        (out/'S/runs/tad-sim/runs'/token/'manifest.json').write_text('{}')
    elif change=='symlink':
        different=ready.with_suffix('.tmp')
        ready.rename(different)
        ready.symlink_to(different)
    else:
        path = {'timing':out/'timing/4120.json','log':evidence/'log-receipt-4120.json',
                'ready':ready,'position':out/'verified/position-4120.json'}.get(change,out/'verified/replay-4120.json')
        item=read(path)
        if change in ('slot','origin','archive'):
            item['entry'][change]='wrong'
        elif change=='mapping':
            item['mapping']['last']-=50
        elif change in ('timing','log'):
            item['other_field']=1
        else:
            item['token']='wrong'
        path.write_text(json.dumps(item))
    with pytest.raises((ValueError, FileNotFoundError)):
        server.wait_for_review(out,log,ticket,4120,lambda:None)
    assert events(out)[-1]['event']=='等待前车复核'


def test_pause_during_review_still_seals_last_car(recorded):
    out,evidence,log,ticket,token=recorded
    assert server.wait_for_review(out,log,ticket,4120,lambda:'收到暂停')=='收到暂停'
    log('暂停',reason='收到暂停')
    with pytest.raises(FileNotFoundError):
        cli.verify_review_order(out,ticket,events(out),evidence)
    post.complete(out,evidence,4120,token)
    cli.verify_review_order(out,ticket,events(out),evidence)


def test_review_times_out_and_does_not_trigger_next_write_probe(recorded,monkeypatch):
    out,evidence,log,ticket,token=recorded
    mono=iter([0,301])
    monkeypatch.setattr(server.time,'monotonic',lambda:next(mono))
    with pytest.raises(ValueError,match='复核超时'):
        server.wait_for_review(out,log,ticket,4120,lambda:None)
    assert events(out)[-1]['event']=='等待前车复核'


def test_monitor_exit_while_waiting_halts_even_if_ready(recorded,monkeypatch):
    out,evidence,log,ticket,token=recorded
    post.complete(out,evidence,4120,token)
    cli.write(out/'watch.json',dict(alive=['native','pressure','audit'],ticket=digest(ticket),
                                    ns=server.time.monotonic_ns()))
    with pytest.raises(RuntimeError,match='监测中断'):
        server.wait_for_review(out,log,ticket,4120,lambda:server.permit(out,ticket,0))
    assert events(out)[-1]['event']=='等待前车复核'


def test_hold_until_incident_resolution(recorded):
    out,evidence,log,ticket,token=recorded
    post.complete(out,evidence,4120,token)
    server.wait_for_review(out,log,ticket,4120,lambda:None)
    items=events(out)
    items[2]['result']['warning']='运动中拒控或任务错配'
    extras=[dict(event=k,slot=4120) for k in ('拒控留档','复核后复测')]
    fake=items[:3]+extras+items[3:]
    cli.verify_review_order(out,ticket,fake,evidence)
    for change in [extras[:1],extras[1:],extras[::-1],[dict(extras[0],slot=4121),extras[1]]]:
        with pytest.raises(ValueError):
            cli.verify_review_order(out,ticket,items[:3]+change+items[3:],evidence)


def test_incomplete_replay_or_sampling_never_satisfies_post(recorded):
    out,evidence,log,ticket,token=recorded
    assert not post.inputs_complete(out,4120,token)
    for name in ('pressure','native-waits'):
        (out/name).mkdir()
        file=out/name/f'4120-{token}.json'
        file.write_bytes(b'{"x":"\xe7')
        assert not post.inputs_complete(out,4120,token)
        file.write_bytes(b'{"x":')
        assert not post.inputs_complete(out,4120,token)
        file.write_text('{}')
    assert post.inputs_complete(out,4120,token)
    (out/'verified/replay-4120.json').write_bytes(b'{')
    assert not post.inputs_complete(out,4120,token)


def test_post_waits_for_recovery_and_never_needs_another_start(tmp_path,monkeypatch):
    root=tmp_path/'S/runs/isolated'
    root.mkdir(parents=True)
    ev=tmp_path/'openspec/changes/adapt-s-for-p1-baseline/evidence/formal'
    ev.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(post.os,'nice',lambda *_:None)
    calls=[]
    monkeypatch.setattr(post.time,'sleep',lambda *_:None)
    monkeypatch.setattr(post,'inputs_complete',lambda *_:True)
    monkeypatch.setattr(post,'audit',lambda *args:calls.append('audit'))
    monkeypatch.setattr(post,'complete',lambda *args:calls.append('publish'))
    old=dict(event='回读',slot=4115,token='abc')
    def journal(_):
        for name in ('回读','归档对账','拒控留档','复核后复测','等待前车复核','暂停'):
            calls.append(name)
            yield [old] if name=='回读' else [old,dict(old,event=name)]
    stream=journal(root)
    monkeypatch.setattr(post,'events',lambda _:next(stream))
    post.follow(root,ev)
    assert calls==['回读','归档对账','拒控留档','复核后复测','等待前车复核','audit','publish','暂停']


def test_prior_closure_both_regular_and_incident_proofs_remain_usable():
    out=ROOT/'runs/s-q11-gdiqheyv'
    ticket=read(out/'dispatch')
    assert ticket['support']['post']!=cli.SUPPORT['post']
    cli.support(out/'S',ticket['support'])
    for n in (4115,4118,4119):
        replay=read(out/'verified'/f'replay-{n}.json')
        proof=post.receipt(out,EVIDENCE,ticket,n,replay['token'])
        assert proof['manifest']==replay['entry']['manifest']
