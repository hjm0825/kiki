"""Independent C1 publication -> S actuator -> measured response proof, Q27.10 only."""
import hashlib
import json
import math

LOSS_ID = 'b8407d5e4a35ceb3d42350001cd6dd5257828a50038af52ec91acb18dfac3a00'


def require(ok, why):
    if not ok:
        raise ValueError('控制执行链 ' + why)


def same(a, b):
    encode = lambda v: json.dumps(v, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))
    return encode(a) == encode(b)


def loss_case(c):
    if c.get('cid') != LOSS_ID:
        return False
    raw = json.dumps({k:v for k,v in c.items() if k != 'case_sha256'}, sort_keys=True,
                     ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
    require(c.get('category')=='S09' and c.get('clause')=='Q27.10' and
            c['condition']['params']['first']=='控制失联' and c['step_ms']==50 and
            hashlib.sha256(raw).hexdigest()==c['case_sha256'], '条件未绑定')
    return True


class DeliveryAudit:
    """Reconstruct both S timeouts and require a stopped T100 for the entire trial."""

    def __init__(self, context):
        self.context = context
        self.previous = self.anchor_wall = self.last_wall = self.applied = None
        self.next_ms = 0

    def verify(self, f):
        ms = self.next_ms
        seq = ms // 50 + 1
        sent = seq <= 5
        p = f['p2']
        src = p['control']
        h = src['receipt']['header']
        proof = f['actuator_delivery']
        wall = proof['monotonic']
        require(f['sim_ms'] == ms and f['speed'] == 0. and f['acceleration'] == 0. and
                (f['jerk'] is None if not ms else f['jerk'] == 0.), '失联前已运动或失联后发生位移')
        if self.applied is not None:
            require(same(f['control'], self.applied), '实测施加项与独立复算不符')
            require('actuator_feedback' in f,'非首帧缺执行回读')
            last=self.previous['source_sequence']
            proof_feedback=dict(measured_ms=ms,source_sequence=last,published_sequence=seq-1,
                                age_ms=ms-(last-1)*50 if last else None,matched=(last==seq-1))
            require(same(f['actuator_feedback'],proof_feedback),'执行回读与实际命令序列不符')
        require(type(wall) is float and math.isfinite(wall) and wall > 0 and
                (self.last_wall is None or wall > self.last_wall), '执行器时钟倒退或非数值')
        require(same(h['context'], self.context) and h['source']=='c1' and h['stamp_ms']==ms
                and h['sequence']==seq and src['receipt']['accepted'] is True,
                '未保留原始接受回执')
        require((p['input']['scene'].get('dispatch_inhibited',False) is sent) and
                (not sent or p['decision']['permission']['phase']=='preparing'),
                '准备阶段或实际发车许可不符')
        command = dict(task_id=self.context['task'],scene_epoch=self.context['epoch'],
                       sequence=seq,stamp_seconds=ms/1000.,
                       **{k:src[k] for k in ('throttle','brake','steer')})
        if sent:
            require(src['throttle']==src['steer']==0. and src['brake']==1.,'失联前非全制动')
            self.anchor_wall = wall
        timeout = (ms / 1000. - min(ms,200)/1000. > .5 or wall - self.anchor_wall > .5)
        output = dict(throttle=0., brake=1., steer=0., accepted=not timeout,
                      reason='timeout' if timeout else 'accepted',source_sequence=0 if timeout else min(seq,5))
        expected = dict(sequence=seq,command=command,forwarded=sent,accepted=True if sent else None,
                        output=output,source_ms=ms,monotonic=wall)
        require(same(proof, expected), '门控输出、接收时钟或丢弃顺序不符')
        link = dict(anchor=None if sent else dict(sequence=5,stamp_ms=200),
                    dropped=max(seq-6,0),timeout_ms=800 if ms>=800 else None,
                    emergency_ms=850 if ms>=850 else None,previous=self.previous,stamp_ms=ms)
        require(same(f['execution_link'],link),'监督链与实际门控记录不符')
        self.applied = dict(source_ms=None if timeout else min(ms,200),
                            **{k:v for k,v in output.items() if k!='source_sequence'})
        self.previous = output
        self.last_wall = wall
        self.next_ms += 50
