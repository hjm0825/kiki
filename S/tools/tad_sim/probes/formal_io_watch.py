"""正式复测的只读 I/O 旁路观测。仅在结束后输出，避免向正在观测的磁盘逐秒写入。"""
import argparse
import json
from pathlib import Path
import shutil
import time


def read(path):
    # Linux PSI total 以微秒累计。只看整机等待，不能据此推断某个进程的根因。
    io={line.split()[0]:int(line.split('total=')[-1])
        for line in Path('/proc/pressure/io').read_text().splitlines()}
    return time.monotonic(),time.time(),shutil.disk_usage(path).free,io['some'],io['full']


def monitor(root,slot,seconds):
    prev=read(root)
    rows=[]
    ident=None
    reason='观测时限'
    for _ in range(seconds):
        time.sleep(1)
        now=read(root)
        dt=now[0]-prev[0]
        rows.append([round(now[1],3),round(dt,3),now[2],
                     *[round((now[i]-prev[i])/(dt*10000),3) for i in (3,4)]])
        prev=now
        if now[2]<80*2**30:
            reason='磁盘预警'
            break
        path=root/'progress.jsonl'
        if not path.exists():
            continue
        events=[json.loads(line) for line in path.read_text().splitlines() if line.endswith('}')]
        begin=next((e for e in events if e['event']=='开始' and e['slot']==slot),None)
        if begin:
            ident=begin['token']
        if any(e['event'] in ('异常','停派','本段结束') for e in events):
            reason='调度已停'
            break
        if begin and any(e['event']=='归档对账' and e['wall']>begin['wall'] for e in events):
            reason='该次已对账'
            break
    return dict(source=root.name,slot=slot,token=ident,reason=reason,
                columns=['wall_s','interval_s','free_bytes','some_pct','full_pct'],samples=rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('slot',type=int)
    parser.add_argument('--seconds',type=int,default=600)
    args=parser.parse_args()
    print(json.dumps(monitor(args.root,args.slot,args.seconds),ensure_ascii=False))
