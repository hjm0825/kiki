"""核对已关闭试跑中S03–S09 逐点数组、两条地图消息及 LD 帧内字段。"""
from collections import Counter
import json
import math

from formal import PLAN, digest, require
from formal_gate import PILOT, DOCS, REVIEWS, RETESTS, _stamp
from history import read_run
from probes.isolated import ROOT
from release_store import digest_file


def curve_points(curve,roads=("pilot_straight",),width=6):
    limit = curve.limit
    require(limit.name in roads and (curve.id==limit.name or (not curve.id and limit.name=="pilot_traffic")) and
            (limit.lanewidth,limit.left_lanenum,limit.right_lanenum,limit.obstype,
             limit.maxspeed,limit.direct)==(width,0,0,0,1.5,3),'试跑路线汇总')
    n = len(curve.points)
    require(n>1 and all(len(values)==n and set(values)=={expected} for values,expected in
            [(curve.lanewidth,width),(curve.llanenum,0),(curve.rlanenum,0)]),'逐点路宽或车道数')
    require(all(math.isfinite(p.x) and math.isfinite(p.y) and (curve.id!='pilot_straight' or
                (150<=p.x<=250 and math.isclose(p.y,370.,rel_tol=0,abs_tol=1e-8)))
                for p in curve.points),'路段几何或非有限数')
    return n


def reason(msg,kind):
    if kind=='width':
        valid,error = msg.road_width_valid,msg.failure_reason
    else:
        valid,error = msg.map_element_valid,msg.map_element_failure_reason
    return '有效' if valid else '无效 · '+(error or '未给出原因')


def measure(run,review):
    from first_wire import GP,LP,WIDTH,RULE,LD,limit
    from pilot_readback import decode
    topics = {GP:'sta_nav_msgs/msg/RoutePath', LP:'ld_decider_msgs/msg/PlanningInput',
              WIDTH:'ld_local_decision_output_msgs/msg/RoadWidthContextMsg',
              RULE:'ld_local_decision_output_msgs/msg/MapElementContextMsg',
              LD:'ld_local_decision_output_msgs/msg/LocalDecisionFrameMsg'}
    roads = review['config']['roads']
    width = review['road'][0]['width']
    require([e['id'] for e in review['road']]==roads and width in (3.,6.) and
            all((e['width'],e['roadwidth'],e['left'],e['right'])==(width,width,0,0)
                for e in review['road']), '原始路段与车道数')
    counts,points,states,examples = Counter(),Counter(),Counter(),{}
    limits,identities,global_limits = Counter(),Counter(),Counter()
    # 业务地图接入后，S 直接订阅路径。其他场景通过录制监视器留存。
    elements = run.manifest['snapshot'].get('business',{}).get('elements',{})
    projected = any(v.get('enabled',True) and (v['kind']=='traffic' or k in {'q24_dock','q25_area','q27_gps'})
                    for k,v in elements.items())
    sources = {k:'S.rx' if k==LD or (k==GP and projected) else 'S.monitor' for k in topics}
    for i,f in enumerate(run.frames({'wire:'+key for key in topics})):
        ms = f['sim_ms']
        require(ms==50*i,'试跑时钟不连续')
        for topic,kind in topics.items():
            for rec in f.get('wire',{}).get(topic,[]):
                require(rec['type']==kind and rec['source']==sources[topic]
                        and 0<=rec['observed_sdk_ms']<=ms,'消息来源、类型或时间')
                msg = decode(rec)
                counts[topic] += 1
                if topic==LP:
                    limits[limit(msg.nav_limit)] += 1
                if topic in (GP,LP):
                    curves = msg.curves if topic==GP else ([msg.curve] if msg.has_curve else [])
                    for curve in curves:
                        points[topic] += curve_points(curve,roads,width)
                        identities[topic,curve.id,curve.limit.name,len(curve.points)] += 1
                        if topic==GP:
                            global_limits[limit(curve.limit)] += 1
                    status = f'逐点宽{width:g}米且左右计数均为0' if curves else '本消息未携带曲线'
                elif topic==LD:
                    status = reason(msg.road_width_context,'width')+' / '+reason(msg.map_element_context,'map')
                else:
                    status = reason(msg,'width' if topic==WIDTH else 'map')
                key = (topic,status)
                states[key] += 1
                if key not in examples:
                    examples[key] = dict(ms=ms,observed=rec['observed_sdk_ms'],sequence=rec['sequence'],
                                         payload=digest(rec['cdr_zlib']))
    require(i+1==review['count']==run.manifest['frame_count'] and ms==run.manifest['last_ms']
            and set(counts)==set(topics) and set(points)=={GP,LP},'试跑末帧或消息缺失')
    require(global_limits=={tuple(r["value"]):r["count"] for r in review["statistics"]["gp"]},"全局规划汇总")
    require(limits=={tuple(r["value"]):r["count"] for r in review["statistics"]["lp"]},"局部规划汇总")
    return dict(roads=roads,sources=sources,width_m=width,frames=i+1,messages=counts,points=points,
                curves=[dict(topic=t,id=k,limit=l,points=size,count=n) for (t,k,l,size),n in sorted(identities.items())],states=[
        dict(topic=t,status=s,count=n,first=examples[t,s]) for (t,s),n in sorted(states.items())])


def check():
    repo = ROOT.parent
    folder = repo/DOCS
    source = json.loads((folder/'formal/passage-check-21.json').read_bytes())
    require(source['plan']==PLAN and _stamp(repo)==source['monitor'],'原件或试跑监视值')
    reports = {p.stem:json.loads(p.read_bytes()) for p in (folder/'pilot/reviews').glob('*.json')}
    require(digest(reports)==REVIEWS,'已批准试跑报告摘要')
    results = []
    for token,review in reports.items():
        slot = review['slot']
        if slot<7:
            continue
        root = repo/PILOT/'runs'
        require(not any((root/token/key).exists() for key in ('history.db-wal','history.db-journal')),
                '未关闭试跑')
        run = read_run(root,token)
        m = run.manifest
        require(run.locked and run.status=='complete' and m['mode']=='pilot' and m['recording']=='locked'
                and m['campaign']['slot']==slot and review['run_id']==token and
                review['audit']==('missing' if slot in RETESTS.values() else 'verified')
                and m['pilot']==review['config'] and m['pilot']['source']==PLAN,'试跑身份')
        results.append(dict(token=token,slot=slot,kind=review['kind'],audit=review['audit'],
                            original=RETESTS.get(slot),condition=m['pilot']['condition_id'],
                            manifest=digest_file(run.path/'manifest.json'),**measure(run,review)))
    results.sort(key=lambda r:r['slot'])
    require([r['slot'] for r in results]==list(range(7,30)) and _stamp(repo)==source['monitor'],'试跑范围或原件变化')
    return dict(plan=PLAN,monitor=source['monitor'],formal_executed=0,records=results)


if __name__=='__main__':
    print(json.dumps(check(),ensure_ascii=False,indent=2,allow_nan=False))
