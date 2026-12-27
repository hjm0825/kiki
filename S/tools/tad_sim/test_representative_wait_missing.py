"""4249 和 4255 只读补封的局部反例。合成日志与内存台账，不启动运行或使用正式录制。"""
from contextlib import closing
import sqlite3
from types import SimpleNamespace

import pytest

from formal import BATCH
from probes import representative_wait_missing as stopped
from representative_business_findings import WaitSequence
from representative_wait_recovery import BY_SLOT, CASES, MISSING, REPEAT
from representative_wait_window import partition


def logs():
    def cycle(i):
        def line(k, msg):
            return f'I1226 11:38:15.{i:06d} 42 move_base.cpp:{k}] {msg}\n'.encode()
        if not i:
            return line(3226,'compute_velocity_command:1 setlimitok:1')+line(3227,'error_code:0')
        return (line(3226,'compute_velocity_command:0 setlimitok:1')+line(3227,'error_code:4')
                +line(3274,'error_obstacle_stop')
                +(line(3299,'sleep 0 of 5000 seconds, and replan globalpath') if i==1 else b''))
    def mirror(block):
        return b''.join(b'[move_base-3] '+q for q in block.splitlines(True))
    prefix=cycle(0)+cycle(1)+cycle(2)
    last=cycle(3)
    body=mirror(prefix+last)
    return body+b'[WARNING] [launch]: shutdown\n',prefix+last,len(body),len(mirror(prefix))


def test_last_whole_cycle_is_read_and_never_accepted_as_after_frame():
    raw,glog,offset,earlier=logs()
    native,rows=stopped.check_lines(raw,glog,offset)
    assert len(native)==len(rows)==12 and rows[-1][2]==3274
    with pytest.raises(ValueError):
        partition(raw,glog,offset)
    before,after=partition(raw,glog,earlier)
    assert len(before)==9 and len(after)==3
    for bad in [(raw,glog,earlier),(raw,glog,offset-1),(raw,glog[:-1],offset),
                (raw,glog.replace(b'000003',b'000004'),offset),
                (raw[:offset]+b'other\n'+raw[offset:],glog,offset+6)]:
        with pytest.raises(ValueError):
            stopped.check_lines(*bad)


def test_single_unread_cycle_needs_the_exact_observed_prefix():
    raw,glog,offset,cut=logs()
    errors=[(0,1,101),(4,2,102),(4,4,104)]
    items=[dict(sequence=i,monotonic_ns=100+i) for i in (3,5)]
    native,rows,tail=stopped.unread_lines(raw,glog,cut,errors,items)
    assert len(native)==len(rows)==12 and native[-1][0]==12
    assert tail==dict(read_rows=9,unread_rows=3,cycles=1,waiting=1,first_glog_line=10,last_glog_line=12)
    for bad in ((raw,glog,offset,errors,items),(raw,glog,cut-1,errors,items),
                (raw,glog,cut,errors[:-1],items),(raw,glog,cut,errors,items[:-1]),
                (raw,glog,cut,errors+[(4,6,106)],items),
                (raw,glog.replace(b'000003',b'000004'),cut,errors,items)):
        with pytest.raises(ValueError):
            stopped.unread_lines(*bad)


def test_q26_result_is_checked_before_wait_matching():
    from representative_business_findings import Findings
    sample=SimpleNamespace(clause='Q26.1')
    for bad in (dict(second=None),dict(result_unrecorded=False),
                *(dict(second=None,result_unrecorded=value) for value in (True,0,None,'false'))):
        with pytest.raises(ValueError,match='动作结果未落盘'):
            Findings.wait(sample,{'wait_terminal_drain':bad},None)


def test_3801_reversed_receipt_is_only_a_description_and_does_not_pass_alignment():
    from representative_wait_window import align
    prefix=[dict(code=0,wait=None),dict(code=4,wait=22),dict(code=4,wait=23)]
    errors=[(0,10,101),(4,15,151),(4,20,201)]
    frames=[250,300,300]
    items=[dict(sequence=12,monotonic_ns=141,frame_ms=300),dict(sequence=17,monotonic_ns=181,frame_ms=300)]
    assert stopped.reverse_pairs(prefix,errors,frames,items)==dict(wait_first=2,same_frame=2,min_ns=10,max_ns=20)
    with pytest.raises(ValueError,match='等待回调早于错误码'):
        align(prefix,errors,items)
    for err,times,received in ((errors[:2],frames,items),(errors,frames,items[:1]),
            (errors,[250,300,350],items),([errors[0],(0,15,151),errors[2]],frames,items),
            (errors,frames,[items[0],dict(items[1],sequence=14)]),
            (errors,frames,[items[0],dict(items[1],monotonic_ns=151)]),
            (errors,frames,[dict(items[0],sequence=16),items[1]])):
        with pytest.raises(ValueError):
            stopped.reverse_pairs(prefix,err,times,received)


