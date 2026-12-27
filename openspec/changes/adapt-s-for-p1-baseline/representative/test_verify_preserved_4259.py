"""只用内存和临时文件验证停派复核，不读正式库或实录。"""
import json
import sys

import pytest

import verify_preserved_4259 as v


def test_document_bytes_and_location(tmp_path):
    p=tmp_path/'evidence'
    p.write_bytes(b'{}')
    h=v.sha(b'{}')
    assert v.checked(p,h)==b'{}'
    q=tmp_path/'alias'
    q.symlink_to(p)
    with pytest.raises(ValueError):
        v.checked(q,h)
    p.write_bytes(b'{}\n')
    with pytest.raises(ValueError):
        v.checked(p,h)


@pytest.mark.parametrize('problem',[None,'boot','begin','drift','pause','original','elapsed','ticket'])
def test_original_start_and_supplement_are_distinct(monkeypatch,problem):
    from representative_wait_recovery import TERMINAL as f
    t=dict(boot=dict(id='boot'),used_ns=82813997307830)
    end=100+250556683692
    log=[dict(event='派发预算',head=v.stop.HEAD,completed=359),dict(event='发车写盘检查'),
         dict(event='开始',slot=v.SLOT,token=v.TOKEN,ns=100),
         dict(event='回读',slot=v.SLOT,token=v.TOKEN,ns=end-1,audit='verified'),
         dict(event='归档对账',ns=end,result=dict(completed=1,warning=f.WARNING)),
         dict(event='异常',ns=end+2,wall=1.,error=f.WARNING)]
    pause=dict(ns=end+1)
    start=dict(boot='boot',ns=end+10**12,wall=1001.,raw=f.RAW,token=v.TOKEN)
    seal=dict(begin=start.copy(),head=v.stop.HEAD,inputs=f.INPUTS,
              end_ns=start['ns']+v.EXTRA_NS,wall=start['wall']+v.EXTRA_NS/10**9)
    status=dict(actual_started_ns=100,posted_ns=end,receipt_ns=end-100,prior_used_ns=t['used_ns'],
                spent_including_attempt_ns=83064553991522,budget_head=v.stop.HEAD)
    monkeypatch.setattr(f,'EXTRA_NS',v.EXTRA_NS)
    monkeypatch.setattr(f,'TICKET',v.digest(t))
    monkeypatch.setattr(f,'LOG',v.digest(log))
    if problem=='boot':
        start['boot']=seal['begin']['boot']='other'
    elif problem=='begin':
        start['ns']+=1
    elif problem=='drift':
        seal['wall']+=1
    elif problem=='pause':
        pause['ns']=end
    elif problem=='original':
        status['receipt_ns']+=10**12
    elif problem=='elapsed':
        seal['end_ns']+=1
    elif problem=='ticket':
        t['used_ns']+=1
    monkeypatch.setattr(v,'SEAL',v.digest(seal))
    monkeypatch.setattr(f,'SEAL',v.SEAL)
    if problem:
        with pytest.raises(ValueError):
            v.timing(t,log,seal,start,pause,status)
    else:
        assert v.timing(t,log,seal,start,pause,status)['including_seal_ns']==83073899281881


@pytest.mark.parametrize('problem',[None,'wrong_rep','wrong_attempt','duplicate','release','trigger','count'])
def test_locked_result_must_match_attempt_and_slot(monkeypatch,problem):
    result=dict(audit='verified',executed=True,locked=True,run_id=v.TOKEN,platform='证据不足',
                algorithm='证据不足',halt='两份原始控制、错误与等待日志不符')
    if problem=='release':
        result['platform']='通过'
    elif problem=='trigger':
        result['triggered']=False
    monkeypatch.setattr(v.stop,'RESULT',v.digest(result))
    raw=json.dumps(result)
    kinds=['original']*306+['diagnostic']*162+['retest']*72
    rows=[(n,k,1,'cid','{"executed":true}') for n,k in enumerate(kinds)]
    rows.append((v.SLOT,'diagnostic',3 if problem=='wrong_rep' else 2,v.stop.CID,raw))
    attempts=[('prior',n,'{}') for n in range(541)]+[(v.TOKEN,v.SLOT,raw)]
    status=dict(attempt_rows=542,executed_locked=541,result=v.stop.RESULT,
                actual_records=dict(original=306,diagnostic=163,retest=72))
    if problem=='duplicate':
        attempts[0]=('other',v.SLOT,raw)
    elif problem=='wrong_attempt':
        attempts[-1]=(v.TOKEN,v.SLOT,'{}')
    elif problem=='count':
        rows.pop(0)
    if problem:
        with pytest.raises(ValueError):
            v.verify_ledger(rows,attempts,status)
    else:
        v.verify_ledger(rows,attempts,status)


@pytest.mark.parametrize('problem',[None,'source','packed','link','identity'])
def test_archive_checks_index_and_member_lengths_without_decoding(tmp_path,monkeypatch,problem):
    import recording_storage as storage
    folder=tmp_path/storage.STORE
    folder.mkdir()
    (tmp_path/'sdk.blocks').write_bytes(b'abc')
    (folder/'sdk.blocks.zst').write_bytes(b'xy')
    info=dict(manifest=v.MANIFEST,run=v.TOKEN,source_bytes=3,links={},files={'sdk.blocks':[[0,2,3,'hash']]})
    seal=dict(archive=v.digest(info),storage=dict(source_bytes=3,stored_bytes=2))
    bound=dict(raw={'sdk.blocks':'hash'},links={})
    monkeypatch.setattr(storage,'index',lambda unused:info)
    if problem=='source':
        (tmp_path/'sdk.blocks').write_bytes(b'ab')
    elif problem=='packed':
        (folder/'sdk.blocks.zst').write_bytes(b'x')
        (folder/'extra').write_bytes(b'1')
    elif problem=='link':
        bound['links']={'log':'other'}
    elif problem=='identity':
        info['run']='other'
        seal['archive']=v.digest(info)
    if problem:
        with pytest.raises(ValueError):
            v.archive(tmp_path,bound,seal)
    else:
        v.archive(tmp_path,bound,seal)


@pytest.mark.parametrize('error',[True,False])
def test_cli_never_returns_dispatch_success(monkeypatch,capsys,error):
    monkeypatch.setattr(sys,'argv',['check'])
    def verify():
        if error:
            raise ValueError('变化')
        return v.SCOPE
    monkeypatch.setattr(v,'verify',verify)
    assert v.main()==(2 if error else 1)
    result=json.loads(capsys.readouterr().out)
    assert result['allow_continue'] is result['signed_off'] is False and result['unresolved'] is True
