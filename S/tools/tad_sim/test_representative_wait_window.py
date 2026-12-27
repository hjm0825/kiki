"""分支数多于报文时，实际字节边界、原件和时钟均须单独核准。"""
from datetime import datetime
import json

import pytest

from representative_wait_window import partition,cycles,wall_window,align,ZONE
from representative_wait_window import monitor_offsets,check_offsets,verify_after


def cycle(t,idx):
    def row(src,msg):
        return f'I1225 17:29:07.{t:06d} 1 move_base.cpp:{src}] {msg}\n'.encode()
    return (row(3226,'compute_velocity_command:0 setlimitok:1')+row(3227,'error_code:4')
            +row(3274,'error_obstacle_stop')+(row(3299,'sleep 0 of 5000 seconds, and replan globalpath')
                                            if not idx else b''))


def sources():
    pre=cycle(233557,0)
    post=cycle(334049,1)
    def echo(rows):
        return b''.join(b'[move_base-3] '+r for r in rows.splitlines(True))
    before,after=echo(pre),echo(post)
    return before+after,pre+post,len(before)


def test_boundary_requires_actual_byte_match_and_both_clocks():
    native,glog,cut=sources()
    a,b=partition(native,glog,cut)
    pre,post=cycles(a),cycles(b)
    assert pre[0]['sleep'] and not post[0]['sleep']
    t=int(datetime(2026,12,25,17,29,7,tzinfo=ZONE).timestamp())
    anchors=[dict(wall=t,ns=101),dict(wall=t,ns=202)]
    assert wall_window(anchors,310000000,a,b)[1] < t*10**9+334049000
    for when in [334049000,334250000,230000000]:
        with pytest.raises(ValueError):
            wall_window(anchors,when,a,b)
    with pytest.raises(ValueError):
        wall_window(anchors[:1],310000000,a,b)
    with pytest.raises(ValueError):
        partition(native,glog,cut-1)
    with pytest.raises(ValueError):
        partition(native,glog.replace(b'334049',b'334058'),cut)
    with pytest.raises(ValueError):
        partition(native,native,cut)
    with pytest.raises(ValueError):
        cycles(a[:-2])
    with pytest.raises(ValueError):
        cycles(a[-2:]+b)


def test_matching_counts_without_matching_receive_order_or_error_codes_fail():
    native,glog,cut=sources()
    a,b=partition(native,glog,cut)
    rows=cycles(a)+cycles(b)
    errors=[(4,101,13),(4,103,15)]
    counts=[dict(sequence=102,monotonic_ns=14),dict(sequence=104,monotonic_ns=16)]
    align(rows,errors,counts)
    for e,c in [(errors,counts[:1]),(errors[:1],counts),([(0,101,13),errors[1]],counts),
                (errors,[dict(counts[0],sequence=103),counts[1]]),
                (errors,[counts[0],dict(counts[1],monotonic_ns=15)]),(errors[::-1],counts)]:
        with pytest.raises(ValueError):
            align(rows,e,c)


def test_monitors_span_end_and_midrun_clock_step_cannot_hide_a_branch(tmp_path):
    t=int(datetime(2026,12,25,17,29,7,tzinfo=ZONE).timestamp())*10**9
    stamp=310000000
    for name,clock in (('pressure','mono_ns'),('native-waits','monotonic_ns')):
        path=tmp_path/name/'12-run.json'
        path.parent.mkdir()
        doc=dict(stage=tmp_path.name,slot=12,token='run',columns=[clock,'wall_ns'],
                 samples=[[n,t+n] for n in [1,150000000,330000000]])
        path.write_text(json.dumps(doc))
    before,after=partition(*sources())
    def check():
        offsets=monitor_offsets(tmp_path,12,'run',stamp)
        return check_offsets(stamp,offsets,before,after)
    assert check()==[stamp+t]*2
    doc['samples'][1][1]+=25000000
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError,match='末帧时序'):
        check()
    doc['samples'][1][1]-=25000000
    for changes in [dict(samples=doc['samples'][:2]),dict(samples=doc['samples'][::-1]),
                    dict(slot=13),dict(token='other'),dict(stage='old'),dict(columns=['wall_ns','mono_ns'])]:
        path.write_text(json.dumps(dict(doc,**changes)))
        with pytest.raises(ValueError,match='双路时钟'):
            check()
    path.unlink()
    with pytest.raises(FileNotFoundError):
        check()


def test_archived_tail_rechecked_against_both_clocks():
    from representative import EVIDENCE,ROOT,read
    out=ROOT/'runs/s-q11-dpi40csk'
    token=read(out/'verified/replay-4246.json')['token']
    waiting=read(EVIDENCE/'wait-count-4246.json')['details']['waiting']
    assert verify_after(out,4246,token,waiting)==[1798190947310412724,1798190947310428993]
    changed=dict(waiting['after_frame'],tail_sha256='f'*64)
    with pytest.raises(ValueError,match='日志原件变化'):
        verify_after(out,4246,token,dict(waiting,after_frame=changed))
