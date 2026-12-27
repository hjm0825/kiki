"""三份已关闭试跑。只对齐算法入口标志和 LD 消息，不把通过或停车直接当作达标。"""
from collections import Counter
import json
from pathlib import Path

import yaml

from first_trace import T100
from formal import PLAN,digest,require
from formal_entry_width import first_width,progress,close
from formal_gate import DOCS,PILOT,REVIEWS
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def inspect_gate(run,base,passage):
    from first_wire import LD
    from pilot_readback import decode
    shape = yaml.safe_load(T100.read_bytes())['envelope_m']
    params = json.loads((run.path/'module-readback.json').read_bytes())
    require(params['token']==run.run_id and not params['differences'],'参数回读')
    buffer = params['parameters']['local_decision_node/narrow_passage.obstacle_buffer']
    marker = base['algorithm']['ld_entry']
    marks = passage['marks']
    counts = Counter()
    first = None
    ready = None
    for i,f in enumerate(run.frames({'wire:'+LD})):
        t = f['sim_ms']
        require(t==i*50,'决策时序')
        for rec in f.get('wire',{}).get(LD,[]):
            require(rec['type']=='ld_local_decision_output_msgs/msg/LocalDecisionFrameMsg'
                    and rec['source']=='S.rx' and 0<=rec['observed_sdk_ms']<=t,'决策消息来源')
            msg = decode(rec)
            n = msg.scene_recognition.narrow_passage_info
            counts['received'] += 1
            if not n.entry_center_valid:
                continue
            counts['center'] += 1
            for field in ('entry_path_ready','geometry_passable','passable','need_stop'):
                counts[field] += int(getattr(n,field))
            source = round(msg.header.timestamp*1000)-rec['clock_origin_ms']
            require(0<=source<=t and msg.header.source=='local_decision','源时钟或来源')
            if first is None:
                require(source==marker['source_ms'] and t==marker['ms'] and
                        all(close(x,y) for x,y in zip(marker['point'],[n.entry_center_x,n.entry_center_y])),
                        '首条入口标志与 LD 不同步')
                first = dict(ms=t,source_ms=source,sequence=rec['sequence'],payload=digest(rec['cdr_zlib']),
                             decision_distance_m=n.entry_distance,front_to_entry_m=marks['ld_entry']['front_to_entry_m'],
                             **first_width(msg,base['width_m'],shape,buffer))
            if n.entry_path_ready and ready is None:
                ready = dict(ms=t,source_ms=source,payload=digest(rec['cdr_zlib']))
    require(first and i+1==passage['count']==base['sweep']['frames']==run.manifest['frame_count']
            and passage['violations']==base['sweep']['violations'] and passage['unresolved']==base['sweep']['unresolved'],
            '历史测量或帧数')
    mark = base['algorithm'].get('ld_entry_ready')
    require((ready is None and mark is None) or (ready and mark and ready['ms']==mark['ms']
            and ready['source_ms']==mark['source_ms']),'就绪时刻不一致')
    return dict(slot=base['slot'],token=run.run_id,manifest=base['manifest'],frames=i+1,counts=counts,first=first,
                ready=ready,motion=progress(passage),marks_ms={k:v['ms'] for k,v in marks.items()},
                stops_ms=[s['confirmed']['ms'] for s in passage['stops']],final=passage['final'])


def check():
    repo = ROOT.parent
    folder = repo/DOCS
    root = repo/PILOT/'runs'
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'试跑复核文件')
    refs = [folder/'formal'/name for name in ('narrow-straight-check.json','passage-check-21.json')]
    a,b = [json.loads(p.read_bytes()) for p in refs]
    require(a['plan']==b['plan']==PLAN and len(a['pilot'])==len(b['pilot'])==3,'历史范围')
    records = []
    for x,y in zip(a['pilot'],b['pilot']):
        token = x['token']
        require(token==y['token'] and not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),
                '试跑未关闭')
        run = read_run(root,token)
        require(run.status=='complete' and run.locked and run.manifest['mode']=='pilot' and
                x['manifest']==y['manifest']==digest_file(run.path/'manifest.json') and
                x['review_digest']==y['review']==digest(reviews[token]) and
                reviews[token]['slot']==x['slot']==y['slot'] and reviews[token]['audit']=='verified',
                '试跑身份')
        records.append(inspect_gate(run,x,y['passage']))
    require([r['slot'] for r in records]==[7,8,9],'试跑顺序')
    return dict(plan=PLAN,previous={p.name:digest_file(p) for p in refs},records=records,formal_executed=0,
                scope='仅复算三份居中门洞首次入口消息。按接收记录计数，运动结果不代表正式结论。')


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=False,indent=2,allow_nan=False))
