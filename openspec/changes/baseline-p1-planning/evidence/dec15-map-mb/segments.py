"""每次独立启动，避免 MB 首图影响下一业务区场景。"""
import json
import math
from pathlib import Path
import sys
import time
from geometry_msgs.msg import PointStamped
import bridge as b
import probe as p


def run(case):
    angle = {'join':.299, 'split':.301, 'back':math.pi-.28, 'short':.31}.get(case,0.)
    graph = json.loads(p.fixture(turn=angle, lanes=1, middle=case))
    a, middle, c, ab, bc = graph['features']
    bc['properties']['maxspeed'] = .75
    bc['properties']['lanewidth'] = 4.
    if case == 'back':
        bc['properties']['direct']=104
    if case == 'short':
        middle['geometry']['coordinates'] = [.15,0.]
        c['geometry']['coordinates'] = [.15+10*math.cos(angle),10*math.sin(angle)]
        ab['geometry']['coordinates']=[a['geometry']['coordinates'],middle['geometry']['coordinates']]
        bc['geometry']['coordinates']=[middle['geometry']['coordinates'],c['geometry']['coordinates']]
    if case in ('stop','locate','cross'):
        name,kind={'stop':('traffic',1),'locate':('gps',11),'cross':('check',1)}[case]
        zone = [[8.,-1.],[12.,-1.],[12.,1.],[8.,1.],[8.,-1.]]
        graph['features'].append(dict(geometry=dict(type='Polygon',coordinates=[zone]),
                                      properties=dict(name=name,id='zone1',type=kind)))
    b.start(json.dumps(graph), need_locate_stop='true' if case=='locate' else 'false')
    control={'stop':'up_control','locate':'locate_control','cross':'crosscheck_control'}
    if case in control:
        gate=p.n.create_publisher(PointStamped,'/'+control[case],10)
        assert p.spin(2,lambda:gate.get_subscription_count())
    b.mission(*c['geometry']['coordinates'])
    sections = []
    for _ in range(5):
        frame = b.next_input(wait=5)
        assert frame.has_curve
        curve=frame.curve
        sections.append(dict(points=len(curve.points),first_x=round(curve.points[0].x,3),
                             last_x=round(curve.points[-1].x,3),
                             speed=frame.nav_limit.maxspeed,direct=frame.nav_limit.direct))
        short = len(curve.points)<5
        b.send(frame)
        if not short:
            next_frame = b.next_input()
            assert not next_frame.has_curve
            p.set_tf(curve.points[-1].x,curve.points[-1].y,.12)
            b.send(next_frame,reach=True)
        now=time.monotonic()
        p.spin(.35,lambda:b.done.done() or len(b.inbox[b.inputs])>b.cursor)
        if b.done.done():
            break
        if b.cursor == len(b.inbox[b.inputs]):
            if case in control:
                message=PointStamped()
                message.point.x=1.
                gate.publish(message)
                sections[-1]['released_by']=control[case]
            elif case=='wait':
                sections[-1]['released_by']='timer'
            else:
                raise RuntimeError(case)
        assert p.spin(4,lambda:len(b.inbox[b.inputs])>b.cursor)
        sections[-1]['to_next_ms']=round(1000*(time.monotonic()-now),1)
    b.end(case)
    p.record('sections', data=sections)


if __name__=='__main__':
    case=sys.argv[1]
    try:
        run(case)
    finally:
        p.finish()
    trace=(p.log/'trace').read_text().splitlines()
    p.record('trace', lines=trace)
    (Path(__file__).parent/('segments-'+case+'.json')).write_text(json.dumps(p.rows,ensure_ascii=False,indent=2)+'\n')
