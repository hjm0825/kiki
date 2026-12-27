"""Convex clipping in the rear-axle plane. No grid quantisation in the visibility test."""
import math

import numpy as np

from .adapter_core import GridSpec, map_to_base, oriented_box_corners, sample_polygon_perimeter

EPS = 1e-10


def line(p, q):
    """Positive on the left of p → q."""
    x, y = p
    a, b = y-q[1], q[0]-x
    return a, b, -a*x-b*y


def value(h, p):
    return h[0]*p[0] + h[1]*p[1] + h[2]


def opposite(h):
    return tuple(-v for v in h)


def cut(poly, h):
    if not poly:
        return []
    out = []
    prev = poly[-1]
    a = value(h, prev)
    for pt in poly:
        b = value(h, pt)
        if (a < 0) != (b < 0):
            r = a/(a-b)
            out.append((prev[0]+r*(pt[0]-prev[0]), prev[1]+r*(pt[1]-prev[1])))
        if b >= 0:
            out.append(pt)
        prev, a = pt, b
    return out


def area(poly):
    return abs(sum(poly[i-1][0]*y-poly[i-1][1]*x for i, (x, y) in enumerate(poly)))*.5


def clip(poly, planes):
    for h in planes:
        poly = cut(poly, h)
        if len(poly) < 3:
            return []
    return poly if area(poly) > EPS else []


def subtract(parts, planes):
    """Partition the complement of a convex mask into disjoint convex pieces."""
    result = []
    for part in parts:
        if not clip(part, planes):
            result.append(part)
            continue
        for h in planes:
            outside = cut(part, opposite(h))
            if area(outside) > EPS:
                result.append(outside)
            part = cut(part, h)
            if not part:
                break
    return result


def shadow(origin, box):
    # The cone between the two tangents, behind every sensor-facing edge.
    planes = []
    for i, pt in enumerate(box):
        edge = line(box[i-1], pt)
        if value(edge, origin) < -EPS:
            planes.append(edge)
        ray = line(origin, pt)
        sides = [value(ray, vertex) for vertex in box]
        if min(sides) >= -EPS and max(sides) > EPS:
            planes.append(ray)
        elif max(sides) <= EPS and min(sides) < -EPS:
            planes.append(opposite(ray))
    return planes


def unblocked(parts, key, masks):
    for other, mask in masks.items():
        if not parts:
            break
        if other != key:
            parts = subtract(parts, mask)
    return parts


def paint(data, spec, poly, color):
    """Unknown at cell centres. Occupied for positive-area intersections, even thin edges."""
    if not poly:
        return
    # WGS84 round trips can displace a grid-aligned edge by a few nm.
    def unit(m):
        k = m/spec.resolution
        return round(k) if abs(k-round(k))*spec.resolution < 1e-8 else k
    pts = [(unit(x-spec.origin_x), unit(y-spec.origin_y)) for x, y in poly]
    first = max(0, math.floor(min(y for x, y in pts)+EPS))
    end = min(spec.height, math.ceil(max(y for x, y in pts)-EPS))
    if first >= end:
        return
    rows = np.arange(first, end, dtype=float)
    low, high = (rows, rows+1) if color == 100 else (rows+.5, rows+.5)
    left, right = np.full_like(rows, np.inf), np.full_like(rows, -np.inf)
    for i, p in enumerate(pts):
        (x, y), (u, v) = sorted((pts[i-1], p), key=lambda t: t[1])
        if v == y:
            continue
        keep = (high >= y) & (low <= v)
        slope = (u-x)/(v-y)
        a = x+(np.maximum(y, low)-y)*slope
        b = x+(np.minimum(v, high)-y)*slope
        np.minimum(left, np.minimum(a, b), out=left, where=keep)
        np.maximum(right, np.maximum(a, b), out=right, where=keep)
    if color == 100:
        left, right = np.floor(left+EPS), np.ceil(right-EPS)
    else:
        left, right = np.ceil(left-.5-EPS), np.floor(right-.5+EPS)+1
    for row, (start, stop) in enumerate(zip(left, right), first):
        if start < stop and stop > 0 and start < spec.width:
            data[row, max(0, int(start)):int(stop)] = color


def world_point(p, pose):
    c, s = math.cos(pose.yaw), math.sin(pose.yaw)
    return pose.x+c*p[0]-s*p[1], pose.y+s*p[0]+c*p[1]


