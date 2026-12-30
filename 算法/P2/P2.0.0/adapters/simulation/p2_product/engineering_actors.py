"""S pedestrian edits. Only the isolated engineering SDK and its PID 1 dispatcher."""
import math
import os
import socket
import struct
import time
from types import SimpleNamespace

from adapter import editable_world as world
from .world_channel import MAX_AGE_NS, STEP_MS, operation, receive, require, send, tick


def enabled(case):
    # The formal wall engines can describe curved, non-rectangular surfaces.
    # A rectangle-only placement check cannot certify a free point there.
    return (not case.get('operator_actions') and not case.get('supplement') and
            'formal_walls' not in case['program'] and
            not (case['clause']=='Q26.8' and case['condition']['params'].get('freeze_clock') is True))


def _name(token):
    # Abstract UNIX addresses are private to the isolated network namespace.
    return '\0p2-actor-' + token


def _check_peer(peer, expected_pid):
    pid, uid, _ = struct.unpack('3i', peer.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i')))
    require(pid == expected_pid and uid == os.geteuid(), '投放端与本次独立工程进程不符')


def _event(body, epoch):
    data = body['payload']
    cmd = dict(op='add', kind='pedestrian', id=1_000_000+data['revision'],
               x=data['longitudinal'], y=data['lateral'], yaw=math.copysign(math.pi/2,data['travel']),
               width=.6, length=.6, height=1.7, speed=data['speed'], route=[[0.,data['travel']]])
    return dict(event=body['request_id'], scene_epoch=epoch, reference=data['reference'],
                at_ms=body['at_ms'], command=world.validate(cmd))


def _source(frame, token, epoch, ms):
    p = frame['p2']
    require(frame['sim_ms']==frame['sdk_ms']==frame['world']['ms']==ms and
            frame['world']['token']==p['context']['task']==token and
            frame['world']['epoch']==p['context']['epoch']==epoch and
            p['context']['ego']=='Ego_001' and not p['product'].get('operator_actions'),
            '实录帧、世界代次或工程权限不符')


class Pending:
    """The runner owns previews. No request reaches the SDK until a real step or release."""
    def __init__(self, token, epoch, shape, sdk_pid):
        self.token, self.epoch, self.shape, self.sdk_pid = token, epoch, shape, sdk_pid
        self.draft = None

    def edit(self, body, run):
        packet = run.at(None)
        require(run.run_id == self.token and run.status == 'recording' and
                packet['status']=='ok' and packet['sample_ms']==body['at_ms'] and not packet['gaps'],
                '冻结实录缺失或已结束')
        frame = packet['frame']
        _source(frame,self.token,self.epoch,body['at_ms'])
        if body['action']=='undo_pedestrian':
            require(self.draft and body['payload']['preview_id']==self.draft['preview_id'], '预览已撤销或失效')
            key = self.draft['preview_id']
            self.draft = None
            return dict(phase='withdrawn', preview_id=key, reason='撤销本次预览，没有下发给仿真世界')
        require(not self.draft and body['action']=='preview_pedestrian', '先核对已有行人预览')
        p = frame['p2']
        require(not frame.get('failed') and not p.get('protection') and
                (p['product'].get('fault') or {}).get('level') not in (3,4),
                '拒绝在控制失败或待处置保护状态中添加行人')
        pose = SimpleNamespace(x=frame['x'],y=frame['y'],yaw=frame['yaw'])
        manual = _event(body,self.epoch)
        cmd, metrics = world.placement(manual,pose,self.shape)
        polygons = [world.ego_box(pose,self.shape), *(world.box(o) for o in frame['objects'])]
        overlap = not world.swept_clear(cmd,cmd,polygons)
        self.draft = dict(preview_id=body['request_id'], object_id=world.object_id(cmd),
                          payload=body['payload'], source_ms=body['at_ms'], x=cmd['x'], y=cmd['y'],
                          end=cmd['route'][0], overlap=overlap, clearance_m=metrics['clearance_m'])
        return dict(phase='previewed', preview_id=body['request_id'],
                    reason=('当前落点重叠。' if overlap else '')+'尚未投放，首次推进时核对实际位置')

    def dispatch(self, release):
        require(os.getpid()==1 and self.draft and self.draft['source_ms']==release['at_ms'],
                '仅限独立工程调度器在同一次冻结时刻下发')
        with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as channel:
            channel.settimeout(.5)
            channel.connect(_name(self.token))
            _check_peer(channel,self.sdk_pid)
            send(channel, dict(token=self.token, epoch=self.epoch, draft=self.draft, release=release,
                               sent_ns=time.monotonic_ns()))

    def confirm(self, release, run):
        ms = release['at_ms']+STEP_MS
        packet = run.at(ms)
        require(run.run_id==self.token and packet['status']=='ok' and packet['sample_ms']==ms
                and not packet['gaps'], 'SDK 首次推进帧缺证')
        f = packet['frame']
        _source(f,self.token,self.epoch,ms)
        submitted = self.draft
        result = f['world']['pedestrian_edit']
        event = result['receipt']
        cmd = event['command']
        objects = [v for v in f['objects'] if v['id']==submitted['object_id']]
        require(result['release_id']==release['request_id'] and event['origin']=='manual' and
                event['event']==submitted['preview_id'] and event['dispatch_ms']==ms and
                event['trigger_ms']==submitted['source_ms'] and event['scene_epoch']==self.epoch and
                world.object_id(cmd)==submitted['object_id'] and cmd['kind']=='pedestrian' and
                event in f['world']['results'] and
                ((event['error'] and event['effective_ms'] is None and not objects) or
                 (not event['error'] and event['effective_ms']==ms and len(objects)==1 and
                  objects[0]['created_ms']==ms and all(objects[0][k]==cmd[k]
                     for k in ('kind','x','y','yaw','speed','length','width','height')))),
                'SDK 投放动作、执行时刻或实体与本次预览不一致')
        receipt = f['p2']['product']['pedestrian']['last']
        require(receipt['preview_id'] == submitted['preview_id'] and receipt['release_id']==release['request_id']
                and receipt['dispatch_ms']==ms and receipt['effective_ms']==event['effective_ms']
                and receipt['error']==event['error'] and receipt['object_id']==submitted['object_id']
                and receipt['status']==('rejected' if event['error'] else 'applied'),
                '行人回执与世界动作不一致')
        self.draft = None
        return receipt


def accept(message, token, epoch, ms, seen):
    """Revalidate both user operations and the transmission time in the SDK."""
    draft, release = message['draft'], message['release']
    key, data = draft['preview_id'], draft['payload']
    before = dict(run_id=token,epoch=epoch,frozen=True,source_ms=ms-STEP_MS,
                  revision=data['revision'],can_edit=True)
    body = dict(request_id=key, action='preview_pedestrian', run_id=token,
                at_ms=draft['source_ms'], ego='Ego_001', payload=data)
    operation(body, token, before)
    operation(release, token, dict(before,draft=draft, revision=before['revision']+1))
    require(message['token']==token and message['epoch']==epoch and
            release['action'] in ('step','unfreeze') and key != release['request_id'] and
            key not in seen and release['request_id'] not in seen and type(message['sent_ns']) is int and
            0 <= time.monotonic_ns()-message['sent_ns'] <= MAX_AGE_NS, '行人交付跨代、重复或已超时')
    event = _event(body,epoch)
    require(draft['object_id']==world.object_id(event['command']), '行人编号不符')
    seen.update((key, release['request_id']))
    return event, release['request_id']


def detection(packet, ident, ms, start, token, epoch):
    h = packet.get('header') or {}
    ctx = h.get('context') or {}
    t = h.get('stamp_ms')
    if not (packet.get('complete') is True and tick(t) and start<=t<=ms<h.get('expires_ms',-1)
            and ctx.get('task')==token and ctx.get('epoch')==epoch and ctx.get('ego')=='Ego_001'
            and h.get('source')=='perception' and h.get('instance')==token):
        return None
    hits = [o for o in packet['objects'] if str(o['id'])==str(ident)]
    return t if len(hits)==1 and hits[0].get('kind')=='pedestrian' else None


class EngineeringActors:
    """Keep the original trigger intact. Add S participants before sweep and observation."""
    def __init__(self, trigger, token, epoch, shape):
        self.trigger, self.token, self.epoch = trigger, token, epoch
        self.owner = world.Owner(token,epoch,shape,[],[])
        self.receiver = world.Receiver(token,epoch,shape=shape)
        self.seen, self.events = set(), []
        self.listener = socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        self.listener.setblocking(False)
        self.listener.bind(_name(token))
        self.listener.listen(1)

    def __getattr__(self, key):
        return getattr(self.trigger,key)

    def close(self):
        self.listener.close()

    def incoming(self, ms):
        try:
            peer,_ = self.listener.accept()
        except BlockingIOError:
            return None
        with peer:
            peer.setblocking(False)
            _check_peer(peer,1)
            return accept(receive(peer),self.token,self.epoch,ms,self.seen)

    def step(self, ms, state, traffic, **kwargs):
        base = self.trigger.step(ms,state,traffic,**kwargs)
        require(base['token']==self.token and base['epoch']==self.epoch and base['ms']==ms,
                '基础场景与工程行人时钟不一致')
        incoming = self.incoming(ms)
        edits = [incoming[0]] if incoming else []
        expected = [('manual',e['event'],e['at_ms'],e['command']) for e in edits]
        actors = base['entities']
        extra = self.owner.step(ms,state,actors,edits,dispatch_ms=0)
        items = self.receiver.accept(ms,extra,actors,expected,state=state,manual=edits,dispatch_ms=0)
        if not items and not incoming:
            return base
        result = dict(base,entities=actors+items,results=base['results']+extra['results'],
                      ego_contacts=base['ego_contacts']+extra['ego_contacts'],
                      script_contacts=base['script_contacts']+extra['script_contacts'])
        if incoming:
            receipt, = extra['results']
            key = world.object_id(receipt['command'])
            result['pedestrian_edit'] = dict(release_id=incoming[1],receipt=receipt)
            self.events.append(dict(preview_id=receipt['event'],release_id=incoming[1],object_id=key,
                status='rejected' if receipt['error'] else 'applied',dispatch_ms=ms,
                effective_ms=receipt['effective_ms'],error=receipt['error'],
                first_sensor_ms=None,first_sensor_received_ms=None,first_input_ms=None))
        return result

    def observe(self, frame):
        if not self.events:
            return
        p, ms = frame['p2'], frame['sim_ms']
        for event in self.events:
            if event['status']!='applied':
                continue
            args = (event['object_id'],ms,event['effective_ms'],self.token,self.epoch)
            if event['first_sensor_ms'] is None:
                measured = detection(frame['sensor_input'],*args)
                if measured is not None:
                    event.update(first_sensor_ms=measured, first_sensor_received_ms=ms)
            if event['first_input_ms'] is None and detection(p['input']['observations'],*args) is not None:
                event['first_input_ms'] = ms
        p['product']['pedestrian'] = dict(last=self.events[-1].copy(),
                                           records=[event.copy() for event in self.events])
