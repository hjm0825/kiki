"""Product-only Q21.6/Q21.7 maps. Physical walls never widen a lane or grant passage."""
from functools import partial
from math import cos, dist, hypot, pi, sin
from xml.etree import ElementTree as ET

from adapter.adapter_core import _point_segment_distance
from adapter.visibility import cut
from business_map import BusinessMap, canonical
from city_map import NORMAL_EDGE
from formal import digest, require
from formal_bend import arcs
from formal_bend_export import controls, segment
from formal_narrow import ORIGIN
from representative_s03_geometry import ENTRY

SOURCE = "P2-Q21-bend-v1"


def _plan(row):
    # arcs authenticates the whole signed Q28-R1 condition, not an arbitrary radius.
    turns = arcs(row, ENTRY)
    require(row["category"] == "S03" and len(turns) in (1, 2)
            and all(a.radius > 3. and 0. < a.width < 6. for a in turns),
            "未核实弯道的场地、半径或宽度")
    return turns


def program(row):
    walls = []
    for i, arc in enumerate(_plan(row)):
        r, half = arc.radius, arc.width / 2
        for j, (side, sign) in enumerate((("left", 1), ("right", -1)), 1):
            span = [r-3., r-half] if sign == arc.sign else [r+half, r+3.]
            walls.append(dict(kind="sector", id=2*i+j, side=side,
                start=[arc.start.x, arc.start.y, arc.start.yaw], sign=arc.sign,
                radius_m=r, width_m=arc.width, height_m=1., radii_m=span))
    return dict(events={}, elements={}, formal_walls=dict(source=SOURCE, cid=digest(row), walls=walls))


def _end(pose, distance):
    return [pose.x + distance*cos(pose.yaw), pose.y + distance*sin(pose.yaw)]


def _site(parts):
    # Product-only finite directed road, without a synthetic return loop.
    features, refs = [], {}
    previous = None
    for i, (key, points) in enumerate(parts):
        for index, xy in ((i, points[0]), (i+1, points[-1])):
            if index == i and i:
                require(dist(xy, previous) < 1.e-9, "弯道接点断开")
                continue
            label = f"bend_p{index}"
            features.append(dict(type="Feature", properties=dict(id=label, name=label, yaw=0.),
                                 geometry=dict(type="Point", coordinates=xy)))
        previous = points[-1]
        props = dict(NORMAL_EDGE, id=key, name=key, startid=f"bend_p{i}", endid=f"bend_p{i+1}",
                     lanewidth=6., roadwidth=6.)
        features.append(dict(type="Feature", properties=props,
                             geometry=dict(type="MultiPoint" if len(points) == 4 else "LineString",
                                           coordinates=points)))
        refs[key] = dict(material="asphalt", surface=key, level=0)
    model = BusinessMap(canonical(dict(type="FeatureCollection", features=features)), dict(references=refs))
    require(not model.issues, "弯道参考线未通过业务地图核查")
    return model


def scenario(row):
    turns = _plan(row)
    end = turns[-1].pose(pi/2)
    parts = [("s03_in", [ORIGIN, (ENTRY.x, ENTRY.y)])]
    for n, arc in enumerate(turns):
        for i in (0, 1):
            parts.append((f"s03_arc_{2*n+i}", controls(arc, i, 2)))
    parts.append(("s03_out", [(end.x, end.y), _end(end, 15.)]))
    roads = [name for name, _ in parts]
    goal = [*_end(end, 10.), end.yaw]
    positions = dict(start=dict(kind="start", road=roads[0], pose=[ORIGIN[0]+10., ORIGIN[1], 0.]),
                     goal=dict(kind="goal", road=roads[-1], pose=goal))
    station = 50. + sum(a.radius * pi / 2 for a in turns)
    layout = (ORIGIN, roads, (10., station), (-3., 3.))
    spec = program(row)
    return (_site(parts), positions, layout,
            dict(draft={}, barriers=[], s03_walls=spec["formal_walls"]["walls"]), spec, [])


