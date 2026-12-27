"""使用现有 ROS 消息类和 S 发布函数做内存往返。不创建节点、发布者或调度任务。"""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from adapter.observation import Sensor
from first_cases import observation
from formal import PLAN,digest,require
from formal_native_inputs import frozen_car
from probes.formal_wall_gap_check import runtime,wire
from release_store import digest_file
import representative_s04 as s04
from representative_s04_probe import Reference
from representative_s04_replay import CLOUD,GRID,OBJECTS_TOPIC,publications
from representative_s04_world import Owner,Receiver,Runtime,program

TOPICS = (OBJECTS_TOPIC,GRID,CLOUD)


def emit(node,mirror,ms,pose,entities):
    from adapter.tad_ros_runtime import TadRosRuntime
    sent = {k:[] for k in TOPICS}
    node.pub = {k:SimpleNamespace(publish=out.append) for k,out in sent.items()}
    node.sim_ms,node.state = ms,pose
    TadRosRuntime._traffic(node,None,entities)
    record = node.observation
    expected,log = mirror.step(ms,pose,entities)
    require(expected is not None and digest(log)==digest({k:record[k] for k in log})
            and all(len(arr)==1 for arr in sent.values()),'S04 内存观测与调用次数')
    publications(record,expected)
    checked = {k:wire(k,ms,record['cdr_zlib'][k],sent[k][0])[0] for k in TOPICS}
    return dict(ms=ms,truth=[v['id'] for v in entities],ids=record['capture']['ids'],
                missed=record['capture']['missed'],cloud=record['cloud_points'],occupied=record['occupied'],
                prediction=sum(len(obj.predicted_trajectory) for obj in sent[OBJECTS_TOPIC][0].objects),
                fields_sha256=digest(checked))


def inspect(row):
    ref = Reference(row)
    p = row['params']
    shape = frozen_car()['envelope_m']
    node,mirror = runtime(shape),Sensor(observation())
    if s04.blockers(row):
        source = Runtime(row)
    else:
        source = None
        cfg = program(row)
        owner = Owner('s04-memory',1,shape,[],[],program=cfg)
        receive = Receiver('s04-memory',1,cfg,shape)
    marks = {0,50}
    if ref.course=='curve':
        marks.update([20000,30000,43600])
    elif ref.course=='cross':
        marks.add(34500)
    elif row['clause']=='Q22.22':
        marks.update([25100,30000,46000])
    elif 'rear_gap_m' in p:
        marks.update([650,700,750,2800])
    elif 'oncoming_mps' in p:
        marks.add(12000)
    elif 'at_m' in p:
        marks.update([40000,43000])
    elif row['clause'] in ('Q22.12','Q22.14'):
        marks.update([22000,37000,42000])
    samples = []
    trigger = None
    ms = 0
    while ms<=max(marks):
        where = ref.pose(ms,source)
        if source:
            packet = source.step(ms,where)
        else:
            packet = owner.step(ms,where,[],[],publish=lambda raw: None,channels={'perception':node.sensor.apply})
            receive.accept(ms,packet,[],[],where)
        proof = packet.get('s04',{})
        if proof.get('trigger_ms')==ms:
            trigger = ms
            ref.merge_ms = ms
            marks.update([ms,ms+50])
        if ms in (proof.get('stopped_ms'),proof.get('resume_ms'),proof.get('finished_ms')):
            marks.add(ms)
        for action in packet.get('results',[]):
            if action['command']['op']=='perception':
                require(not mirror.apply(ms,action['event'],action['command']),'内存核对漏检失败')
                marks.update(range(ms,ms+551,50))
        if ms in marks:
            samples.append(emit(node,mirror,ms,where,packet['entities']))
        ms += 50
    require(all(v['prediction']==101*len(v['ids']) for v in samples),'S04 预测泄漏或点数变化')
    if 'drop_s' in p:
        drop = [v for v in samples if v['missed']]
        require(len(drop)==10 and all(len(v['truth'])==1 and not(v['ids'] or v['cloud'] or v['occupied'])
                                      for v in drop) and any(v['ms']==drop[-1]['ms']+50 and v['ids']
                                      for v in samples),'漏检十帧、真值保留或恢复不符')
    if 'rear_gap_m' in p:
        key = samples[0]['truth'][1]
        require(key not in samples[0]['ids'] and any(key in v['ids'] for v in samples),'后车可见时间异常')
    return dict(first=s04.definition(row)['first'],cid=digest(row),trigger_ms=trigger,frames=samples)


