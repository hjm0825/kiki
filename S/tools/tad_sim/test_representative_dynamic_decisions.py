"""用可追溯序号检查跳过、无效、重复和撤销停车。"""
from types import SimpleNamespace

from representative_dynamic_decisions import Observed,release


def test_repeated_callback_is_not_a_new_follow_decision():
    received=Observed()
    def log(ms,seq,**changes):
        info=dict(decision_sequence=seq,decision_valid=True,behavior_type=2,need_stop=False,
                  target_obstacle_id='7',source_trajectory_stamp_ns=12000,decision_reason='follow',target_speed=.6)
        return received.accept(ms,dict(sequence=ms+1,observed_sdk_ms=ms),SimpleNamespace(**dict(info,**changes)))
    assert log(0,1) and not log(50,1) and log(100,2)
    assert received.duplicates==1 and not received.gaps
    assert not log(150,2,target_obstacle_id='8')
    assert log(200,4) and not log(250,1)
    assert len(received.gaps)==3 and received.summary()['unique']==3


def evidence(actions):
    prefix='local_decision_node/dynamic_decision.'
    params={prefix+'stop_release_confirm_cycles':3,prefix+'authoritative_obstacle_behavior':True}
    cycles=[]
    replies={}
    samples={}
    n=0
    for i,action in enumerate(actions):
        if action=='SKIP':
            cycles.append(dict(dynamic_called='0'))
            continue
        n+=1
        reason='authoritative_dynamic:'+('stop_release_hold:empty' if action=='HOLD' else action)
        stop=action in ('STOP','HOLD')
        row=dict(dynamic_called='1',raw_valid='0' if action=='BAD' else '1',seq=str(n),reason=reason,
                 raw_action='KEEP' if action=='HOLD' else action,final_action='3' if stop else '1',
                 final_stop='1' if stop else '0')
        cycles.append(row)
        replies[n]=dict(valid=True,reason=reason,action=int(row['final_action']),stop=stop,
                        ms=i*100+50,observed=i*100+50,target='7' if stop else '')
        samples[n]=dict(sample_ms=i*100,status='已核对',ids=['7'])
    return cycles,replies,samples,params


def test_stop_release_counts_valid_results_and_restarts_on_new_stop():
    data=evidence(['STOP','HOLD','STOP','HOLD','SKIP','BAD','HOLD','KEEP'])
    result=release(*data)
    assert result['verified']
    assert [e['clear'] for e in result['events']]==[0,1,0,1,2,3]
    assert result['counts']['invalid']==result['counts']['skipped']==1
    assert result['events'][-1]['receipt']['ms']==750
    data[1][7]['reason']='new'
    assert not release(*data)['verified']


def test_no_release_credit_for_early_motion_or_missing_entries():
    for sequence in (['STOP','HOLD','KEEP'],['STOP','BAD','HOLD','HOLD'],['KEEP'],['SKIP']):
        assert not release(*evidence(sequence))['verified']
    for index in range(3):
        data=evidence(['STOP','HOLD','HOLD','KEEP'])
        data[index].pop(2)
        assert not release(*data)['verified']
    cycles,received,samples,params=evidence(['STOP','HOLD','HOLD','KEEP'])
    assert not release(cycles,received,samples,{})['verified']
    samples[2]['status']='缺输入日志'
    assert not release(cycles,received,samples,params)['verified']


def test_stop_target_updates_and_source_clock_are_independent_of_follow():
    cycles,replies,samples,params=evidence(['STOP','STOP','HOLD','HOLD','KEEP'])
    replies[1]['target']='9'
    result=release(cycles,replies,samples,params)
    assert result['verified'] and result['events'][-1]['held_by']==dict(
        seq=2,ms=150,source_ms=100,target='7',in_source=True)
    replies[3]['target']='9'
    assert not release(cycles,replies,samples,params)['verified']
    replies[3]['target']='7'
    samples[2]['ids']=[]
    assert not release(cycles,replies,samples,params)['events'][-1]['held_by']['in_source']
    samples[2]['sample_ms']=200
    assert not release(cycles,replies,samples,params)['verified']