def inspect(site, case):
    """Recheck the loaded XODR including all joins, lengths, permissions and sampled chords."""
    turns = _plan(case["condition"])
    roads = case["layout"]["roads"]
    doc = ET.parse(site.bundle.xodr_path)
    require(len(doc.findall("road")) == len(roads) == len(turns)*2+2, "弯道数量不符")
    records = []
    for key in roads:
        road, = doc.findall(f"road[@name='{key}']")
        records.append(road)
    for i, (key, road) in enumerate(zip(roads, records)):
        ref = site.source.references[key]
        require(key in site.audit["mapping"] and key not in site.audit["issues"]
                and not ref["curbs"] and not ref["markings"]
                and (ref["direction"], ref["maxspeed"], ref["obstype"]) == (108, 1.5, 0)
                and ref["width"]["stations"] == [[0., 3., 3.], [1., 3., 3.]]
                and ref["permissions"] == {direction: dict(code=code, borrow_left=False,
                    borrow_right=False, cross_left=False, cross_right=False)
                    for direction, code in (("forward", 3), ("reverse", 0))}, "路权、宽度或速度不符")
        lane, = road.findall(".//lane[@type='driving']")
        width, = lane.findall("width")
        require(lane.get("id") == "-1" and [float(width.get(k)) for k in "abcd"] == [6., 0., 0., 0.],
                "原生弯道车道宽度不符")
        for j, tag, contact in ((i-1, "predecessor", "end"), (i+1, "successor", "start")):
            link = road.find("link/" + tag)
            ll = lane.find("link/" + tag)
            if 0 <= j < len(roads):
                require(link is not None and ll is not None and link.get("elementType") == "road"
                        and link.get("elementId") == records[j].get("id")
                        and link.get("contactPoint") == contact and ll.get("id") == "-1", "连接不符")
            else:
                require(link is None and ll is None, "试验道路端点出现额外链接")
        if key.startswith("s03_arc_"):
            info = segment(turns[(i-1)//2], ref, road, (i-1) % 2, 2)
            require(max(info[k] for k in ("curve_m", "chord_in_m", "chord_out_m")) < .0001,
                    "原生弧段或采样弦径向误差达到 0.1 mm")
        else:
            length = {"s03_in": 40., "s03_out": 15.}[key]
            require(abs(float(road.get("length"))-length) < 1.e-8, "弯道出入口长度不符")


def _margin(radius, sign, double, poly):
    # Reflect left and right into a common frame. Clip on internal joins but never
    # score the joins as edges. Use the nearest point on every clipped body side.
    points = [(x-ENTRY.x, sign*(y-ENTRY.y)) for x, y in poly]
    distances = []

    def bend(piece, cx):
        if piece:
            local = [(x-cx, y-radius) for x, y in piece]
            near = min(_point_segment_distance((0., 0.), local[i-1], p) for i, p in enumerate(local))
            far = max(hypot(*p) for p in local)
            distances.append(min(near-radius+3., radius+3.-far))

    approach = cut(points, (0., -1., radius))
    departure = cut(points, (0., 1., -radius))
    for x, y in cut(approach, (-1., 0., 0.)):
        distances.append(min(x+40., 3.-abs(y)))
    bend(cut(approach, (1., 0., 0.)), 0.)
    if double:
        bend(cut(departure, (-1., 0., 2.*radius)), 2.*radius)
        for x, y in cut(departure, (1., 0., -2.*radius)):
            distances.append(min(2.*radius+15.-x, 3.-abs(y-2.*radius)))
    else:
        for x, y in departure:
            distances.append(min(radius+15.-y, 3.-abs(x-radius)))
    require(distances, "投影未取得整车边界")
    return min(distances)


def margin(row):
    turns = _plan(row)
    return partial(_margin, turns[0].radius, turns[0].sign, len(turns) == 2)
