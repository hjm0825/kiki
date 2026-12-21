"""Read the frozen S/P1 CDR1 display fields without loading ROS into the desktop API."""
import base64
import math
import re
import struct
import zlib

GP = '/move_base/GlobalPlanner/plan'
SPARSE = '/perception/obstacle_map'
PATHS = dict(gp=GP, reference='/local_planner/narrow_route_plan',
             fused='/local_planner/narrow_fused_static_plan')
TOPICS = (*PATHS.values(), SPARSE)


class CDR:
    """Little-endian ROS Humble layout. Reject unfamiliar shapes, even on empty arrays."""

    def __init__(self, payload):
        stream = zlib.decompressobj()
        raw = stream.decompress(base64.b64decode(payload, validate=True), 64 << 20)
        if not stream.eof or stream.unused_data or raw[:2] != b'\x00\x01':
            raise ValueError('CDR 格式不支持或数据截断')
        self.data = memoryview(raw)[4:]
        self.i = 0

    def take(self, n, align=1):
        i = (self.i + align - 1) & -align
        self.i = i+n
        if self.i > len(self.data):
            raise ValueError('CDR 长度不符')
        return self.data[i:self.i]

    def num(self, code='I'):
        size = struct.calcsize('<'+code)
        x, = struct.unpack('<'+code, self.take(size, size))
        if not math.isfinite(x):
            raise ValueError('无效坐标')
        return x

    def text(self):
        raw = self.take(self.num())
        if not raw or raw[-1]:
            raise ValueError('字符串长度错误')
        return bytes(raw[:-1]).decode()

    def header(self):
        return self.num('i')*1000+self.num()/1e6, self.text()

    def check(self, ok):
        if not ok:
            raise ValueError('消息格式、时刻或坐标系不符')

    def pose(self):
        x,y,z,qx,qy,qz,qw = [self.num('d') for _ in range(7)]
        return x,y,math.atan2(2*(qw*qz+qx*qy),1-2*(qy*qy+qz*qz))

    def finish(self):
        self.check(len(self.data)-self.i <= 3)


def route(c):
    stamp, frame = c.header()
    c.check(frame == 'map')
    points = []
    for _ in range(c.num()):
        c.check(c.header()[1]=='map')
        points.append(c.pose()[:2])
    return stamp, dict(points=points)


def sparse(c):
    c.num('Q')
    stamp = round(c.num('d')*1000)
    c.check((c.text(),c.text(),c.text()) == ('map','occupancy_grid','map'))
    origin = [c.num('d') for _ in range(3)]
    res,w,h = c.num('d'),c.num('i'),c.num('i')
    c.check(c.num()==0)
    cells = []
    for _ in range(c.num()):
        row,col = c.num('i'),c.num('i')
        x,y = c.num('d'),c.num('d')
        c.check(0<=col<w and 0<=row<h and c.num('B')==1)
        c.num('d')
        c.check(c.take(3)==b'\1\0\0')
        cells.append((x,y))
    c.check(c.num()==0)
    c.take(16,8)
    valid, reason = c.num('B'), c.text()
    if not valid:
        return stamp, dict(error=reason or '地图无效')
    c.check(w>0 and h>0 and res>0)
    return stamp, dict(cells=cells, origin=origin, resolution=res, width=w, height=h)


def grid(c):
    c.take(8,4)
    res,w,h = c.num('f'),c.num(),c.num()
    origin = c.pose()
    c.check(res>0 and 0<w<=4096 and 0<h<=4096 and c.num()==w*h)
    raw = bytes(c.take(w*h))
    c.check(raw.count(0)+raw.count(100)+raw.count(255)==len(raw))
    # Encode ranges of identical signed bytes; the browser never has to inflate CDR.
    spans = [[m.start(), m.end(), -1 if raw[m.start()]==255 else 100]
             for m in re.finditer(b'\xff+|\x64+',raw)]
    return dict(origin=origin, width=w, height=h, resolution=res, spans=spans)


def cloud(c):
    h,w = c.num(),c.num()
    fields = [(c.text(),c.num(),c.num('B'),c.num()) for _ in range(c.num())]
    endian,step,row = c.num('B'),c.num(),c.num()
    raw = c.take(c.num())
    c.num('B')
    if not fields:  # Empty nested PointCloud2 in S DetectedObject.
        c.check(not h and not w and not raw)
        return None
    c.check(h==1 and not endian and step==12 and row==w*step==len(raw)
            and fields==[(k,i*4,7,1) for i,k in enumerate('xyz')])
    points = [(x,y) for x,y,z in struct.iter_unpack('<fff',raw)]
    c.check(all(math.isfinite(v) for p in points for v in p))
    return points


def detections(c, stamp):
    items = []
    for _ in range(c.num()):
        c.check(c.header()==(stamp,'map'))
        ident,label = c.num(),c.text()
        c.take(20,4)  # score and color
        c.check(c.num('B')==1)
        yaw = c.num('f')
        c.check(c.text()=='map')
        x,y,_ = c.pose()
        length,width = c.num('d'),c.num('d')
        c.take(16*8,8)  # height, variance, velocity, acceleration
        c.header()
        c.check(cloud(c) is None)
        c.header()
        c.check(c.num()==0)  # convex hull
        c.num()
        c.check(c.num()==0)  # candidate lanes
        c.take(3)
        c.text()
        c.take(20,4)
        c.header()
        c.num()
        c.num()
        c.text()
        c.num('B')
        c.num()
        c.check(c.num()==0)  # ROI image
        c.take(2)
        c.check(c.num()==0)  # user-defined fields
        prediction = []
        for _ in range(c.num()):
            when,frame = c.header()
            c.check(frame=='map' and when>=stamp)
            prediction.append([c.num('d'),c.num('d')])
            c.num('d')
        items.append(dict(id=ident, kind=label, x=x,y=y,yaw=yaw,length=length,width=width,
                          prediction=prediction))
    return items


