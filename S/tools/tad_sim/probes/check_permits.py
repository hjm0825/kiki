"""Recheck one isolated permission trace from SQLite, ROS map readbacks and P1 log."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys


def check(out):
    assert (out/'before.json').read_bytes()==(out/'after.json').read_bytes()
    result=json.loads((out/'result.json').read_bytes())
    expired='expired' in result
    mode='expired' if expired else 'permits'
    token=result[mode]['token']
    path=out/'S/runs/tad-sim/runs'/token
    with sqlite3.connect(f'file:{path}/history.db?mode=ro',uri=True) as db:
        frames={int(t):json.loads(raw) for t,raw in db.execute('select t,data from frames order by t')}
        events=[json.loads(raw) for raw, in db.execute('select data from events order by rowid')]
    assert list(frames)==list(range(0,len(frames)*50,50))
    assert all(f['traffic_input_source']=='scene' and not f['fixed_inputs'] for f in frames.values())
    topic,service=[json.loads((path/file).read_bytes()) for file in ('map-readback.json','route-map-service.json')]
    assert not topic['differences'] and not service['differences'] and topic['graph']==service['graph']
    overlay=topic['graph']['traffic']
    assert {v['id'] for v in overlay}=={'s_17','S_stop_A1','S_stop_A2'}
    routes=[(t,s) for t,f in frames.items() for s in f['navigation']['routes']]
    assert any(len(r['curves'])==3 and all(abs(c['end'][0]-x)<.25
               for c,x in zip(r['curves'],(18,29,37))) for _,r in routes)
    def records(name):
        rows=[r for f in frames.values() for r in f['world']['permits'][name]]
        assert rows==[e['params'] for e in events if e['action']=='traffic_'+name]
        return rows
    sends,replies=records('sends'),records('replies')
    assert [s['seq'] for s in sends]==list(range(1,len(sends)+1))
    names=[s['action'].split('/')[0] for s in sends]
    expected=['early']+['wrong']*3+['expired' if expired else 'valid']+['repeat']*3
    if not expired:
        expected+=['old','expired']
    assert names==expected+['ack'] and not sends[0]['visit']['inside']
    for offset in (1,5):
        t=sends[offset]['sent_ms']
        assert [s['sent_ms'] for s in sends[offset:offset+3]]==[t,t+100,t+200]
    assert all(s['raw']['point']['x']==(18 if name in ('wrong','repeat') else 17)
               for s,name in zip(sends,names))
    if not expired:
        assert sends[4]['raw']==sends[8]['raw']
        assert any(r['seq'] is None and r['candidates']==[5,9] for r in replies)
    assert [r['seq'] for r in replies]==([5,9] if expired else [5,None,10,11])
    for r in replies:
        assert all(sends[i-1]['raw']==r['raw'] for i in r['candidates'])
    checks=[c for f in frames.values() for c in f['navigation']['checks']]
    with (path/'native-planning.log').open('rb') as log:
        for c in checks:
            log.seek(c['offset'])
            assert log.readline().decode().strip()==c['line']
    area=[c for c in checks if c['kind']=='area']
    assert len(area)==len(sends) and 'XXXX' in area[0]['line']
    allow=[c for c in checks if c['kind']=='allow']
    assert len(allow)==2
    def state(t):
        return (frames[t]['navigation']['latest'] or {}).get('run_state')
    visits=[]
    for i,(entry,stop,index) in enumerate([('west','A1',4),('east','A2',8)]):
        release=sends[index]['sent_ms']
        v=sends[index]['visit']
        assert (v['visit'],v['entry'],v['stop'])==(i+1,entry,stop)
        waiting=next(t for t in frames if t>=v['entered_ms'] and state(t)==5)
        assert any(c['kind']=='wait' and v['entered_ms']<=c['read_ms']<=release for c in checks)
        assert all(state(t)==5 and abs(frames[t]['speed'])<=.05 for t in range(waiting,release+1,50))
        assert release<=allow[i]['read_ms']<=release+500
        moving=next(t for t in frames if t>release and abs(frames[t]['speed'])>.05)
        visits.append(dict(**v,waiting_ms=waiting,release_signal_ms=release,allow_log=allow[i],
                           state_1_ms=next(t for t in frames if t>release and state(t)==1),
                           moving_ms=moving,speed=frames[moving]['speed']))
    return dict(mode=mode,token=token,snapshot=result[mode]['snapshot'],frames=len(frames),
                hashes={file:sha256((path/file).read_bytes()).hexdigest() for file in
                        ('traffic-map.json','history.db','native-planning.log','manifest.json')},
                map=overlay,route=routes[0],visits=visits,callbacks=area,replies=replies,
                sends=[dict(s,state=state(s['sent_ms']),speed=frames[s['sent_ms']]['speed'],
                            x=frames[s['sent_ms']]['x']) for s in sends])


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1])),ensure_ascii=False,indent=2))
