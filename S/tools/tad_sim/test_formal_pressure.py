"""旁路采样只读本轮服务，按场次保留观测，不能影响采集或覆盖已有证据。"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from probes import formal_pressure as psi


def test_modules_belong_to_active_isolation(tmp_path,monkeypatch):
    proc=tmp_path/'proc'
    state=tmp_path/'S/runs/tad-sim'
    root=tmp_path/'S/tools/tad_sim'
    monkeypatch.setattr(psi,'PROC',proc)
    def task(n,comm,argv,kids=''):
        path=proc/str(n)
        item=path/'task'/str(n)
        item.mkdir(parents=True)
        (item/'children').write_text(kids)
        (item/'stat').write_text(f'{n} (name) D 1')
        (item/'wchan').write_text('io_schedule')
        (path/'cmdline').write_bytes(('\0'.join(map(str,argv))+'\0').encode())
        (path/'comm').write_text(comm)
    task(10,'txsim-local-ser',['/srv/txsim-local-service','--root='+str(state/'native-profile')],
         '20 30 40 50 60 70 80 90 100')
    task(20,'python',['python',root/'module.py'],'21')
    task(21,'python',['python',root/'worker.py'])
    task(30,'python',['python',root/'control_module.py'])
    task(40,'txSimTraffic',['txSimTraffic'])
    task(50,'python',['python',Path('/other/module.py')])
    task(70,'txsim-module-la',['/srv/txsim-module-launcher','Enviroment','/srv/envpb/libenvpb.so'])
    task(80,'txsim-module-la',['/srv/txsim-module-launcher','Other','/srv/envpb/libenvpb.so'])
    task(90,'txsim-module-la',['/srv/txsim-module-launcher','Enviroment','/srv/other.so'])
    task(100,'python',['python','Enviroment','/srv/envpb/libenvpb.so'])
    processes=psi.modules(10,state)
    assert processes=={10:'coordinator',20:'module',21:'worker',30:'control_module',40:'traffic',70:'environment'}
    assert {item[1] for item in psi.blocked(processes)}==set(processes)
    for pid,path in [(10,tmp_path/'other'),(1,state),(20,state)]:
        with pytest.raises(ValueError):
            psi.coordinator(pid,path)


def test_sample_labels_and_absent_streams(tmp_path,monkeypatch):
    monkeypatch.setattr(psi,'PROC',tmp_path)
    (tmp_path/'pressure').mkdir()
    for i,key in enumerate(('io','cpu','memory')):
        (tmp_path/'pressure'/key).write_text(f'some total={i+9}\nfull total={i}\n')
    p=tmp_path/'sample'
    p.write_bytes(b'ab')
    v=dict(zip(psi.FIELDS,psi.measure([p,tmp_path/'missing',p,p,p]),strict=True))
    assert v['sdk_b']==v['latest_b']==v['wal_b']==2 and v['diag_b']==-1
    assert [v[k] for k in ('io_some_us','cpu_full_us','mem_some_us')]==[9,1,11]
    assert v['latest_mtime_ns']==p.stat().st_mtime_ns and v['probe_ns']>=0
    assert v['planning_log_atime_ns']==p.stat().st_atime_ns and v['planning_log_b']==2


def test_schedule_does_not_drive_or_overwrite(tmp_path,monkeypatch):
    stream=tmp_path/'progress.jsonl'
    token='f'*32
    initial=json.dumps(dict(event='开始',slot=3,token=token,wall=2))+'\n'
    stream.write_text(initial)
    def done(_):
        with stream.open('a') as f:
            for e in ('回读','归档对账','暂停'):
                print(json.dumps(dict(event=e)),file=f)
    monkeypatch.setattr(psi.time,'sleep',done)
    monkeypatch.setattr(psi,'measure',lambda paths:[0]*len(psi.FIELDS))
    monkeypatch.setattr(psi.shutil,'disk_usage',lambda _:SimpleNamespace(free=61*2**30))
    psi.observe(tmp_path)
    p=tmp_path/'pressure'/f'3-{token}.json'
    proof=p.read_bytes()
    assert len(json.loads(proof)['samples'])==1
    assert not any((tmp_path/n).exists() for n in ('pause','dispatch','prepare'))
    stream.write_text(initial)
    with pytest.raises(FileExistsError):
        psi.observe(tmp_path)
    assert p.read_bytes()==proof


def test_token_must_be_local(tmp_path):
    path=tmp_path/'progress.jsonl'
    path.write_text(json.dumps(dict(event='开始',slot=3,token='../bad',wall=0))+'\n')
    with pytest.raises(ValueError):
        psi.observe(tmp_path)
