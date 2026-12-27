"""对本次代表采样跟踪环境模块。触及保留量时请求停派并跟完本车。"""
import json
from pathlib import Path
import re
import shutil
import sys
import time

from formal import GIB, require
from probes.formal_pressure import STOP, blocked, coordinator, modules


def pause_if_low(out):
    if shutil.disk_usage(out).free < 51*GIB and not (out/'pause').exists():
        from representative_guard import request_pause
        request_pause(out,'环境监测检测余量不足')


def follow(out, pid):
    state = out/'S/runs/tad-sim'
    require(out.parent==Path.cwd()/'S/runs' and re.fullmatch(r's-q11-[a-z0-9_]{8}',out.name)
            and not (out/'after.json').exists() and coordinator(pid,state)==pid, '未核准的副本或进程')
    dest = out/'native-waits'
    dest.mkdir()
    log = state/'native-profile/log/Enviroment.log'
    active = None

    def save():
        if not active:
            return
        slot, token = active
        doc = dict(stage=out.name,token=token,slot=slot,processes=seen,
                   columns=['monotonic_ns','wall_ns','size','mtime_ns','sample_ns'],samples=rows,
                   uninterruptible=waits)
        with (dest/f'{slot}-{token}.json').open('x') as h:
            json.dump(doc,h,separators=(',',':'),allow_nan=False)

    with (out/'progress.jsonl').open() as stream:
        while True:
            at = stream.tell()
            line = stream.readline()
            if not line.endswith('\n'):
                stream.seek(at)
                if (out/'after.json').exists():
                    save()
                    break
                if not active:
                    time.sleep(.4)
                    continue
                start, wall = time.monotonic_ns(), time.time_ns()
                if len(rows)%20==0:
                    env = {k:v for k,v in modules(pid,state).items() if v=='environment'}
                    seen.update(env)
                d = blocked(env)
                if d:
                    waits.append([start,d])
                try:
                    stat = log.stat()
                    size, mtime = stat.st_size, stat.st_mtime_ns
                except FileNotFoundError:
                    size = mtime = None
                rows.append([start,wall,size,mtime,time.monotonic_ns()-start])
                pause_if_low(out)
                if len(rows)>18000:
                    save()
                    raise RuntimeError('环境监测窗口用尽')
                time.sleep(.12)
                continue
            e = json.loads(line)
            if e['event']=='开始':
                require(not active and type(e['slot'])==int and re.fullmatch('[a-f0-9]{32}',e['token']),
                        '采样位置或编号')
                active = (e['slot'],e['token'])
                seen, rows, waits = {}, [], []
            if e['event'] in STOP or e['event'] in ('回读','归档对账'):
                save()
                active = None
                if e['event'] in STOP:
                    break
    print('本次环境模块采样结束',out.name)


if __name__=='__main__':
    follow(Path(sys.argv[1]).resolve(strict=True),int(sys.argv[2]))
