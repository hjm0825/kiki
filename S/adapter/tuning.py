"""Track module parameter commits, never infer algorithm consumption from a ROS request."""
from copy import deepcopy
import math

from .traffic_permits import ORIGIN_MS


class RosParameters:
    def __init__(self, node, targets, observe):
        from rcl_interfaces.msg import ParameterEvent
        from rcl_interfaces.srv import GetParameters, SetParametersAtomically
        from rclpy.parameter import parameter_value_to_python
        from rclpy.qos import qos_profile_parameter_events

        self.node = node
        self.clients = {n: (node.create_client(SetParametersAtomically, f'/{n}/set_parameters_atomically'),
                            node.create_client(GetParameters, f'/{n}/get_parameters')) for n in targets}

        def changed(msg):
            stamp = msg.stamp.sec * 10**9 + msg.stamp.nanosec
            for item in msg.changed_parameters:
                observe(msg.node, item.name, parameter_value_to_python(item.value), stamp)

        self.events = node.create_subscription(ParameterEvent, '/parameter_events', changed,
                                               qos_profile_parameter_events)

    def unique(self, key):
        target = key.split('/')[0]
        names = self.node.get_node_names_and_namespaces()
        publishers = self.node.get_publishers_info_by_topic('/parameter_events')
        return (names.count((target, '/')) == 1 and
                sum(p.node_name == target and p.node_namespace == '/' for p in publishers) == 1)

    def send(self, key, value):
        from rcl_interfaces.srv import SetParametersAtomically
        from rclpy.parameter import Parameter
        node, name = key.split('/')
        setter, getter = self.clients[node]
        if not setter.service_is_ready() or not getter.service_is_ready():
            return None
        param = Parameter(name, value=value).to_parameter_msg()
        return setter.call_async(SetParametersAtomically.Request(parameters=[param]))

    def read(self, key):
        from rcl_interfaces.srv import GetParameters
        node, name = key.split('/')
        return self.clients[node][1].call_async(GetParameters.Request(names=[name]))

    @staticmethod
    def value(reply):
        from rclpy.parameter import parameter_value_to_python
        value, = reply.values
        return parameter_value_to_python(value)


