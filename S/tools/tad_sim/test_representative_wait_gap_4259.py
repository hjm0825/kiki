"""仅用合成前缀核 4259 旁证。原窗口必须仍拒绝，不补出最后一轮。"""
from copy import deepcopy
from types import SimpleNamespace as NS

import pytest

from formal import digest
from probes import representative_wait_missing as stopped
from probes.formal_block_check import COUNT
from representative_wait_recovery import BY_SLOT, TERMINAL
from representative_wait_window import CODE, partition


def sample():
    def cycle(n):
        def line(k,text):
            return f'I1226 17:07:26.{n:06d} 42 move_base.cpp:{k}] {text}\n'.encode()
        return (line(3226,'compute_velocity_command:0 setlimitok:1')+line(3227,'error_code:4')
                +line(3274,'error_obstacle_stop')+
                (line(3299,'sleep 0 of 5000 seconds, and replan globalpath') if n==1 else b''))
    glog=cycle(1)+cycle(2)
    body=b''.join(b'[move_base-3] '+q for q in glog.splitlines(True))
    return body+b'other thread shutdown\n',glog,len(body)


def test_original_partition_must_still_reject_and_no_branch_may_be_after_cut():
    raw,glog,offset=sample()
    waiting=NS(finish=lambda _:partition(raw,glog,offset),tail=None)
    stopped.terminal_rejection(waiting,None)
    with pytest.raises(ValueError,match=TERMINAL.WARNING):
        waiting.finish(None)
    native,rows=stopped.check_lines(raw,glog,offset)
    assert len(native)==len(rows)==7 and rows[-1][2]==3274
    earlier=raw.index(b'[move_base-3]',raw.index(b'sleep 0'))
    for attempt in (NS(finish=lambda _:partition(raw,glog,earlier),tail=None),
                    NS(finish=lambda _:partition(raw,glog,offset-1),tail=None),
                    NS(finish=waiting.finish,tail={'after_calls':1})):
        with pytest.raises(ValueError,match='4259'):
            stopped.terminal_rejection(attempt,None)
    for bad in ((raw,glog,earlier),(raw,glog.replace(b'error_code:4',b'error_code:0'),offset)):
        with pytest.raises(ValueError):
            stopped.check_lines(*bad)


def prefix():
    raw,glog,off=sample()
    _,rows=stopped.check_lines(raw,glog,off)
    items=[dict(frame_ms=100,stamp_ms=50,sequence=4,monotonic_ns=240,payload_sha256=digest('4'))]
    control=stopped.unmatched(rows,[(4,3,230)],items)
    def received(seq):
        q=dict(source_timestamp_ns=4000+seq,received_timestamp_ns=4010+seq,
               publication_sequence_number=None,take_mono_ns=195+seq*10,take_wall_ns=4020+seq,
               round=31,phase='pre',timeout_ns=1000,round_started_ns=210,round_wall_ns=4000,
               round_clock_end_ns=211,sim_ms=100)
        row=dict(sequence=seq,monotonic_ns=200+seq*10,observed_sdk_ms=50.,source='S.monitor',
                 clock='raw_only',clock_origin_ms=1000,sdk_ms=None,ros_ns=None,cdr_zlib=str(seq),q26_observer=q)
        return row,100,200,260
    return control,{CODE:[received(3)],COUNT:[received(4)]},items


def test_terminal_prefix_uses_only_received_events_and_binds_payload_and_time():
    control,wire,items=prefix()
    before=deepcopy((control,wire,items))
    evidence,order,offsets=stopped.terminal_prefix(control,wire,items)
    assert len(control)==2 and len(items)==1 and (control,wire,items)==before
    assert order==dict(error_first=1,same_frame=1,min_ns=10,max_ns=10)
    assert offsets==[3789,3790]*2
    # 合成前缀即使形状正确，也不能冒充冻结原件的独立核验摘要。
    with pytest.raises(ValueError,match='独立源时'):
        stopped.terminal_bounds(None,TERMINAL,260,wire,control,items,{})
    for mutation in (dict(take_wall_ns=4025),dict(publication_sequence_number=15)):
        changed=deepcopy(wire)
        changed[CODE][0][0]['q26_observer'].update(mutation)
        assert stopped.terminal_prefix(control,changed,items)[0]!=evidence


def test_bad_cycle_frame_observer_or_invented_terminal_messages_are_rejected():
    control,wire,items=prefix()
    def bad(stream=wire,counts=items,cycles=control):
        with pytest.raises(ValueError,match='4259'):
            stopped.terminal_prefix(cycles,stream,counts)
    bad({**wire,CODE:wire[CODE]*2})
    bad({**wire,COUNT:wire[COUNT]*2},items*2)
    bad(cycles=control[:1])
    bad(counts=[dict(items[0],frame_ms=150)])
    bad(counts=[dict(items[0],payload_sha256=digest('different'))])
    for patch in (dict(source_timestamp_ns=4003),dict(received_timestamp_ns=4000),
                  dict(round=32),dict(sim_ms=150),dict(take_mono_ns=241)):
        changed=deepcopy(wire)
        changed[COUNT][0][0]['q26_observer'].update(patch)
        bad(changed)
    for patch in (dict(sequence=2),dict(monotonic_ns=260),dict(source='synthetic'),
                  dict(observed_sdk_ms=150),dict(cdr_zlib='wrong')):
        changed=deepcopy(wire)
        changed[COUNT][0][0].update(patch)
        bad(changed)


def test_4259_evidence_cannot_be_used_for_a_different_run(monkeypatch):
    import representative_cases
    assert BY_SLOT[4259] is TERMINAL
    monkeypatch.setattr(representative_cases,'active_row',lambda _: {})
    run=NS(run_id='other',manifest={'campaign':{'slot':4259}})
    with pytest.raises(ValueError,match='运行号不符'):
        stopped.stopped_trace(run,TERMINAL)