def track_rect(parts, yaw):
    """One track per ID. Fit inside the largest visible convex fragment."""
    part = max(parts, key=area)
    c, s = math.cos(yaw), math.sin(yaw)
    uv = [(c*x+s*y, -s*x+c*y) for x, y in part]
    u, v = zip(*uv)
    a, b = sum(u)/len(u), sum(v)/len(v)
    length, width = max(u)-min(u), max(v)-min(v)
    scale = 1.
    for i, pt in enumerate(uv):
        h = line(uv[i-1], pt)
        radius = (abs(h[0])*length+abs(h[1])*width)/2
        if radius > EPS:
            scale = min(scale, value(h, (a,b))/radius)
    return (c*a-s*b, s*a+c*b), length*scale, width*scale


class View:
    def __init__(self, cfg):
        self.grid = grid = GridSpec(**cfg['grid'])
        self.debug = cfg['mode'] == 'truth'
        self.opaque = cfg['occlusion'] and not self.debug
        self.origin = x, y = cfg['x_m'], cfg['y_m']
        self.empty = np.zeros((grid.height, grid.width), dtype=np.int8)
        if self.debug:
            return
        angle = math.radians(cfg['yaw_deg'])
        c, s = math.cos(angle), math.sin(angle)
        dx, dy = -c*x-s*y, s*x-c*y

        def bounds(front, rear, left, right):
            return [(c, s, dx+rear), (-c, -s, front-dx),
                    (-s, c, dy+right), (s, -c, left-dy)]

        self.bounds = bounds(*(cfg[k+'_m'] for k in ('front','rear','left','right')))
        self.exclusions = []
        if cfg['blind_m']:
            self.exclusions.append(bounds(*([cfg['blind_m']]*4)))
        if cfg['fov_deg'] < 360:
            half = math.radians(cfg['fov_deg'])/2
            def ray(a):
                return line(self.origin, (x+math.cos(a), y+math.sin(a)))
            fov = [ray(angle-half), opposite(ray(angle+half))]
            if cfg['fov_deg'] <= 180:
                self.bounds.extend(fov)
            else:
                self.exclusions.append([opposite(h) for h in fov])
        self.extent = oriented_box_corners(grid.origin_x+grid.width*grid.resolution/2,
                                           grid.origin_y+grid.height*grid.resolution/2, 0,
                                           grid.width*grid.resolution/2, grid.height*grid.resolution/2)
        self.empty.fill(-1)
        for piece in self.inside(self.extent):
            paint(self.empty, grid, piece, 0)

    def inside(self, box):
        if self.debug:
            return [box]
        part = clip(box, self.bounds)
        parts = [part] if part else []
        for hole in self.exclusions:
            parts = subtract(parts, hole)
        return parts

    def observe(self, pose, traffic, perturb=None):
        """Only present kinematics and observed footprints may leave this boundary."""
        if any('analytic_wall' in obj for obj in traffic):
            from representative_wall_view import observe
            return observe(self,pose,traffic,perturb)
        data = self.empty.copy()
        boxes, masks = {}, {}
        for obj in sorted(traffic, key=lambda obj: obj['id']):
            key = obj['id']
            if key in boxes:
                raise ValueError('感知对象编号重复')
            pos = map_to_base((obj['x'], obj['y']), pose)
            box = oriented_box_corners(*pos, obj['yaw']-pose.yaw, obj['length']/2, obj['width']/2)
            boxes[key] = box
            if self.opaque:
                # Only the convex hull of the sensor and its range can obstruct
                # a ray. Blind objects still cast shadows.
                if clip(box, self.bounds[:4]):
                    masks[key] = shadow(self.origin, box)
        # A fully hidden mask could otherwise split another visible polygon
        # into artificial fragments and change the wire observation.
        masks = {k: mask for k, mask in masks.items() if unblocked([boxes[k]], k, masks)}
        for mask in masks.values():
            paint(data, self.grid, clip(self.extent, mask), -1)
        targets, polygons, cloud = [], [], []
        for obj in traffic:
            key = obj['id']
            box = boxes[key]
            parts = unblocked(self.inside(box), key, masks)
            if not parts:
                continue
            if perturb:
                delta = perturb(key)
                if delta is None:
                    for p in parts:
                        paint(data, self.grid, p, -1)
                    continue
                if delta != (0, 0):
                    parts = [piece for p in parts for piece in
                             self.inside([(x+delta[0], y+delta[1]) for x, y in p])]
                    if not parts:
                        continue
            yaw = obj['yaw']-pose.yaw
            centre, length, width = track_rect(parts, yaw)
            x, y = world_point(centre, pose)
            targets.append(dict(id=key, kind=obj.get('kind','vehicle'), x=x, y=y, yaw=obj['yaw'],
                                length=length, width=width, height=obj['height'],
                                speed=obj['speed']))
            for p in parts:
                paint(data, self.grid, p, 100)
                polygons.append(p)
                cloud.extend((a,b,min(1.,obj['height']/2)) for a,b in sample_polygon_perimeter(p, .1))
        return targets, polygons, cloud, data.tobytes()
