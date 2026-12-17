"""Two crossings through a concave area on the private straight. No campaign data."""
import json
import time

from timing import archived


def draft():
    elements=dict(A=dict(kind='traffic',zone=17,entries={'west':'A1','east':'A2'},
                         points=[[12,-2],[21,-2],[21,1],[24,1],[24,-2],[34,-2],[34,2],[12,2]]),
                  west=dict(kind='trigger',points=[[12,-2],[12,2]]),
                  east=dict(kind='trigger',points=[[24,-2],[24,1]]),
                  A1=dict(kind='stop',points=[[18,0]]),A2=dict(kind='stop',points=[[29,0]]))
    def event(condition=None,**fields):
        cmd=dict(op='permit',target='A',**fields)
        return dict(condition=condition or dict(type='manual'),actions={'send':dict(command=cmd)})
    events=dict(early=event(dict(type='line',points=[[11,-2],[11,2]])),
                hold=event(dict(type='region',target='A',edge='enter'),mode='none'),
                wrong=event(mode='count',send_zone=18,interval_ms=100,count=3),
                valid=event(),old=event(replay_seq=5),expired=event(metadata=dict(expires_ms=0)),
                repeat=event(mode='periodic',interval_ms=100,duration_ms=250,send_zone=18),
                ack=event(mode='reply',interval_ms=100))
    return dict(added=elements,events=events)


def drive(control,job,mode):
    deadline=time.monotonic()+68
    state=0
    due=0
    while time.monotonic()<deadline and not job.completed.wait(.025):
        packet=control.latest(job).get('packet')
        if not packet:
            continue
        f=packet['frame']
        w=f['world']
        t=packet['sample_ms']
        v=w['permits']['visits']['A']
        waiting=(f['navigation']['latest'] or {}).get('run_state')==5
        if t<due:
            continue
        if state==0 and waiting and v['visit']==1:
            due=t+1000
            state=1
            continue
        if state==1 and waiting:
            name='wrong'
        elif state==2 and waiting:
            name='expired' if mode=='expired' else 'valid'
        elif state==3 and waiting and v['visit']==2:
            name='repeat'
        elif state==4 and waiting:
            name='ack' if mode=='expired' else 'old'
        elif state==5 and mode=='expired':
            if f['x']>31:
                break
            continue
        elif state==5:
            name='expired'
        elif state==6:
            name='ack'
        elif state==7 and f['x']>31:
            break
        else:
            continue
        control.world_action(job.token,dict(request_id=name,scene_epoch=w['epoch'],trigger=name))
        state+=1
        due=t+700


def report(path,digest):
    frames=archived(path)
    rows=[]
    last=None
    for t,f in frames.items():
        assert f['traffic_input_source']=='scene' and not f['fixed_inputs']
        p=f['world']['permits']
        v=p['visits']['A']
        state=(f['navigation']['latest'] or {}).get('run_state')
        key=(v['visit'],v['inside'],state,abs(f['speed'])>.05)
        if key!=last or p['sends'] or p['replies']:
            rows.append(dict(ms=t,x=f['x'],speed=f['speed'],visit=v['visit'],inside=v['inside'],
                             entry=v.get('entry'),stop=v.get('stop'),state=state,
                             sent=[s['action'] for s in p['sends']],reply=[r['seq'] for r in p['replies']]))
        last=key
    topic,service=[json.loads((path/name).read_bytes()) for name in ('map-readback.json','route-map-service.json')]
    assert topic['graph']==service['graph'] and len(topic['graph']['traffic'])==3
    return dict(token=path.name,snapshot=digest,steps=len(frames),rows=rows)
