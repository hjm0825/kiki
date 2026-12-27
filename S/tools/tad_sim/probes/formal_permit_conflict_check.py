"""Q23.8 临时内存中序列化和解码两路报文，以关闭试跑校验回调提取。"""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from adapter.editable_world import Owner,Receiver
from adapter.traffic_permits import TOPIC
from formal import PLAN,approved,digest,require
from formal_native_inputs import frozen_car
from formal_permit_conflict import Conflict,GLOBAL,callbacks
from formal_permits import geometry
from formal_scene import BUNDLE
from formal_visit import path,program
from probes.isolated import ROOT
from formal_gate import DOCS,PILOT,REVIEWS
from recording_storage import logs,open_log
from release_store import digest_file
from site_map import SiteMap


def exercise(row,base):
    shape = frozen_car()['envelope_m']
    cfg = program(row,base)
    world = Owner(row['id'],1,shape,[],[],program=cfg)
    reader = Receiver(row['id'],1,program=cfg,shape=shape)
    scenario = Conflict(row)
    results = []
    for i,(x,y) in enumerate(path(row['params'])):
        ms = i*50
        state = SimpleNamespace(x=x,y=y,yaw=0.,speed=1.)
        raw = []
        packet = json.loads(json.dumps(world.step(ms,state,[],[],publish=raw.append)))
        reader.accept(ms,packet,[],[],state)
        permit = packet['permits']
        require(not permit['replies'] and raw==[r['raw'] for r in permit['sends']],'区域事件来源')
        item = scenario.step(ms,permit)
        if item:
            results.append(dict(item,pose=[x,y]))
    scenario.finish()
    return results


def codec(items):
    from adapter.recording import Wire
    from adapter.traffic_permits import ORIGIN_MS
    from geometry_msgs.msg import PointStamped
    from pilot_readback import decode
    recorder = Wire(None,ORIGIN_MS)
    for item in items:
        raw = item['raw']
        msg = PointStamped()
        msg.header.frame_id = raw['header']['frame_id']
        msg.header.stamp.sec = raw['header']['stamp']['sec']
        msg.header.stamp.nanosec = raw['header']['stamp']['nanosec']
        msg.point.x = raw['point']['x']
        recorder.sdk_ms = item['ms']
        recorder.save(item['topic'],msg,'S.tx')
        data = recorder.drain()
        require(set(data['wire'])=={item['topic']} and not data['safety_events'],'额外话题')
        rec, = data['wire'][item['topic']]
        got = decode(rec)
        require(rec['sequence']==item['index'] and rec['sdk_ms']==rec['observed_sdk_ms']==item['ms']
                and rec['clock']=='simulation' and got==msg and
                {k:getattr(got.point,k) for k in 'xyz'}==raw['point'],'报文序列化往返')
        item['cdr_digest'] = digest(rec['cdr_zlib'])
    return items


def check(closed,folder):
    from history import read_run
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    state = closed/'S/runs/tad-sim'
    rows = approved(state)[0]
    sample = next(r for r in rows if r['clause']=='Q23.1' and r['params']['entry']=='1'
                  and r['params']['event']=='入区' and not r['params']['delay_s'])
    base = geometry(SiteMap.load(state,BUNDLE),sample)[0]
    old = folder/'visit-check-4092.json'
    prior = json.loads(old.read_bytes())
    by_cid = {x['cid']:x for x in prior['records']}
    records = []
    for i,row in enumerate(rows):
        if row['clause']!='Q23.8':
            continue
        seq = codec(exercise(row,base))
        cid = digest(row)
        before = by_cid[cid]
        require([m['raw'] for m in seq if m['topic']==TOPIC]==[x['raw'] for x in before['sends']] and
                [dict(index=m['index']-1,code=m['raw']['point']['x']) for m in seq if m['topic']==GLOBAL]
                ==before['planned_global_only'] and before['positions']==[3*i+j for j in (1,2,3)],'原报文或位置变化')
        records.append(dict(cid=cid,positions=before['positions'],entry=row['params']['entry'],inputs=seq))
    flow = folder/'permit-check-21-flow.json'
    original = json.loads(flow.read_bytes())
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS and original['plan']==prior['plan']==PLAN,'旧档来源')
    pilots = []
    for entry in original['pilot']:
        root = ROOT.parent/PILOT/'runs'
        token = entry['token']
        require(digest(reviews[token])==entry['review_digest'] and
                not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'试跑身份')
        run = read_run(root,token)
        require(run.locked and run.status=='complete' and entry['manifest']==digest_file(run.path/'manifest.json'),
                '试跑清单')
        file, = logs(run.path,'glog/move_base*')
        with open_log(run.path,file) as src:
            lines = list(src)
        observed = list(callbacks(lines))
        checks = [e for e in observed if 'check' in e]
        received = [e for e in observed if 'topic' in e]
        end, = [e for e in observed if 'curve_end' in e]
        require(all(e['topic']==TOPIC and e['line']<end['line'] for e in received)
                and len(received)==len(entry['wire_sent']) and sum(e['run'] for e in received)==len(entry['wire_replies'])
                and all(e['check']=='wait' for e in checks) and checks[0]['line']==end['line']+1
                and len(checks)==entry['control']['wait']['count'],'日志与旧试跑不符')
        read = [a for f in run.frames({'navigation'}) for a in f['navigation']['checks'] if a['kind']=='wait']
        require(len(read)==entry['checks']['wait'] and len(read)<=len(checks)
                and all(a['line'].endswith(lines[e['line']-1].strip()) for a,e in zip(read,checks)),
                '导航读入的等待记录与完整日志前缀不符')
        pilots.append(dict(slot=entry['slot'],token=token,file=str(file.relative_to(run.path)),received=received,
                           curve=end,first=checks[0],last=checks[-1],logged=len(checks),read=len(read),
                           last_read=read[-1],outside_recorded_checks=[lines[e['line']-1].strip() for e in checks[len(read):]]))
    require(len(records)==8 and [x['slot'] for x in pilots]==[13,14,15],'范围不符')
    return dict(plan=PLAN,source=closed.name,formal_executed=0,records=records,pilot=pilots,
                previous={f.name:digest_file(f) for f in (old,flow)},
                scope='Q23.8 仅在内存做序列化，不发布。旧档为 Q23.1，未检验真实全局回调或消息跨话题到达顺序。')


if __name__=='__main__':
    print(json.dumps(check(*[Path(v).resolve() for v in sys.argv[1:]]),ensure_ascii=False,indent=2))
