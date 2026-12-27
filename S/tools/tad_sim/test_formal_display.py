"""正式实况快照随 SDK 帧有序提交，日常会话仍可即时查看。"""
from concurrent.futures import ThreadPoolExecutor
import json
import threading

import pytest

import formal_writer as writer
from evidence_blocks import encode
from history import read_run
from live_session import LiveSession
from test_history import frame,manifest
from test_evidence_blocks import fixture


def session(state,mode='formal'):
    (state/'sessions/x').mkdir(parents=True)
    return LiveSession(state,manifest(request_id='x',binding=dict(planning={'version':'P1'},
                       control={'version':'C1'}),mode=mode,formal={'test':True} if mode=='formal' else None,
                       recording='locked',record=True))


def test_order_and_last_publication(tmp_path,monkeypatch):
    started,release=threading.Event(),threading.Event()
    original=writer._publish
    saved=[]
    def slow(path,raw):
        started.set()
        assert release.wait(5)
        original(path,raw)
        saved.append(json.loads(path.read_bytes()))
    monkeypatch.setattr(writer,'_publish',slow)
    s=session(tmp_path)
    diag=writer.FormalDiagnostics(s.path)
    for stamp in (150,250):
        diag.append({'stepMessage':dict(timestamp=stamp)},stamp)
    try:
        first=fixture(0)
        s.append(first)
        assert started.wait(2)
        first['objects'].clear()
        s.event(0,1,'motion',{'v':1.})
        last=fixture(100)
        s.append(last)
        last['objects'].clear()
        assert json.loads(s.latest.read_bytes())['count']==0
        assert s.archive.writer.stats['peak_items']==3
        with ThreadPoolExecutor(1) as executor:
            f=executor.submit(s.finish,{'arrived':False})
            try:
                assert not f.done()
            finally:
                release.set()
            f.result(5)
    finally:
        release.set()
    diag.close('')
    assert [v['count'] for v in saved]==[1,2]
    for i,v in enumerate(saved):
        assert v['packet']['frame']['objects']==fixture(100*i)['objects']
    assert all('wire' not in v['packet']['frame'] and 'native_messages' not in v['packet']['frame']
               for v in saved)
    assert json.loads(s.latest.read_bytes())==dict(saved[-1],status='complete',outcome={'arrived':False})
    # 桌面终态不替代 SDK 回执。先验证缺少它时仍被拒，再补齐测试夹具。
    run=read_run(tmp_path/'runs','x')
    assert run.audit()['gaps']==[dict(sim_ms=None,channel='sdk',reason='SDK 结束回执缺失')]
    (s.path/'sdk-execution.json').write_text(json.dumps(dict(steps=2,first_sdk_ms=150,last_sdk_ms=250)))
    run=read_run(tmp_path/'runs','x')
    assert list(run.frames())==[fixture(0),fixture(100)]
    audit=run.audit()
    assert audit['status']=='verified',audit['gaps']
    receipt=writer.verify_queue(run.manifest)
    assert receipt['live_frames']==2 and receipt['committed']==3
    assert receipt['live_max_us']>0
    for key,v in [('live_max_us',-1),('live_frames',1),('live_frames',True)]:
        with pytest.raises(ValueError):
            writer.verify_queue(dict(run.manifest,write_queue=dict(receipt,**{key:v})))


def test_preview_belongs_to_budget(tmp_path):
    f=frame(0)
    s=writer.FormalArchive(tmp_path,manifest(mode='formal',recording='locked',record=True),
                           'x',limits=(2,len(encode([f]))+1),latest=tmp_path/'latest.json')
    with pytest.raises(ValueError,match='字节容量'):
        s.append(f,display=dict(status='recording',packet=dict(sample_ms=0),count=1))
    assert read_run(tmp_path,'x').status=='interrupted'
    assert not (tmp_path/'latest.json').exists()


@pytest.mark.parametrize('sample,count',[(100,1),(0,2)])
def test_display_has_to_match_frame(tmp_path,sample,count):
    s=session(tmp_path)
    with pytest.raises(ValueError,match='实况快照'):
        s.archive.append(frame(0),display=dict(status='recording',packet=dict(sample_ms=sample),count=count))
    assert read_run(tmp_path/'runs','x').status=='interrupted'


def test_publication_write_failure_cannot_complete(monkeypatch,tmp_path):
    def fail(*_):
        raise OSError('实况写入故障')
    monkeypatch.setattr(writer,'_publish',fail)
    s=session(tmp_path)
    s.append(frame(0))
    with pytest.raises(OSError,match='实况写入故障'):
        s.finish({})
    assert read_run(tmp_path/'runs','x').status=='interrupted'
    assert json.loads(s.latest.read_bytes())['status']=='interrupted'


def test_manual_is_synchronous(tmp_path):
    s=session(tmp_path,'manual')
    s.append(frame(0))
    assert json.loads(s.latest.read_bytes())['count']==1
    s.finish({})
    assert 'write_queue' not in read_run(tmp_path/'runs','x').manifest


@pytest.mark.parametrize('fail_index',[0,1])
@pytest.mark.parametrize('method',['finish','interrupt'])
def test_uncommitted_tail_is_never_shown(monkeypatch,tmp_path,fail_index,method):
    started,release=threading.Event(),threading.Event()
    original=writer._publish
    def publish(path,raw):
        if json.loads(raw)['count']==fail_index+1:
            started.set()
            assert release.wait(5)
            raise OSError('模拟正式实况写入失败')
        original(path,raw)
    monkeypatch.setattr(writer,'_publish',publish)
    s=session(tmp_path)
    try:
        for i in range(fail_index+1):
            s.append(frame(i*100))
        assert started.wait(2)
        for i in range(fail_index+1,4):
            s.append(frame(i*100))
    finally:
        release.set()
    with pytest.raises(OSError,match='模拟正式实况写入失败'):
        getattr(s,method)({} if method=='finish' else '模拟中断')
    latest=json.loads(s.latest.read_bytes())
    assert latest['status']=='interrupted' and latest['count']==fail_index
    assert latest['packet'] is None if fail_index==0 else latest['packet']['sample_ms']==0
    assert read_run(tmp_path/'runs','x').status=='interrupted'


def test_corrupted_latest_cannot_be_promoted(monkeypatch,tmp_path):
    real=writer._publish
    def stale(path,raw):
        real(path,b'{}')
    monkeypatch.setattr(writer,'_publish',stale)
    s=session(tmp_path)
    s.append(frame(0))
    with pytest.raises(ValueError,match='已提交快照'):
        s.finish({})
    assert json.loads(s.latest.read_bytes()).get('status')!='complete'
