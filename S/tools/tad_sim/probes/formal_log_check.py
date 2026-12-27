"""用封存的 P1 日志复读比较。重放追加分块及模拟读帧，不把离线时钟计入原始运行。"""
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile

from adapter import log_tail
from formal import digest,require
from recording_storage import open_binary
from release_store import digest_file


def read_lines(stream):
    items=[]
    while True:
        start=stream.tell()
        line=stream.readline()
        if not line.endswith(b'\n'):
            stream.seek(start)
            return items
        items.append((start,line))


def compare(raw,folder,chunks,parser):
    with tempfile.TemporaryDirectory(dir=folder,prefix='log-compare-') as loc, ExitStack() as owner:
        path=Path(loc)/'native-planning.log'
        put=owner.enter_context(path.open('ab',buffering=0))
        readers=[owner.enter_context(log_tail.open_log(path,flag)) for flag in (False,True)]
        others=[owner.enter_context(log_tail.open_log(path,flag)) for flag in (False,True)]
        taps=[SimpleNamespace(traffic_log=f,last_traffic_check=None) for f in others]
        evidence=sha256()
        total=0
        offsets=[]
        observed=[]
        pos=tick=0
        while pos<len(raw) or tick==0:
            size=chunks[tick%len(chunks)]
            fragment=raw[pos:pos+size]
            require(put.write(fragment)==len(fragment),'临时副本写入不完整')
            pos+=len(fragment)
            a,b=map(read_lines,readers)
            require(a==b and readers[0].tell()==readers[1].tell(),'逐行来源或偏移变化')
            for off,line in a:
                require(off==total,'重放行有跳跃')
                offsets.append(off)
                evidence.update(line)
                total+=len(line)
            for tap in taps:
                tap.sim_ms=tick*50
            prev,cur=map(parser,taps)
            require(prev==cur and taps[0].last_traffic_check==taps[1].last_traffic_check and
                    all(f.tell()==total for f in others),'解析结果、读取时刻或末次交通判断变化')
            observed.extend(cur)
            tick+=1
        tail=[stream.read() for stream in readers]
        require(tail[0]==tail[1]==raw[total:],'尾部不一致')
        evidence.update(tail[0])
        receipt=log_tail.receipt(others[1])
        require(evidence.hexdigest()==sha256(raw).hexdigest()==digest_file(path)
                and receipt['offset']==total and receipt['method']=='sendfile','整份读取与原始记录不一致')
        return dict(bytes=len(raw),sha256=evidence.hexdigest(),lines=len(offsets),lines_sha256=digest(offsets),
                    steps=tick,simulated_ms=True,chunks=chunks,tail_bytes=len(tail[0]),
                    parsed=len(observed),parsed_sha256=digest(observed),readback=receipt),observed


def replay(run,folder):
    from adapter.tad_ros_runtime import TadRosRuntime
    require(run.locked and run.status=='complete' and run.manifest['mode']=='formal','仅用封存原档')
    with open_binary(run.path,'native-planning.log') as file:
        raw=file.read()
    measured,observed=compare(raw,folder,[1,2794,341,8300,737,402,3,4095,8192,2795],TadRosRuntime._traffic_checks)
    # 原始读取帧只取自锁定实录。模拟读取时刻不可用于重新判定原始帧。
    actual=[]
    for f in run.frames({'navigation'}):
        for x in f['navigation']['checks']:
            require(x['read_ms']==f['sim_ms'],'原始读取时刻不符')
            actual.append(x)
    def lines(items):
        return [{k:v for k,v in x.items() if k!='read_ms'} for x in items]
    require(actual and lines(actual)==lines(observed)[:len(actual)],'日志判据与原实录不一致')
    return dict(slot=run.manifest['campaign']['slot'],run=run.run_id,
                manifest=digest_file(run.path/'manifest.json'),measurement=measured,
                recorded_count=len(actual),recorded_sha256=digest(actual),unassigned=len(observed)-len(actual))
