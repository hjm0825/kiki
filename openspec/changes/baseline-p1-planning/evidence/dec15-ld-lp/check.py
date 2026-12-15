"""复查已记录的观测基线。断言记录当前实现（含异常），不规定后续业务策略。"""
import json
import sys
from pathlib import Path
from math import isclose

base = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent


def read(name):
    return list(map(json.loads, (base/(name+'.jsonl')).read_text().splitlines()))


def rows(data,name):
    return [r for r in data if r['name']==name]


ld,lp = read('ld'),read('lp')
assert (len(ld),len(lp))==(79,130)
assert all(r['hits']==[False]*4+[True] and r['pixels']==[0,0,0,0,255] for r in read('grid'))
for case in ('missing','old','rollback'):
    points=rows(ld,case)
    assert [p['stream'] for p in points]==list(range(8))
    expected=[0,1,5] if case!='old' else [0,5]
    assert [p['stream'] for p in points if p['reason'].startswith('INPUT_NOT_READY')]==expected
assert [r['valid'] for r in rows(ld,'grid')]==[True,True,False]
assert [r['stop'] for r in rows(lp,'ld_grid')]==[False]*3
assert rows(ld,'bad_path')[0]['recovery'] and not rows(ld,'bad_path')[0]['match']
assert rows(ld,'bad_map')[0]['valid']
for case in ['severe','stale_perception','cross','multi','merge','late','empty_prediction']:
    raw=rows(ld,case)[0]
    applied=rows(lp,'ld_'+case)[0]
    assert raw['called'] and raw['stop'] and raw['valid']
    assert raw['stamp']==applied['source']==raw['ms']*1000000
    assert applied['accepted'] and applied['stop'] and applied['max']==0
assert not rows(ld,'skip')[0]['called'] and not rows(lp,'ld_skip')[0]['accepted']
assert rows(ld,'lead')[0]['behavior']==2 and isclose(rows(ld,'lead')[0]['gap'],0.8)
assert rows(ld,'late')[0]['tau']>6 and rows(ld,'late')[0]['tail'][0]
assert rows(ld,'short_window')[0]['window'][1]==4 and rows(ld,'beyond')[0]['window'][1]==10
assert [r['stop'] for r in rows(ld,'clear')[-3:]]==[True,True,False]
assert [r['narrow'] for r in rows(ld,'far')]==[False,False,True,True,True]
assert rows(ld,'drop')[0]['narrow'] and rows(ld,'near')[-1]['entry']
assert 'history_reused=1' in rows(ld,'near')[-1]['history']
assert rows(ld,'moving')[0]['obstacles']==1
assert rows(ld,'same_id')[-1]['center_mm'][0][1]==2000
assert all(r['recovery'] and not r['passable'] for r in rows(ld,'blocked'))
assert not rows(ld,'exit')[-1]['narrow']
for case in ['empty','bad_curve']:
    assert not any(rows(lp,case)[0]['sent'])
assert rows(lp,'arrive')[0]['sent']==[True,False,False]
assert rows(lp,'respawn')[0]['paths']==[542,762,762]
assert [r['takeover'] for r in rows(lp,'takeover')]==[True]*4+[False]*2
assert rows(lp,'short')[0]['snap'][-1]==100
assert rows(lp,'stop_only')[0]['snap'][-1]==4
assert [rows(lp,k)[0]['cmd'] for k in ['pause','cancel_first','late_decider','cancel_repeat','after_cancel','after_cancel_again']]==[8,9,8,9,9,0]
for case in ['left','right','low']:
    assert rows(lp,case)[0]['hits']==[150,-1]
for case in ['high','blocked','no_permission']:
    assert rows(lp,case)[0]['hits']==[150,150]
assert rows(lp,'left')[0]['dy']>0>rows(lp,'right')[0]['dy']
for case in ['unknown','old_source','timeout','replaced','old_record']:
    assert not rows(lp,case)[0]['accepted']
assert rows(lp,'rollback')[0]['speed']==0.25
assert [r['max'] for r in rows(lp,'zero')][:3]==[1]*3
assert isclose(rows(lp,'zero')[-1]['max'],(0.6/2.5)**0.5,abs_tol=1e-6)
assert all(r['max']==0 for r in rows(lp,'stop'))
for case in ['one','far','opposite','geometry','kinematic','intrusion','inside_timeout']:
    row=rows(lp,case)[0]
    assert row['stop'] and row['max']==0
assert rows(lp,'active')[0]['enter']==2 and rows(lp,'active')[0]['active']
assert rows(lp,'active')[0]['v20'] < rows(lp,'speed_up')[0]['v20'] < rows(lp,'exit_before_end')[0]['v20']
assert rows(lp,'exit')[-1]['dy']==0 and not rows(lp,'exit')[-1]['active']
c1=json.loads((base/'control.json').read_text())['tracker']
assert c1['reverse'][0]['reason']=='unsupported trajectory frame/chassis/direction'
assert c1['invalid_nan'][0]['reason']=='invalid trajectory points'
assert all(t['target']>0 for t in c1['zero'])
print('LD',len(ld),'LP',len(lp),'C1',sum(map(len,c1.values())))
for name in ('timeline1/cancel','timeline1/pause','timeline2/cancel','timeline2/pause','timeline2/repeated'):
    data=read(name)
    assert all(r[0]==i*50 for i,r in enumerate(data))
    events=[e for r in data for e in r[-1]]
    on_pause=name.endswith('pause')
    start=next(e[1] for e in events if e[0] in ('pause','cancel','inject_cancel'))
    stopped=next(r[0] for r in data if r[0]>=start and r[2]==0)
    action=next(e for e in events if e[0]=='action')
    assert action[2:]==([4,True] if on_pause else [5,False])
    feedback=[e[1:] for e in events if e[0]=='feedback']
    assert any(f[1]==(2 if on_pause else 9) for f in feedback)
    if on_pause:
        assert any(e[0]=='traj' and e[2]==8 and e[4]==0 for e in events)
    if name.endswith('repeated'):
        assert sum(e[0]=='inject_cancel' for e in events)==2
        assert sum(e[0]=='old_decider' for e in events)==3
    print(name,'trigger',start,'first zero',stopped,'action',action[1:],'feedback',feedback)
