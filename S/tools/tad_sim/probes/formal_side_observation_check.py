"""按试跑识别检测范围、观测与真值。编号替换只在已解码副本上做对照。"""
import base64
import json
from pathlib import Path
import zlib

from adapter.adapter_core import Pose2D
from adapter.observation import Sample
from formal import PLAN,digest,require
from formal_gate import DOCS,PILOT,REVIEWS
from formal_native_inputs import frozen_car
from formal_side_observation import Watch,overlap,rename
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def measure(run,review):
    from perception_fuse_msgs.msg import DetectedObjectArray
    from rclpy.serialization import deserialize_message,serialize_message
    shape = frozen_car()['envelope_m']
    topic = '/perception/prediction/objects'
    area = run.manifest['snapshot']['business']['elements']['q25_area']
    require(area['points']==[[175.,367.],[205.,367.],[205.,373.],[175.,373.]] and
            area['distance']==3 and area['mode']=='left','左侧试跑范围')
    marks = {}
    streams = {t:Watch(t) for t in (0,2000)}
    changes,series = [],[]
    example = since = previous = None
    for f in run.frames({'world','observation','motion'}):
        t = f['sim_ms']
        o,b = f['observation'],f['pilot_business']
        require(t==len(series)*50==f['sdk_ms']==o['sample_ms']==o['delivered_ms']==b['sdk_ms']
                and f['world']['token']==run.run_id and not f['collision'],'时刻、场次或接触')
        pose = Pose2D(f['x'],f['y'],f['yaw'])
        active = 175<=pose.x<205 and 367<=pose.y<=373
        truth = f['objects']
        occupied = False
        if truth:
            target, = truth
            marks.setdefault('target',t)
            require(target['source']=='S' and target['script_id']==25 and target['source_ms']==t
                    and target['created_ms']==marks['target'] and target['id']==b['target'],'目标代次')
            occupied = active and overlap(pose,shape,target,'左')['occupied']
        since = (t if since is None else since) if occupied else None
        require((active,occupied,since,0 if since is None else t-since,None)==
                (b['active'],b['occupied'],b['occupied_since_ms'],b['occupied_ms'],b['algorithm_ack']),
                '原始真值占用与时间')
        if occupied:
            marks.setdefault('occupied',t)
        raw = zlib.decompress(base64.b64decode(o['cdr_zlib'][topic],validate=True))
        msg = deserialize_message(raw,DetectedObjectArray)
        require(msg.header.stamp.sec*1000+msg.header.stamp.nanosec/1e6==1000+t and
                [a.id for a in msg.objects]==o['capture']['ids']==[a['id'] for a in o['objects']],'检测帧或编号')
        seen = alias = None
        if msg.objects:
            marks.setdefault('visible',t)
            det, = msg.objects
            obs, = o['objects']
            require(det.label==obs['kind']=='pedestrian' and len(det.predicted_trajectory)==101
                    and det.id==target['id'] and det.pose.position.x==obs['x'] and det.pose.position.y==obs['y'],
                    '原检测与目标未匹配')
            seen = overlap(pose,shape,obs,'左')['occupied']
            require((active and seen)==occupied,'有观测时的占用与真值不符')
            if t>=marks['visible']+50:
                sample = Sample(t,t,o['expires_ms'],pose,o['objects'],[],[],b'',None)
                changed = rename(sample,det.id,det.id+1)
                alias = changed.objects[0]['id']
                require(overlap(pose,shape,changed.objects[0],'左')['occupied']==seen,'换号改变几何')
                if example is None:
                    old = det.id
                    det.id = alias
                    new = serialize_message(msg)
                    decoded = deserialize_message(new,DetectedObjectArray)
                    require(decoded.objects[0].id==alias and new!=raw,'编号变化未进入报文')
                    decoded.objects[0].id=old
                    require(decoded==deserialize_message(raw,DetectedObjectArray),'编号以外内容改变')
                    example = dict(ms=t,truth_id=old,alternate_id=alias,occupied=seen)
        refs = [w.step(t,active,seen) for w in streams.values()]
        key = (active,occupied,seen,alias,refs)
        if key!=previous:
            changes.append(dict(ms=t,active=active,truth=occupied,seen=seen,alternate_id=alias,
                                immediate=refs[0],two_seconds=refs[1],speed=f['speed']))
        previous = key
        series.append((t,active,occupied,seen,alias))
    require(example and len(series)==review['count'] and
            all(marks.get(k)==review['frames'].get(k) for k in ('occupied','target','visible')),'原试跑标记')
    return dict(slot=review['slot'],audit=review['audit'],token=run.run_id,marks=marks,changes=changes,
                frames=len(series),visible=sum(s[3] is not None for s in series),example=example,
                frames_occupied=sum(s[2] for s in series),series_digest=digest(series))


def check():
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (ROOT.parent/DOCS/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'原复核变化')
    records = []
    root = ROOT.parent/PILOT/'runs'
    for token,v in sorted(reviews.items(),key=lambda a:a[1]['slot']):
        if v['slot'] not in (19,20,21,28):
            continue
        require(not any((root/token/('history.db'+s)).exists() for s in ('-wal','-journal')),'未关闭')
        run = read_run(root,token)
        require(run.locked and run.manifest['pilot']==v['config'] and run.status=='complete','试跑身份')
        records.append(dict(manifest=digest_file(run.path/'manifest.json'),**measure(run,v)))
    require([x['audit'] for x in records]==['missing','verified','verified','verified'],'诊断与补测范围')
    return dict(plan=PLAN,records=records,formal_executed=0,
                scope='Q25.4 旧档及检测编号内存对照。19 号缺诊断，28 号补测独列。计时为参考，不等于 P1 生效。')


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=False,indent=2,allow_nan=False))
