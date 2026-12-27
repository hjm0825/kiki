"""停派的判别、前缀边界与已保存的合成 DDS 对照。只读小文件，不读取实库。"""
from copy import deepcopy
import pytest

from review_index import HERE, read, digest
from wait_source_review import META
from wait_stop_4259 import partition_reason, prefix, CODE, WAIT, FILES, SLOT, STOPPED
from wait_terminal_probe import EXECUTOR


def lines(body):
    return (b'[move_base-1] '+body,body)


COMPUTE = b'I1226 17:07:26.399909 1547715 move_base.cpp:3226] compute_velocity_command:0 setlimitok:1\n'
CODE_4 = b'I1226 17:07:26.399927 1547715 move_base.cpp:3227] error_code:4\n'
TAIL = b'[INFO] exit\n'


@pytest.mark.parametrize('left,right,source,flags', [
    (lines(COMPUTE)[0],TAIL,COMPUTE,(False,True,False)),
    (TAIL,lines(COMPUTE)[0],COMPUTE,(True,False,False)),
    (lines(COMPUTE)[0],lines(CODE_4)[0],CODE_4+COMPUTE,(False,False,True)),
    (lines(COMPUTE)[0],TAIL,CODE_4,(False,True,True)),
    (lines(COMPUTE)[0],lines(CODE_4)[0],COMPUTE+CODE_4,(False,False,False)),
])
def test_combined_predicate(left,right,source,flags):
    v=partition_reason(left+right,source,len(left))
    assert (v['before_empty'],v['after_empty'],v['disagreement'])==flags


def test_partial_line_and_lost_prefix():
    with pytest.raises(ValueError):
        partition_reason(lines(COMPUTE)[0]+TAIL,COMPUTE,len(lines(COMPUTE)[0])-1)
    with pytest.raises(ValueError):
        partition_reason(COMPUTE+TAIL,COMPUTE,len(COMPUTE))


def fixture():
    branches, markers, errors, waits, wire = [], [], [], [], {CODE:[], WAIT:[]}
    for i in range(3):
        a=10000*(i+1)
        k=i+1
        markers.append(dict(cycle=k,code=4,before=True,begin_ns=a,end_ns=a+3000,line=k*4))
        branches.append(dict(cycle=k,code=4,index=i,lines=[(k*4,3226,a+3000),(k*4+2,3274,a+5000)]))
        if i==2:
            continue
        for name in (CODE, WAIT):
            seq=2*i+1+(name==WAIT)
            t=50*k
            frame=dict(sequence=seq,monotonic_ns=a+8000+(name==WAIT),frame_ms=t)
            (waits if name==WAIT else errors).append(dict(frame,branch_index=i,code=4))
            rec=dict(frame,observed_sdk_ms=t,cdr_zlib='payload',q26_observer=dict.fromkeys(META,None))
            rec['q26_observer']['source_timestamp_ns']=a+(2000 if name==CODE else 7000)
            wire[name].append((rec,t,a,a+9000))
    return branches,markers,errors,waits,wire


def test_identify_last_only():
    events,info=prefix(*fixture())
    assert len(events)==4 and info['missing_cycle']==3 and info['full_window_passed'] is False


@pytest.mark.parametrize('topic,i,bad', [
    (WAIT,0,27000), (WAIT,0,20000), (WAIT,1,16000), (CODE,1,12000), (CODE,1,23000), (CODE,0,None)
])
def test_repeated_values_do_not_prove_a_prefix(topic,i,bad):
    case=fixture()
    case[-1][topic][i][0]['q26_observer']['source_timestamp_ns']=bad
    with pytest.raises(ValueError):
        prefix(*case)


@pytest.mark.parametrize('problem', ['both', 'lost_wait', 'next_early', 'behind', 'source_ordinal'])
def test_no_rearrangement(problem):
    b,m,e,w,v=fixture()
    if problem=='both':
        b.pop()
        m.pop()
    elif problem=='lost_wait':
        w.pop()
        v[WAIT].pop()
    elif problem=='next_early':
        e[1]['sequence']=2
    elif problem=='behind':
        m[-1]['before']=False
    else:
        for i in range(2):
            v[CODE][i][0]['q26_observer']['publication_sequence_number']=10+i*2
    with pytest.raises(ValueError):
        prefix(b,m,e,w,v)


def test_snapshot_is_diagnostic_only():
    d=read(HERE/'wait-stop-4259.json')
    baseline=read(HERE/'wait-stopped-4259.json')
    assert d['slot']==SLOT and d['bindings_sha256']==digest(d['bindings'])==FILES
    assert d['stopped_sha256']==digest(baseline)==STOPPED
    assert d['allow_continue'] is False and d['unresolved'] is True and d['signed_off'] is False
    assert not d['observed_prefix']['full_window_passed'] and not d['status']['summary']
    assert d['missing']['wait_after_entry_published'] is d['missing']['attribution'] is None
    a=d['status']
    assert a['prior_used_ns']+a['posted_ns']-a['actual_started_ns']==a['spent_including_attempt_ns']==83064553991522
    assert a['remaining_ns']+a['spent_including_attempt_ns']==28*3600*10**9
    assert a['actual_records']==dict(original=306,diagnostic=163,retest=72)
    assert not a['charged_in_official_budget'] and a['tenth_check_due']==360


def projections(doc):
    assert doc['executor']==EXECUTOR and doc['rmw']=='rmw_fastrtps_cpp'
    assert doc['cross_process'] and doc['synthetic'] and doc['signed_off'] is False
    assert (doc['producer_depth'],doc['subscriber_depth'])==(1,100)
    results=[]
    for case in doc['cases']:
        left=case['final_started_ns']
        right=case['returned_ns']
        cut=case['cut_ns']
        assert left<=right<=cut
        order=[]
        assert len(case['observations'])==4
        for k in (CODE,WAIT):
            rows=[e for e in case['observations'] if e['topic']==k]
            assert [x['cycle'] for x in rows]==[1,2]
            order.append(sum(int(x['cut']) for x in rows))
            for i,e in enumerate(rows):
                x,y=e['tx']
                assert x<=e['source_ns']<=y and e['source_ns']<=e['received_ns']<=e['take_ns']
                assert e['sequence']==2*i+1+(k==WAIT) and (e['take_ns']<cut)==e['cut']
                if i:
                    assert (e['received_ns']<cut)==(case['mode']!='outside')
                    if case['mode']=='busy' or case['mode']=='split' and k==WAIT:
                        assert left<x<=y<right
                    if case['mode']=='after_snapshot':
                        assert right<x<=y<cut
        assert order==case['original'] and case['later']==[2-n for n in order]
        results.append((case['mode'],case['empty_rounds'],order,case['branch_counts']))
    return results


def test_two_process_trials():
    a,b=[read(HERE/f'stopped4259/probe-{k}.json') for k in (1,2)]
    assert a!=b and projections(a)==projections(b)==[
        ('early',0,[2,2],[7,0]),('busy',0,[1,1],[7,0]),('split',0,[2,1],[7,0]),
        ('after_snapshot',0,[1,1],[7,0]),('outside',0,[1,1],[4,3]),('busy',32,[1,1],[7,0])]
    broken=deepcopy(a)
    case=broken['cases'][1]
    case['observations'][1]['received_ns']=case['cut_ns']+1
    with pytest.raises(AssertionError):
        projections(broken)