def test_check_drain_rejects_activity_outside_receipt_and_unexpected_pair():
    d=dict(ms=182250,dispatch_ms=2250,offset_before=9,offset_after=31,
           sequence_before=100,sequence_after=108,start_ns=41,end_ns=51)
    prev=dict(sim_ms=182200,planning_log_read={'offset':9},monotonic_ns=3,wire_status={'last_sequence':80})
    rows=[dict(sequence=i+101,monotonic_ns=42+i,observed_sdk_ms=182250,source='S.monitor') for i in range(8)]
    f=dict(sim_ms=182250,planning_log_read={'offset':31},monotonic_ns=53,wire_status={'last_sequence':108},
           wait_terminal_drain=d,wire={'/vehicle/state':rows})
    assert stopped.drain_receipt(prev,f)==d
    for bad in (dict(f,wire={'/obstime_count':rows}),dict(f,wire={'/nav_error_code':rows}),
                dict(f,wire={'/vehicle/state':rows[:-1]}),dict(f,monotonic_ns=51),
                dict(f,wait_terminal_drain=dict(d,end_ns=48)),
                dict(f,wait_terminal_drain=dict(d,offset_before=10)),
                dict(f,wait_terminal_drain=dict(d,sequence_before=99))):
        with pytest.raises(ValueError):
            stopped.drain_receipt(prev,bad)


def test_one_unmatched_closing_cycle_never_fills_observed_callbacks():
    _,rows=stopped.check_lines(*logs()[:3])
    errors=[(0,1,101),(4,2,102),(4,4,104)]
    items=[dict(sequence=n,monotonic_ns=100+n,stamp_ms=100) for n in (3,5)]
    result=stopped.unmatched(rows,errors,items)
    assert len(result)==4 and len(items)==2 and len(errors)==3 and result[-1]['code']==4
    # 正常路径即使出现同样缺口，也不能走本次旁证分支。
    with pytest.raises(ValueError,match='缺少对应消息'):
        WaitSequence.finish(SimpleNamespace(items=items,indices=[1,2,3]))
    for bad in [(rows[:-1],errors,items),(rows[:-3],errors,items),
                (rows,errors[:-1],items[:-1]),(rows,errors,items[:-1]),
                (rows,[(4,1,101),*errors[1:]],items),
                (rows,errors,[items[0],dict(items[1],sequence=4)]),
                (rows,errors,[dict(items[0],monotonic_ns=104),items[1]]),
                (rows,errors+[(4,6,106)],items+[dict(items[-1],sequence=7,monotonic_ns=107)])]:
        with pytest.raises(ValueError):
            stopped.unmatched(*bad)


def test_only_received_source_stamps_inside_the_stop_count(monkeypatch):
    items=[dict(stamp_ms=40000,frame_ms=40900),dict(stamp_ms=40900,frame_ms=40950),
           dict(stamp_ms=182200,frame_ms=182250)]
    groups=[dict(calls=4)]
    def inspect(run,observed,branches):
        assert observed is items and branches is groups
        return dict(calls=len(observed),logged=branches[0]['calls'])
    monkeypatch.setattr(stopped,'missing',inspect)
    audit=SimpleNamespace(recording=None,waiting=SimpleNamespace(items=items,groups=groups),
                          stops=[dict(confirmed=40850)],notes=[],data={})
    assert stopped.StopFindings.blockage(audit) is None
    w=audit.data['waiting']
    assert (w['calls'],w['logged'])==(3,4) and audit.notes==[MISSING.NOTE]
    assert w['stopped']==[dict(stop=0,start=40850,first=40900,last=182200,calls=2,branch=None)]


