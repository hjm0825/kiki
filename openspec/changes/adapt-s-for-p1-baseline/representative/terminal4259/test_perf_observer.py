"""不启动 ROS、进程、线程或仿真。仅测对照程序的判读与调用顺序。"""
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import perf_observer as p


def test_original_bytes_and_path_are_pinned(monkeypatch):
    paths, _, pins = p.sources('4259')
    assert paths['tad_ros_runtime'].parts[-6:] == (
        'S','runs','s-q11-qiys2knz','S','adapter','tad_ros_runtime.py')
    assert pins == p.PINS
    read = Path.read_bytes
    monkeypatch.setattr(Path, 'read_bytes', lambda path: read(path)+b'\n')
    with pytest.raises(ValueError, match='原件变化'):
        p.sources('4259')


def test_profiles():
    assert p.plan('empty',41)==[]
    assert p.plan('steady',41)==p.plan('mixed',41)==[p.MS*(25+i*100) for i in range(20)]
    assert len(p.plan('stress',41))==200
    plan=p.plan('freeze22',41)
    assert len(plan)==22 and plan[2]==50*p.MS and plan[-1]==p.HOLD-50*p.MS


def test_resource_definition_and_first_max():
    r=p.performance([(0,0,92,2),(50,55,99,2),(150,165,100,3),(200,190,98,2)])
    assert r['cpu_pct']['n']==3 and r['cpu_pct']['maximum']==110
    assert r['peak_sim_ms']==50 and r['last_cpu_pct']==50
    assert r['rss_mib']['maximum']==100 and r['rss_change_mib']==6
    assert r['os_threads']['maximum']==3
    assert p.stats(range(100))['p95']==94 and p.stats(range(100))['p99']==98
    with pytest.raises(ValueError):
        p.performance([(0,0,1,1),(0,1,2,2)])


def result(order, cut=60):
    sent=[(k,i//2+1,10*i+1,100+i*10,103+i*10,10*i+4)
          for i,k in enumerate([p.E,p.W]*3)]
    rows=[dict(topic=sent[i][0],seq=j+1,source=sent[i][3]+1) for j,i in enumerate(order)]
    return p.compare(sent,rows,cut)


def test_paired_counts_do_not_prove_order_or_coverage():
    assert result(range(6))['exact']
    r=result([0,2,1,3,4,5])
    assert not r['exact'] and r['inversions']==[((p.E,2),(p.W,1))]
    r=result([0,1,2,1,4,5])
    assert not r['exact'] and r['missing']==[(p.W,2)] and r['duplicate']==[(p.W,1)]


def test_cut_is_immutable():
    r=result(range(4),40)
    assert r['exact'] and r['outside']==[(p.E,3),(p.W,3)]
    r=result(range(6),40)
    assert not r['exact'] and r['unexpected']==r['outside']
    r=result(range(4),44)
    assert not r['exact'] and r['crossing']==[(p.E,3)] and not r['missing']
    r=result(range(4))
    assert not r['exact'] and r['missing']==[(p.E,3),(p.W,3)]


def replay(monkeypatch,version,calls,fail=False):
    class Clock:
        t=100
        def monotonic_ns(self):
            self.t+=1
            return self.t
    clock=Clock()
    monkeypatch.setattr(p,'time',clock)
    monkeypatch.setattr(p,'resources',lambda:(clock.monotonic_ns(),clock.t//2,10,1))
    monkeypatch.setattr(p,'receive',lambda peer:[])
    monkeypatch.setattr(p,'work',lambda:calls.append('work'))
    monkeypatch.setattr(p,'analyse',lambda frames,*_:dict(stamp=frames[-1][0]))
    def spin(runtime,duration,**kwargs):
        if kwargs:
            assert kwargs=={'terminal':True} and duration==.002
            calls.append('terminal')
            if fail=='spin':
                raise RuntimeError('模拟交接异常')
        else:
            calls.append('spin')
    def finish(stamp):
        calls.append('finish')
        if fail=='finish':
            raise RuntimeError('监听跨过原截止')
        return {'cut_ns':stamp+int(fail=='clock')}
    runtime=NS(TadRosRuntime=NS(_spin=spin,_drain_ready=lambda target:calls.append('zero')))
    # 故意不提供 start_terminal，只有 _spin 内部可以开启交接。
    obs=NS(begin=lambda ms,phase:calls.append((ms,phase)),finish_terminal=finish,
           prepare_terminal=lambda:calls.append('prepare'),cancel_terminal=lambda:calls.append('cancel'))
    wire=NS(drain=lambda:calls.append('drain'))
    return p.measure(runtime,obs,wire,None,NS(send=lambda message:None),version,'empty',9)


@pytest.mark.parametrize('version',['4259','candidate'])
def test_only_last_post_changes(monkeypatch,version):
    calls=[]
    report=replay(monkeypatch,version,calls)
    assert calls.count('zero')==18 and calls.count('drain')==9
    assert calls.count('work')==9 and 'cancel' not in calls
    if version=='candidate':
        assert calls.count('prepare')==calls.count('terminal')==calls.count('finish')==1
        assert calls[-11:]==['prepare','drain',(400,'pre'),'spin','zero',(400,'post'),
                             'terminal','zero','work','finish','drain']
        assert report['handoff']['cut_ns']==report['stamp']
    else:
        assert report['handoff'] is None and calls.count('spin')==18
        assert not any(k in calls for k in ('prepare','terminal','finish'))


def test_exception_does_not_merge_or_retry(monkeypatch):
    calls=[]
    with pytest.raises(RuntimeError,match='模拟交接异常'):
        replay(monkeypatch,'candidate',calls,'spin')
    assert calls[-2:]==['terminal','cancel'] and 'finish' not in calls
    assert calls.count('drain')==8


def test_finish_rejected_remains_unsealed(monkeypatch):
    calls=[]
    report=replay(monkeypatch,'candidate',calls,'finish')
    assert report['rejection']['error']=='监听跨过原截止' and report['sealed_frames']==8
    assert report['handoff'] is report['sequence'] is None
    assert calls[-2:]==['finish','cancel'] and calls.count('drain')==8


def test_changed_cut_rejected(monkeypatch):
    calls=[]
    with pytest.raises(ValueError,match='截止'):
        replay(monkeypatch,'candidate',calls,'clock')
    assert calls[-2:]==['finish','cancel'] and calls.count('drain')==8