def decode(obs, rows, now):
    """All returned timestamps are SDK ms. No inference from world objects or future rows."""
    result = {}
    errors = (ValueError, KeyError, TypeError, IndexError, zlib.error, OverflowError)
    if obs:
        result['state'] = obs.get('state')
        sample = obs.get('sample_ms')
        if sample is not None and 0 <= sample <= obs.get('delivered_ms',-1) <= now:
            result.update(sample=sample, delivered=obs['delivered_ms'], pose=obs.get('pose'),
                          expired=now>obs['expires_ms'])
            for key,topic,frame in [('grid','/occupancy_grid','base_link'),
                                    ('cloud','/segmented_cloud_pure','base_link'),
                                    ('objects','/perception/prediction/objects','map')]:
                try:
                    c = CDR(obs['cdr_zlib'][topic])
                    stamp,axis = c.header()
                    c.check(stamp==sample+1000 and axis==frame)
                    value = detections(c,stamp) if key=='objects' else grid(c) if key=='grid' else cloud(c)
                    c.finish()
                    if key=='objects' or result['pose']:
                        result[key] = value
                except errors:
                    continue
    for name,topic in {**PATHS,'sparse':SPARSE}.items():
        try:
            row = rows[topic]
            read,kind = (sparse,'ld_local_decision_output_msgs/msg/ObstacleMapContextMsg') if topic==SPARSE else (
                route,'nav_msgs/msg/Path')
            c = CDR(row['cdr_zlib'])
            c.check(row['type']==kind and row['source'] in ('S.monitor','S.rx'))
            stamp, data = read(c)
            c.finish()
            ms = stamp-row['clock_origin_ms']
            c.check(0<=ms<=now)
            observed = row.get('observed_sdk_ms')
            c.check(observed is None or observed<=now)
            result[name] = dict(data, sample=ms, observed=observed, sequence=row.get('sequence'))
        except errors:
            continue
    return result


def latest(previous, frame):
    """Bound the live display to one delivery per source, including recording=off."""
    obs = frame.get('observation', {})
    task = frame.get('navigation', {}).get('task')
    result = dict(task=task)
    if obs.get('state') in ('between_samples','pending','expired'):
        result['previous'] = previous.get('previous')
    elif obs.get('delivered_ms') is not None:
        result['previous'] = obs
    for topic in TOPICS:
        rows = frame.get('wire', {}).get(topic)
        if rows:
            result[topic] = rows[-1]
        elif topic in previous and (topic==SPARSE or previous['task']==task):
            result[topic] = previous[topic]
    return result


def archived(run, packet):
    """Select by committed delivery time. Missing channels and interruptions break continuity."""
    import evidence_blocks as blocks
    f = packet['frame']
    result = latest({},f)
    if run.schema!=2:
        return result
    with run.connect() as db:
        db.execute('BEGIN')
        t = f['sim_ms']
        for topic in TOPICS:
            name = 'wire:'+topic
            if topic in result or name in packet['gaps']:
                continue
            row = db.execute('SELECT t, block FROM channels WHERE name=? AND t<=? ORDER BY t DESC LIMIT 1',
                             (name,t)).fetchone()
            if row:
                parts, gaps = blocks.read(run.path,db,row[1],row[0],{name,'navigation'})
                if parts.get(name) and (topic==SPARSE or 'navigation' not in gaps and
                        parts.get('navigation',{}).get('navigation',{}).get('task')==result['task']):
                    result[topic] = parts[name][-1]
        if f.get('observation',{}).get('state') in ('between_samples','pending','expired'):
            step = run.manifest['step_ms']
            for stamp,block,quality in db.execute(
                    "SELECT t,block,quality FROM channels WHERE name='observation' AND t<? ORDER BY t DESC",(t,)):
                if stamp!=t-step or quality=='interrupted':
                    break
                parts,gaps = blocks.read(run.path,db,block,stamp,{'observation'})
                if 'observation' not in parts:
                    break
                if quality in ('observed','empty'):
                    result['previous'] = parts['observation']['observation']
                    break
                t = stamp
    return result


def project(packet, manifest, view, run=None):
    frame = packet['frame']
    if not frame:
        return
    if not run:
        from decision_status import plan_sample
        packet['observed_plan'] = plan_sample(frame)
    inputs = archived(run,packet) if run else packet.pop('view_inputs',{})
    obs = frame.get('observation',{})
    now = frame.get('sdk_ms',frame['sim_ms'])
    layers = packet['layers'] = decode(inputs.get('previous') or obs, inputs, now)
    layers['state'] = obs.get('state')
    values = manifest.get('binding',{}).get('planning',{}).get('values',{})
    timeout = values.get('local_decision_node/input_timeout.obstacle_map')
    bridge = layers.get('sparse')
    if bridge and timeout is not None and bridge['observed'] is not None:
        bridge['expired'] = timeout>0 and now-bridge['observed']>1000*timeout
    offset = now-frame['sim_ms']
    for data in [layers,*(layers[k] for k in (*PATHS,'sparse') if k in layers)]:
        for key in ('sample','delivered','observed'):
            if data.get(key) is not None:
                data[key] -= offset
    snap = manifest['snapshot']
    native = packet['native']
    for key in PATHS:
        points = layers.get(key,{}).get('points')
        native[key] = view.points(points) if points else []
    markers = [snap.get('start_pose'), *snap.get('waypoints',[]), snap.get('goal_pose')]
    native['markers'] = view.points(markers) if all(markers) else []