class Tuning:
    def __init__(self, node, token, epoch, binding, enabled, transport=RosParameters):
        self.token, self.epoch, self.binding = token, epoch, binding
        self.enabled = enabled and bool(binding)
        self.latest, self.pending = {}, {}
        self.current = dict(planning={}, control={})
        targets = {key.split('/')[0] for role in self.current
                   for key, rule in binding[role]['rules'].items()
                   if rule['effect'] != 'next_start'} if self.enabled else set()
        self.transport = transport(node, targets, self.observe) if targets else None

    def observe(self, node, name, value, stamp_ns):
        key = node[1:]+'/'+name if node.startswith('/') else None
        if key not in self.pending:
            return
        row = self.pending[key]['row']
        ms = stamp_ns / 10**6 - ORIGIN_MS
        if (row['sent_ms'] is not None and row['sent_ms'] <= ms <= self.ms and type(value) is type(row['after'])
                and value == row['after'] and not row.get('commit')):
            row['commit'] = dict(source='/parameter_events', node=node, name=name, value=value,
                                 stamp_ns=stamp_ns, sdk_ms=ms, observed_ms=self.ms)
            if row['effect'] == 'conditional':
                row['commit']['speed_mps'] = self.speed if self.ms == ms else None

    def request(self, req, ready):
        from module_parameters import tuning_target
        if (not self.enabled or req['scene_epoch'] != self.epoch or not 0 <= req['at_ms'] <= self.ms):
            raise ValueError('调参已锁定、启动未核验或申请已失效')
        change = req['tune']
        role, key = change['role'], change['key']
        member = self.binding[role]
        rule, value = tuning_target(self.binding, change, self.current[role])
        before = self.current[role].get(key, member['values'][key])
        row = dict(token=self.token, scene_epoch=self.epoch, ego=self.binding['ego'], scope='run',
                   event=req['event'], requested_ms=req['at_ms'], processed_ms=self.ms, tune=change,
                   before=before, after=value, effect=rule['effect'], condition=rule.get('condition'),
                   sent_ms=None, receipt=None, effective_ms=None, status='unconfirmed')
        if not ready:
            row.update(status='rejected', error='申请时启动参数尚未核验，本次不下发')
            self.latest[key] = row
            return row
        if key in self.pending:
            row.update(status='rejected', error='同一参数仍有未确认的申请')
            return row
        self.latest[key] = row
        if rule['effect'] == 'next_start':
            row.update(status='next_start', note='本次不下发，需主动保存到场景')
        elif before == value:
            row.update(status='unchanged')
        elif rule['effect'] == 'conditional' and rule['condition'] != '静止时':
            row.update(error='S 无法核验此生效条件，未下发')
        else:
            self.pending[key] = dict(row=row)
            self.dispatch(key, self.pending[key])
        return row

    def dispatch(self, key, pending):
        row = pending['row']
        if row['effect'] == 'conditional':
            if self.speed != 0.:
                row.update(status='waiting_condition')
                return
            row['condition_sample'] = dict(sdk_ms=self.ms, speed_mps=self.speed, source='S')
        row['status'] = 'unconfirmed'
        try:
            if not self.transport.unique(key):
                raise ValueError('目标节点或参数事件发布者缺失或重名')
            future = self.transport.send(key, row['after'])
            if future is None:
                raise ValueError('模块参数服务不可用')
        except (ValueError, TypeError, RuntimeError, OverflowError, AssertionError) as exc:
            row.update(error=str(exc))
            del self.pending[key]
            return
        row.update(sent_ms=self.ms)
        pending['setter'] = future

    def poll(self, key, pending):
        row = pending['row']
        if 'setter' not in pending:
            self.dispatch(key, pending)
            return
        if not row['receipt'] and pending['setter'].done():
            result = pending['setter'].result().result
            row['receipt'] = dict(source='set_parameters_atomically', observed_ms=self.ms,
                                  successful=result.successful, reason=result.reason)
            if not result.successful:
                row.update(status='rejected', error=result.reason)
                del self.pending[key]
                return
        if not row['receipt'] or not row.get('commit'):
            return
        if row['effect'] == 'conditional' and row['commit'].get('speed_mps') != 0.:
            raise ValueError('模块已提交参数，提交时刻缺少静止证据')
        if not self.transport.unique(key):
            raise ValueError('参数回执来源不唯一')
        if 'getter' not in pending:
            pending['getter'] = self.transport.read(key)
        if not pending['getter'].done():
            return
        value = self.transport.value(pending['getter'].result())
        if type(value) is float and not math.isfinite(value):
            raise ValueError('模块参数回读不是有限值')
        row['readback'] = dict(source='get_parameters', observed_ms=self.ms, value=value)
        if type(value) is not type(row['after']) or value != row['after']:
            row.update(error='模块回读值与申请不符')
            pending['invalid'] = True
            return
        self.current[row['tune']['role']][key] = value
        row.update(status='effective', effective_ms=row['commit']['sdk_ms'], confirmed_ms=self.ms)
        del self.pending[key]

    def step(self, ms, verified, requests, speed):
        self.ms, self.speed = ms, speed
        ready = self.enabled and verified
        changes = []
        for key, item in list(self.pending.items()):
            if item.get('invalid'):
                continue
            row = item['row']
            try:
                self.poll(key, item)
            except (ValueError, TypeError, AttributeError, RuntimeError) as exc:
                row['error'] = str(exc)
                item['invalid'] = True
            if row != item.get('last'):
                changes.append(row)
                item['last'] = deepcopy(row)
        for req in requests:
            row = self.request(req, ready)
            if self.pending.get(row['tune']['key'], {}).get('row') is row:
                self.pending[row['tune']['key']]['last'] = deepcopy(row)
            changes.append(row)
        return deepcopy(dict(ready=ready, events=changes, latest=list(self.latest.values())))
