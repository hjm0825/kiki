"""Recheck supplemental D10 and the retrospective S viewer observations.

Run from the project root. All earlier assessments, inputs and recordings
are read-only. This verifier cannot turn a playback into an acceptance.
"""
from pathlib import Path
import hashlib
import json


ROOT=Path.cwd().resolve()
HOME=Path.home().resolve()
PROOF=ROOT/'openspec/changes/implement-p2-product/evidence'


def check(valid, subject):
    if not valid:
        raise ValueError(str(subject))


def read(path):
    return json.loads(path.read_bytes())


def lines(path):
    return [json.loads(b) for b in path.read_bytes().splitlines()]


def sha(path):
    result=hashlib.sha256()
    with path.open('rb') as src:
        for block in iter(lambda:src.read(1024*1024),b''):
            result.update(block)
    return result.hexdigest()


def evidence(parent,name):
    path=parent/name
    check(path.resolve().is_relative_to(parent.resolve()) and path.resolve()==path and path.is_file(),name)
    return path


def verify():
    pin=read(PROOF/'candidate-d-review.json')
    for base,files in pin['sha256'].items():
        for name,expected in files.items():
            check(sha(evidence(HOME/base,name))==expected, name)
    appendix=PROOF/'candidate-d-rebind.json'
    check(sha(appendix)=='318e94149f336ad7b7c6c936463c5c42ef6b69074c25e535a39aac791c3db6fb', appendix)
    d=read(appendix)
    for key in ('paired','playback'):
        check(sha(evidence(HOME,d[key]))==d[key+'_sha256'],key)
    base=ROOT/'S/runs'/d['campaign']
    for name,expected in d['source'].items():
        check(sha(evidence(base,name))==expected,name)
    slots={row['run_id']:row for row in d['runs']}
    check([r['slot'] for r in slots.values()]==[3733,3760,3763,3796,3814], '补充原位')
    check([r['verdict'] for r in slots.values()]==['缺证','符合','缺证','符合','未触发'],'保留原判')
    check(sum(r['frames'] for r in slots.values())==10969 and
          sum(r['frames'] for r in slots.values() if r['evaluated'])==5037,'完整录制与原审查分列')
    for ident,row in slots.items():
        target=base/'runs'/ident
        check(len(row['origin_sha256'])==10,ident)
        for name,expected in row['origin_sha256'].items():
            check(sha(evidence(target,name))==expected,(ident,name))
    w=HOME/pin['workbenches']['reviewD10']
    reviews=lines(w/'playback.jsonl')
    check(len(reviews)==5 and set(slots)=={r['run_id'] for r in reviews},'双入口位置')
    check(read(w/'verification.jsonl')==dict(mode='all',historical=False,observations=5,
                                         openings=10,command_channel=False),'只读入口')
    for r in reviews:
        ident=r['run_id']
        pos=slots[ident]
        at=55050 if pos['slot'] in (3733,3763) else pos['focus_ms']
        check(set(r['entries'])=={'report','playlist'},ident)
        for entry in r['entries'].values():
            view=entry['view']
            check(entry['at_ms']==entry['initial_ms']==view['t']==at and view['status']=='ok' and
                  view['visible'] is True and view['run_id']==ident and len(entry['lanes'])==7 and
                  len({v['label'] for v in entry['lanes']})==7, (ident,at))
    for batch,numbers,samples,target in [('compareD4',[271,652,3181,3715],1441,30300),
                                         ('compareD7',[1,3823,3850,3871,4021],1277,34350)]:
        w=HOME/pin['workbenches'][batch]
        v=read(w/'verification.jsonl')
        check(v['mode']=='comparison' and v['command_channel'] is False and v['launched']==0 and
              v['slots']==numbers and v['matched']==numbers[:1],batch)
        rows=lines(w/'comparison.jsonl')
        check([r['slot'] for r in rows]==numbers,batch)
        r=rows[0]
        check(r['status']=='同窗观测' and r['source']['p1']['frames']==r['source']['p2']['frames']
              ==r['window']['samples']==samples and len(r['proof']['metrics'])==7 and
              r['window']['duration_ms']==(samples-1)*50 and r['native_openings']==1 and
              r['native']['at_ms']==r['native']['view']['t']==target and
              r['native']['view']['run_id']==r['run_id'] and r['native']['view']['visible'] is True,batch)
        check(len(lines(w/'comparison-frames.jsonl'))==16 and
              all(x['status'] in ('仅列原判','缺证') and x['reason'] and x['native_openings']==0 and
                  x['curves'] is False and x['deltas'] is False for x in rows[1:]),batch)
    print('D10 5 份录制，10 个双向入口。两组同窗 32 个动作帧，7 项拒绝分支。原判保留。')


if __name__=='__main__':
    verify()