def test_supplement_is_neither_a_trigger_verdict_nor_an_after_frame_tail():
    data=dict(triggered=None,business_metrics={})
    last=dict(sequence=117322,monotonic_ns=1778781371435)
    wait=dict(cycles=1801,errors=1800,logged=1424,calls=1423,offset=5343787,
              stamp=1778857293457,end_ms=182300,last=last,missing_callbacks=dict(errors=1,waiting=1))
    groups=[dict(calls=1424)]
    MISSING.verify_counts(data,wait,groups)
    for bad in (dict(data,triggered=False),dict(data,triggered=True),dict(data,business_metrics={'wait':142})):
        with pytest.raises(ValueError):
            MISSING.verify_counts(bad,wait,groups)
    for changes in (dict(after_frame={'after_calls':1}),dict(calls=1424),dict(errors=1801),
                    dict(missing_callbacks={'errors':0,'waiting':1}),dict(offset=5343786),
                    dict(stamp=1778857293456),dict(last=dict(last,sequence=117321))):
        with pytest.raises(ValueError):
            MISSING.verify_counts(data,dict(wait,**changes),groups)


def test_missing_repair_preserves_the_seven_diagnostic_slots():
    assert BY_SLOT[4249] is CASES['s-q11-ja4qo03i'] is MISSING
    with closing(sqlite3.connect(':memory:')) as db:
        db.executescript('''
            CREATE TABLE slots(batch,cid,slot,kind,rep,side,result);
            CREATE TABLE retests(original,slot);
            CREATE TABLE formal_repairs(original,retry);
        ''')
        def insert(n,kind,rep,pending=False):
            db.execute('INSERT INTO slots VALUES (?,?,?,?,?,0,?)',
                       (BATCH,MISSING.CID,n,kind,rep,None if pending else 'locked'))
        def repair(parent,n,rep,pending=False):
            insert(n,'retest',rep,pending)
            db.execute('INSERT INTO retests VALUES (?,?)',(parent,n))
            db.execute('INSERT INTO formal_repairs VALUES (?,?)',(parent,n))
        for i in range(1,4):
            insert(3681+i,'original',i)
        for i in range(1,8):
            insert(4247+i,'diagnostic',i,i>2)
        for i,parent in enumerate((3682,4245,4246),1):
            repair(parent,4244+i,i)
        MISSING.slots(db,projected=False)
        repair(4249,4255,4,True)
        MISSING.slots(db,projected=True)
        with pytest.raises(ValueError):
            MISSING.slots(db,projected=False)
        db.execute('UPDATE formal_repairs SET original=4248 WHERE retry=4255')
        with pytest.raises(ValueError):
            MISSING.slots(db,projected=True)
        db.execute('UPDATE formal_repairs SET original=4249 WHERE retry=4255')
        db.execute("UPDATE slots SET result='locked' WHERE slot=4255")
        REPEAT.slots(db,projected=False)
        repair(4255,4256,5,True)
        REPEAT.slots(db,projected=True)
        db.execute('UPDATE formal_repairs SET original=4249 WHERE retry=4256')
        with pytest.raises(ValueError):
            REPEAT.slots(db,projected=True)


