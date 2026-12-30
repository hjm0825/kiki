"""Attach direct S actuator readings and separately verified P2/C1 chart channels."""

from .channels import Collected, module_at
from .contract import number, stamp


def _applied(command, gaps, t, step):
    """A recorded control value can exist without any associated source stamp."""
    if 'control' in gaps or not isinstance(command, dict) or not command:
        return dict(state='absent')
    source = command.get('source_ms')
    if source is None:
        return dict(state='unbound' if t else 'initial')
    if not stamp(source) or source >= t or source % step:
        return dict(state='invalid')
    return dict(state='bound', source_ms=source)


def _record(value):
    return value if isinstance(value, dict) else {}


def _same(a, b):
    """Compare receipt and context fields without equating a boolean and a counter."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(v, b[k]) for k, v in a.items())
    return a == b


def _controller(p, module, t, step):
    """Check this tick's reported C1 result, independently of the older S input."""
    c = _record(p.get('control'))
    reply = _record(c.get('receipt'))
    h = _record(reply.get('header'))
    permit = _record(_record(p.get('decision')).get('permission'))
    ctx = p['context']
    grant = permit.get('grant')
    seq = t // step + 1
    if not (module_at(module, t) and module['source_ms'] == t and
            module['state'] in ('tracking', 'braking', 'arrived', 'rejected') and
            module['state'] == c.get('state') and _same(module.get('output'), reply) and
            stamp(grant) and grant > 0 and _same(grant, reply.get('grant')) and
            _same(module.get('input'), dict(grant=grant, sequence=seq)) and
            _same(h.get('context'), ctx) and _same(permit.get('context'), ctx) and
            h.get('source') == 'c1' and h.get('instance') == ctx['task'] and
            _same(h.get('version'), 1) and _same(h.get('sequence'), seq) and
            _same(h.get('stamp_ms'), t) and stamp(h.get('expires_ms')) and h['expires_ms'] > t and
            type(reply.get('accepted')) is bool and reply['accepted'] == (c['state'] != 'rejected')):
        return None
    return c


def _decision(p, module, t):
    """A stale, guarded or invalid LD response cannot supply the active cap."""
    d = _record(p.get('decision'))
    raw = _record(_record(d.get('product')).get('ld'))
    if not (module_at(module, t) and module['source_ms'] == t and raw and
            d.get('origin') != 'independent_guard' and _same(module.get('output'), raw) and
            _same(raw.get('source_ns'), t * 1_000_000) and
            type(raw.get('valid')) is bool and type(raw.get('stop')) is bool and
            module['state'] == ('invalid' if not raw['valid'] else 'stop' if raw['stop'] else 'evaluated')):
        return None
    return raw


class MotionPage(Collected):
    """No queries outside analysis_page's window plus the Jerk predecessor."""
    def __init__(self, run):
        super().__init__(run)
        self._clock = {}

    def _sample(self, db, t, ref, channels):
        frame, gaps = super()._sample(db, t, ref, channels)
        if frame is None or 'motion' in gaps:
            return None, gaps
        step = self.run.manifest['step_ms']
        command = frame.get('control')
        origin = _applied(command, gaps, t, step)
        actual = {k: command[k] for k in ('brake', 'throttle') if origin['state'] != 'absent'
                  and number(command.get(k)) and 0 <= command[k] <= 1}

        # Collected has already checked run, scene, ego, module instance and version.
        # The native reader also has unbound fallbacks in p2.control and
        # decision.constraints. Never attribute these to a missing module.
        p = frame['p2']
        modules = dict(self.frames.get(t) or {})
        gaps = dict(gaps)
        control = _controller(p, modules.get('control'), t, step)
        ld = _decision(p, modules.get('ld'), t)
        if control is None:
            modules['control'] = None
            if p.get('control') or _record(p.get('product')).get('control'):
                gaps['c1_report'] = 'C1 回执、身份或同拍授权缺证'
        if ld is None:
            modules['ld'] = None
            if _record(p.get('product')).get('ld') or _record(p.get('decision')).get('constraints'):
                gaps['ld_report'] = 'LD 同拍输出或身份缺证'
        self.frames[t] = modules

        cap = None
        if ld:
            if (ld['valid'] and stamp(ld.get('deadline_ns')) and ld['deadline_ns'] > t * 1_000_000
                    and number(ld.get('speed_limit')) and ld['speed_limit'] >= 0):
                cap = ld['speed_limit']
            else:
                gaps['ld_report'] = 'LD 限速无效、过期或未记录'
        self._clock[t] = origin, p['context'], cap

        # Only pass the validated observations into S's speed-error computation.
        ctl = {}
        if control and control['receipt']['accepted']:
            ctl = {k: control[k] for k in ('target_speed', 'cte') if number(control.get(k))}
        decision = dict(_record(p.get('decision')), constraints={})
        return dict(frame, control=actual, p2=dict(p, control=ctl, decision=decision)), gaps

    def annotate(self, row, step):
        t, values = row['t'], row['values']
        values.pop('applied_age', None)
        if t not in self._clock:
            row['motion'] = dict(present=False, state='frame')
            values.clear()
            row['states'][1:] = [None]*6
            row['sources'][1:] = [None]*6
            return
        origin, context, cap = self._clock[t]
        row['motion'] = dict(origin, present=True)
        values.pop('maximum', None)
        if cap is not None:
            values['maximum'] = cap
        if origin['state'] == 'bound':
            values['applied_age'] = t - origin['source_ms']
        previous = self._clock.get(t-step)
        if not previous or not _same(previous[1], context):
            # S computes Jerk from two acceleration samples. Never span a new planning context.
            values.pop('jerk', None)