def mask_comparison(row):
    """前车矩形仅作遮挡检查载体，未提供叉车外廓或类别。"""
    a = s04.roads.axis(row)
    car = frozen_car()
    x,y = a.xy(a.crossing-8.-car['envelope_m']['front'],0.)
    location = SimpleNamespace(x=x,y=y,yaw=a.heading,speed=0.)
    screen, = Runtime(row).step(0,location)['entities']
    masked = runtime(car['envelope_m']),Sensor(observation())
    clear = runtime(car['envelope_m']),Sensor(observation())
    reveal = None
    for ms in range(0,2050,50):
        x,y = a.xy(a.crossing,4.5-ms*.001)
        rect = dict(screen,id=screen['id']+1,x=x,y=y,yaw=a.heading/2,speed=1.,source_ms=ms)
        seen = emit(*clear,ms,location,[rect])
        covered = emit(*masked,ms,location,[rect,dict(screen,source_ms=ms)])
        require(seen['ids']==[rect['id']] and screen['id'] in covered['ids'],'遮挡对照或遮挡车不可见')
        if rect['id'] in covered['ids']:
            reveal = ms
            break
        require(covered['ids']==[screen['id']] and not covered['missed'],'遮挡与主动漏检混淆')
    require(reveal and reveal<=2000,'遮挡车没有延迟目标可见时刻')
    return dict(first_visible_ms=reveal,unmasked_ms=0,carrier='T100 外廓仅供遮挡对照，未代替叉车')


def pilot_examples():
    """三个历史试跑只验证通道解析。条件不同，始终与 Q28-R1 分开。"""
    from formal_gate import PILOT,DOCS,REVIEWS
    from history import read_run
    root = Path(__file__).resolve().parents[3]
    directory = root/PILOT/'runs'
    docs = root/DOCS
    reviews = {p.stem:json.loads(p.read_bytes()) for p in (docs/'pilot/reviews').glob('*.json')}
    require(digest(reviews)==REVIEWS,'历史试跑复核版本不符')
    original = json.loads((docs/'formal/follow-trace-pilot.json').read_bytes())
    results = []
    for record in original['records']:
        token = record['token']
        review = reviews[token]
        require(record['slot']==review['slot'] and review['audit']=='verified' and
                not any((directory/token/('history.db'+s)).exists() for s in ('-wal','-journal')),
                '历史试跑未关闭或来源不明')
        run = read_run(directory,token)
        m = run.manifest
        require(m['mode']=='pilot' and run.status=='complete' and run.locked and m['recording']=='locked'
                and m['pilot']==review['config'] and m['binding']['observation']==observation()
                and digest_file(run.path/'manifest.json')==record['manifest'],'历史场景或感知配置变化')
        stamps = sorted({0,record['marks']['dispatch'],record['marks'].get('started',45000),record['window_ms']})
        frames = []
        for t in stamps:
            item = run.at(t,observed=True)
            require(item['sample_ms']==t and item['status']=='ok' and not item['gaps'],'试跑缺帧或缺通道')
            f = item['frame']
            pose = SimpleNamespace(**{k:f[k] for k in ('x','y','yaw')})
            sample,log = Sensor(observation()).step(t,pose,f['objects'])
            obs = f['observation']
            require(f['sdk_ms']==t and digest(log)==digest({k:obs[k] for k in log}),'试跑原始捕获不符')
            publications(obs,sample)
            frames.append(dict(ms=t,ids=log['capture']['ids'],cdr_sha256=digest(obs['cdr_zlib'])))
        results.append(dict(token=token,slot=record['slot'],original_cid=record['cid'],frames=frames))
    require([r['slot'] for r in results]==[10,11,12],'历史试跑范围')
    return results


def check(*,pilot=False):
    rows = s04.selected()
    reports = [inspect(row) for n,row in rows.items() if not s04.blockers(row) or n in (2551,2590,2677,2725)]
    data = dict(version='Q28-R1',plan=PLAN,formal_executed=0,
                scope='仅在内存中核对实际 S 发布函数及 ROS 消息，历史试跑仅用于验证解码。',
                samples=sum(len(r['frames']) for r in reports),records=reports,mask=mask_comparison(rows[3040]))
    if pilot:
        data['historical_pilot'] = pilot_examples()
    return data


if __name__=='__main__':
    parser = argparse.ArgumentParser(description='S04 消息往返，不初始化 ROS 节点')
    parser.add_argument('--pilot',action='store_true',help='额外只读核对三份已关闭的历史试跑')
    args = parser.parse_args()
    print(json.dumps(check(pilot=args.pilot),ensure_ascii=False,allow_nan=False,indent=2))
