"""在已锁定的 973 原件上分层检查 S 回调、完整 ROS 消息和录制字节。"""
from base64 import b64decode
from collections import Counter
from pathlib import Path
import json
from statistics import median
from time import perf_counter_ns
from unittest.mock import Mock
import zlib

from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message
from adapter.decision_view import decision,clean
from adapter.recording import Wire,_LD,_LD_LAYOUT,decision_fields
from formal import digest,require
from formal_archive import Catalog
from representative import ROOT,read
from release_store import digest_file

SOURCE='s-q11-yo2qfkhd'
TOKEN='1a74edfd239b47b1bd15d5f4daa177ac'
TOPIC='/local_decision/local_decision_frame'


def audit():
    folder=ROOT/'runs'/SOURCE
    catalog=Catalog(folder/'S/runs/tad-sim',ROOT)
    run=catalog.recorded_run(TOKEN)
    entry=catalog.entries[TOKEN]
    require(entry['origin']==SOURCE and entry['slot']==973 and
            entry['manifest']==digest_file(run.path/'manifest.json') and
            entry['result']==digest(catalog.results[TOKEN])==
            '0f6bd1680399ae26e4bcd295f4bdd22fdc2f7f0f894012ab30a364eef1414029','锁定来源')
    cls=get_message(_LD)
    names=[k for k in cls.get_fields_and_field_types() if k!='obstacle_map_context']
    full,fast=[],[]
    samples=[]
    cells=Counter()
    covered=set()
    total=0
    # 每 2 s 选一个有决策消息的时刻，额外覆盖拒控前后与终帧。
    rejection=read(folder/'verified/position-973.json')['control_rejections']
    focus={v['ms']+dt for v in rejection for dt in (-100,-50,0,50,100)}|set(range(181900,182201,50))
    node=Mock()
    received=[]
    wire=Wire(node,0,decision_projection=True)
    wire.subscribe(cls,TOPIC,received.append,10)
    receive=node.create_subscription.call_args.args[2]
    for frame in run.frames({'motion','wire:'+TOPIC}):
        ms=frame['sim_ms']
        entries=frame.get('wire',{}).get(TOPIC,[])
        total+=len(entries)
        if not entries or ms//2000 in covered and ms not in focus:
            continue
        covered.add(ms//2000)
        for rec in entries:
            require(rec['source']=='S.rx' and rec['type']==_LD,'订阅来源')
            raw=zlib.decompress(b64decode(rec['cdr_zlib']))
            start=perf_counter_ns()
            original=deserialize_message(raw,cls)
            elapsed=perf_counter_ns()-start
            n=len(original.obstacle_map_context.occupied_cells)
            start=perf_counter_ns()
            subset=decision_fields(raw,cls)
            latency=perf_counter_ns()-start
            cells[n]+=1
            if n>1:
                full.append(elapsed)
                fast.append(latency)
                require(subset is not None and list(vars(subset))==names,'字段或布局变化')
                for key in names:
                    require(getattr(original,key)==getattr(subset,key),f'{ms} ms 字段不同 {key}')
            else:
                require(subset is None,'小消息应走完整解码')
            wire.origin=rec['clock_origin_ms']
            receive(raw)
            item,=wire.drain()['wire'][TOPIC]
            value=received.pop()
            require(zlib.decompress(b64decode(item['cdr_zlib']))==raw and all(
                item[k]==rec[k] for k in ('source','type','clock_origin_ms','ros_ns','sdk_ms','clock'))
                and clean(decision(original,wire.origin))==clean(decision(value,wire.origin))
                and value.behavior_decision==original.behavior_decision,'归档字节、时钟或决策不一致')
            samples.append([ms,rec['sequence'],n,len(raw)])
    require(len(covered)>=90 and len(fast)>80 and max(cells)>=23520 and
            any(22800<=v[0]<=22900 for v in samples) and samples[-1][0]>=182100,'样本不足')
    return dict(source=SOURCE,token=TOKEN,slot=973,manifest=entry['manifest'],layout=_LD_LAYOUT,
                recording=digest_file(ROOT/'adapter/recording.py'),fields=names,observed=total,
                bins=len(covered),checked=len(samples),projected=len(fast),cells=sorted(cells.items()),
                median_full_ms=median(full)/1e6,median_fields_ms=median(fast)/1e6,samples=samples)


if __name__=='__main__':
    data=audit()
    print(json.dumps({k:v for k,v in data.items() if k not in ('samples','cells')},ensure_ascii=False))
    with Path(__file__).with_name('decision-projection-973-'+data['recording'][:12]+'.json').open('x') as stream:
        json.dump(data,stream,indent=2,allow_nan=False,ensure_ascii=False)
