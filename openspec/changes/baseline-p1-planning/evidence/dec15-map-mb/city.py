"""在完整城区路网上验证 GP 接受双零车道及 MB 的实际桥接结果。"""
import json
import hashlib
from pathlib import Path
import bridge as b
import probe as p


def city():
    maps = p.root / 'S/runs/tad-sim/maps'
    path = maps / '17d24f42d0d9a5a0340c1f0a849ed744aa5bf9a1d79d1c3450763a01e38948b7/effective.json'
    raw = path.read_bytes()
    features = json.loads(raw)['features']
    lines = [f for f in features if f['geometry']['type']=='LineString']
    road = next(f for f in lines if f['properties']['id']=='-1/6038/-1:0')
    first, last = road['geometry']['coordinates']
    p.record('city', sha256=hashlib.sha256(raw).hexdigest(), edges=len(lines),
             double_zero=sum(f['properties']['leftlanenum']==f['properties']['rightlanenum']==0
                             for f in lines), edge=road['properties']['id'], start=first, goal=last,
             lane_width=road['properties']['lanewidth'])
    b.start(raw.decode(),city=True)
    p.set_tf(*first)
    p.request('route',start=p.pose(*first),goal=p.pose(*last))
    b.mission(*last)
    b.cycle('first',wait=15)
    curve = b.inbox[b.inputs][b.cursor-1].curve
    assert curve.points and set(curve.llanenum)==set(curve.rlanenum)=={0}
    p.record('attributes', count=len(curve.points), lanes=[sorted(set(curve.llanenum)),
        sorted(set(curve.rlanenum))], width=sorted(set(curve.lanewidth)))
    b.cycle('continuation')
    b.end('finish', True)


if __name__ == '__main__':
    try:
        city()
    finally:
        p.finish()
    (Path(__file__).parent/'city.json').write_text(json.dumps(p.rows,ensure_ascii=False,indent=2)+'\n')
