"""在封存的原始日志上逐帧核对实际 SDK 已消费字节及交通判断。"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

from formal import digest,require
from history import read_run
from recording_storage import open_binary
from release_store import digest_file

KEYS=('requests','pipe_requests','read_requests','max_us','transferred','offset')


def check(frames,raw,parse):
    """按每帧记录的完整行边界重建可读范围。收尾后才追加的日志不回填给早期帧。"""
    source=BytesIO()
    runtime=SimpleNamespace(traffic_log=source,last_traffic_check=None)
    previous=dict.fromkeys(KEYS,0)
    first_fallback=None
    max_at=0
    matches=[]
    timings=[]
    count=0
    for frame in frames:
        r=frame['planning_log_read']
        ms=frame['sim_ms']
        require(ms==count*50 and all(type(r[k]) is int and r[k]>=previous[k] for k in KEYS),
                '读取标记倒退或漏帧')
        require(r['requests']==r['pipe_requests']+r['read_requests'] and r['requests']>previous['requests']
                and r['offset']<=min(len(raw),r['transferred']) and
                (not r['offset'] or raw[r['offset']-1]==10),'底层计数或已消费行尾错误')
        if r['method']=='read':
            if first_fallback is None:
                first_fallback=ms
            require(r['read_requests']>previous['read_requests'] and
                    (first_fallback==ms or r['pipe_requests']==previous['pipe_requests'] and
                     r['fallback_errno']==previous['fallback_errno']),'普通读取与回退计数不一致')
        else:
            require(r['method']=='sendfile' and first_fallback is None and
                    not r['read_requests'] and r['fallback_errno'] is None,'读取方式不一致')
        if r['max_us']>previous['max_us']:
            max_at=ms
            timings.append([ms,r['max_us']])
        runtime.sim_ms=ms
        pos=source.tell()
        source.write(raw[pos:r['offset']])
        source.seek(pos)
        checks=parse(runtime)
        expected=frame['navigation']
        if frame['outputs']['applied_task']!=expected['task']:
            runtime.last_traffic_check=None
        require(source.tell()==r['offset'] and all(x['read_ms']==ms for x in checks)
                and checks==expected['checks'] and runtime.last_traffic_check==expected['last_check'],
                '实录交通行、偏移或接收帧不一致')
        matches.extend(checks)
        previous=r
        count+=1
    require(count>0 and previous['offset']>0,'没有实际读取的规划日志')
    return dict(frames=count,final=previous,first_read_ms=first_fallback,longest_at_ms=max_at,
                high_water=timings,decoded=len(matches),evidence=digest(matches),
                consumed_sha256=sha256(raw[:previous['offset']]).hexdigest(),
                log_sha256=sha256(raw).hexdigest(),bytes=len(raw),unassigned_bytes=len(raw)-previous['offset'])


def review(run):
    from adapter.tad_ros_runtime import TadRosRuntime
    m=run.manifest
    require(m['mode']=='formal' and run.locked and run.status=='complete' and
            m['step_ms']==50 and m['recording']=='locked','需要正式封存实录')
    with open_binary(run.path,'native-planning.log') as file:
        raw=file.read()
    proof=check(run.frames({'motion','navigation','decision'}),raw,TadRosRuntime._traffic_checks)
    require(proof['frames']==m['frame_count'],'缺少读取回执')
    return dict(token=run.run_id,slot=m['campaign']['slot'],manifest=digest_file(run.path/'manifest.json'),
                environment=m['snapshot']['environment_sha256'],**proof)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('run',type=Path)
    path=parser.parse_args().run.resolve(strict=True)
    print(json.dumps(review(read_run(path.parent,path.name)),ensure_ascii=False,allow_nan=False))