def test_only_one_priority_retest_and_five_pending_diagnostics():
    pending=[n+i for n in (3703,3715,3799,3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
    ticket=dict(queue=[*pending,*range(4248,4255)],stage_index=2,next=4248)
    starts={4248:'prior',4249:MISSING.TOKEN}
    q=[4255,*pending,*range(4250,4255)]
    after=dict(queue=q,next=4255,full_plan_next=4255,stage_index=2,new_rechecks=[],
               pending_originals=pending,available_originals=pending)
    MISSING.check_queue(ticket,after,starts,520)
    for changes in (dict(queue=q[:-1]),dict(queue=q+[4255]),dict(queue=[*q[1:],4255]),
                    dict(new_rechecks=[4255]),dict(full_plan_next=4250)):
        with pytest.raises(ValueError):
            MISSING.check_queue(ticket,dict(after,**changes),starts,520)
    with pytest.raises(ValueError):
        MISSING.check_queue(ticket,after,{4248:MISSING.TOKEN,4249:'prior'},520)


def test_another_slot_token_or_case_cannot_enter_the_4249_probe(monkeypatch):
    import representative_cases
    monkeypatch.setattr(representative_cases,'active_row',lambda m: {'clause':'Q26.1'})
    path=stopped.ROOT/'runs'/MISSING.SOURCE/'S/runs/tad-sim/runs'/MISSING.TOKEN
    for case,n,token in [(MISSING,4255,MISSING.TOKEN),(MISSING,4249,'different'),(BY_SLOT[4246],4249,MISSING.TOKEN)]:
        run=SimpleNamespace(run_id=token,path=path,manifest=dict(campaign={'slot':n},frame_count=3647))
        with pytest.raises(ValueError,match='4249 只读复核'):
            stopped.stopped_trace(run,case)


def test_4265_forensics_require_the_original_rejection_not_just_equal_totals():
    from representative_wait_window import align
    prefix=[dict(code=4,wait=True)]*3
    frames=[100,150,200]
    def wait(seq,frame):
        return dict(sequence=seq,monotonic_ns=seq*100,frame_ms=frame)
    errors=[(4,1,100),(4,2,200),(4,5,500)]
    items=[wait(3,150),wait(4,150),wait(6,200)]
    with pytest.raises(ValueError,match='等待到达顺序不符'):
        align(prefix,errors,items)
    result=stopped.interleaved_pairs(prefix,errors,frames,items)
    assert result['late_wait_cycles']==[1] and result['same_frame']==2
    assert result['first_conflict']==dict(frame_ms=150,error_sequence=2,wait_sequence=3,lead_ns=100)
    # 新录制若按序通过，绝不能被异常旁证入口收作另一份 4265。
    correct=[(4,1,100),(4,3,300),(4,5,500)]
    ordered=[wait(2,100),wait(4,150),wait(6,200)]
    align(prefix,correct,ordered)
    with pytest.raises(ValueError,match='4265 应保留原始窗口顺序核验失败'):
        stopped.interleaved_pairs(prefix,correct,frames,ordered)
    double=[wait(3,150),wait(6,200),wait(7,200)]
    assert stopped.interleaved_pairs(prefix,errors,frames,double)['late_wait_cycles']==[1,2]
    for bad in (items[1:], [items[0],items[0],items[2]], [wait(3,200),*items[1:]],
                [wait(3,150),wait(7,200),wait(8,200)]):
        with pytest.raises(ValueError,match='4265'):
            stopped.interleaved_pairs(prefix,errors,frames,bad)


def test_second_gap_needs_two_groups_and_a_separate_final_count():
    assert BY_SLOT[4255] is REPEAT is CASES['s-q11-a_2ivsov']
    data=dict(triggered=None,business_metrics={})
    groups=[dict(calls=2,logged=1),dict(calls=1421,logged=143)]
    wait=dict(missing_callbacks=dict(errors=1,waiting=1),cycles=1801,errors=1800,logged=1423,calls=1422,
              offset=5378934,transfer=dict(transferred=5378980),end_ms=182300,stamp=4036471894267,
              last=dict(sequence=117382,monotonic_ns=4036383067432),
              last_wait_wall_ns=1798258553802070000,last_count_wall_ns=1798258553802098000)
    REPEAT.verify_counts(data,wait,groups)
    for update in (dict(offset=5378980),dict(transfer=dict(transferred=5378934)),
                   dict(last_count_wall_ns=wait['last_wait_wall_ns']),dict(calls=1423),
                   dict(after_frame=dict(after_calls=1)),dict(errors=1801)):
        with pytest.raises(ValueError):
            REPEAT.verify_counts(data,dict(wait,**update),groups)
    for split in (groups[::-1],[dict(calls=1423,logged=144)]):
        with pytest.raises(ValueError):
            REPEAT.verify_counts(data,wait,split)
    for decision in (True,False):
        with pytest.raises(ValueError):
            REPEAT.verify_counts(dict(data,triggered=decision),wait,groups)


def test_second_gap_links_the_previous_retest_and_keeps_all_other_positions():
    pending=[n+i for n in (3703,3715,3799,3823,3850,3901,3919,3943,3973,4003,4021) for i in range(3)]
    rest=[*pending,*range(4250,4255)]
    ticket=dict(queue=[4255,*rest],stage_index=2,next=4255,wait_retry=4255)
    after=dict(queue=[4256,*rest],next=4256,full_plan_next=4256,stage_index=2,new_rechecks=[],
               pending_originals=pending,available_originals=pending)
    starts={4255:REPEAT.TOKEN}
    REPEAT.check_queue(ticket,after,starts,521)
    for bad in ([4255,*rest],[4256,*rest[1:]],[4256,*rest,4256],[*rest,4256]):
        with pytest.raises(ValueError):
            REPEAT.check_queue(ticket,dict(after,queue=bad),starts,521)
    for wrong in (dict(ticket,wait_retry=4249),dict(ticket,queue=[4255,*rest[:-1]])):
        with pytest.raises(ValueError):
            REPEAT.check_queue(wrong,after,starts,521)
