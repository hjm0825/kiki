"""用已关闭实录在临时目录验证有界慢写，原档只读，不运行服务或写正式台账。"""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import time
from unittest.mock import patch

import formal_writer as writer
from formal import require
from history import read_run
from live_session import LiveSession
from probes.formal_writer_check import packets,fingerprint


def verify(path):
    original=read_run(path.parent,path.name)
    m=original.manifest
    require(original.status=='complete' and original.locked and m['mode']=='formal' and
            original.audit()['status']=='verified','缺少完整正式源录制')
    raw=packets(original)
    require(raw[-1]==(None,{'end':True,'error':''}),'无诊断健康终态')
    meta={k:m[k] for k in ('snapshot','version','step_ms','record','recording','mode','binding')}
    meta.update(request_id='offline',formal=dict(offline_verification=True))
    delay=3.8
    started=threading.Event()
    finished=threading.Event()
    published=0
    in_flight=[]
    publish=writer._publish
    visible=hashlib.sha256()
    pending=hashlib.sha256()
    def delayed(file,buf):
        nonlocal published
        if not published:
            started.set()
            time.sleep(delay)
            finished.set()
        publish(file,buf)
        require(file.read_bytes()==buf,'实况写入字节变化')
        row=json.loads(buf)
        require(row['status']=='recording' and row['count']==published+1 and
                row['packet']['sample_ms']==published*m['step_ms'],'实况遗漏、时刻或顺序')
        visible.update(buf)
        published+=1
    with tempfile.TemporaryDirectory(dir=path.parents[5],prefix='q11-display-test-') as temp, \
            patch.object(writer,'_publish',delayed):
        root=Path(temp).resolve()
        (root/'sessions/offline').mkdir(parents=True)
        s=LiveSession(root,meta)
        d=writer.FormalDiagnostics(s.path)
        # 只复制真实 SDK 回执以便离线核对帧数。临时副本从未注册到批次。
        (s.path/'sdk-execution.json').write_bytes((path/'sdk-execution.json').read_bytes())
        for ts,packet in raw[:-1]:
            d.append(packet,ts)
        events=iter(original.events)
        next_event=next(events,None)
        n=0
        for f in original.frames():
            while next_event is not None and next_event['sim_ms']<=f['sim_ms']:
                e=next_event
                s.event(e['sim_ms'],e['object_id'],e['action'],e['params'])
                next_event=next(events,None)
            s.append(f)
            if not n:
                require(started.wait(20),'未进入模拟慢写')
            elif not finished.is_set():
                in_flight.append(n)
            pending.update(writer.encode(s._report('recording',{}))+b'\n')
            n+=1
        require(not next_event,'存在末帧外事件')
        s.finish(m['outcome'])
        d.close('')
        run=read_run(root/'runs','offline')
        require(run.audit()['status']=='verified' and run.status=='complete' and run.locked,
                '临时回读缺失')
        final=json.loads(s.latest.read_bytes())
        receipt=writer.verify_queue(run.manifest)
        require(in_flight and finished.is_set() and n==published==receipt['live_frames']==m['frame_count']
                and pending.digest()==visible.digest() and final['status']=='complete' and
                final['count']==n and final['packet']['sample_ms']==m['last_ms'],'实况顺序或终态')
        require(run.events==original.events and packets(run)==raw,'诊断或事件不符')
        writer.diagnostics_proof(run,d.writer.stats)
        frames=fingerprint(run.frames())
        require(frames==fingerprint(original.frames()),'全部原始通道回读不一致')
        return dict(offline_only=True,token=path.name,delay_ms=int(1000*delay),
                    later_frames_while_blocked=len(in_flight),sdk=n,events=m['event_count'],
                    frames_sha256=frames,display_sha256=visible.hexdigest(),
                    events_sha256=fingerprint(run.events),diagnostic_packets=len(raw),
                    diagnostics_sha256=fingerprint(raw),published=published,
                    last_ms=m['last_ms'],queue=receipt,diagnostics=d.writer.stats)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('record',type=Path)
    print(json.dumps(verify(parser.parse_args().record.resolve()),ensure_ascii=False,indent=2))
