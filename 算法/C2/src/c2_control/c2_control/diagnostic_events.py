"""Read original callback outcomes without changing their return/await behavior."""
from functools import wraps
import inspect
import json
import sys
import time


def _failure(node, error):
    try:
        source = getattr(node, '_module_diagnostics', None)
        if source is not None:
            source.error = 'event observation incomplete: ' + repr(error)
            source.errors += 1
        authority = getattr(node, '_diagnostics', None)
        if authority is not None:
            authority.disabled = 'event observation incomplete: ' + repr(error)
    except Exception:
        # Even failure reporting must not replace the original callback result.
        pass


def _context(node):
    state = getattr(node, '_state', None)
    return dict(actual_epoch=getattr(state, 'scene_epoch', getattr(node, '_scene_epoch', None)),
                actual_task_id=getattr(state, 'task_id', getattr(node, '_task_id', '')))


def _fields(value, names):
    return {name: getattr(value, name) for name in names if hasattr(value, name)}


def _emit(node, namespace, code, reason, evidence):
    source = getattr(node, '_module_diagnostics', None)
    if source is not None:
        source.completed_event(namespace, code, reason, evidence)
    else:
        authority = getattr(node, '_diagnostics', None)
        if authority is not None:
            authority.operation_event(namespace, code, reason, evidence)


def _request(node, request):
    try:
        result = _fields(request, ('scene_epoch', 'expected_epoch', 'expected_bundle_id',
                                   'task_id', 'object_id', 'motion_id', 'command'))
        for field in ('config', 'obstacle'):
            nested = getattr(request, field, None)
            if nested is not None:
                result[field] = _fields(nested, ('object_id', 'motion_id', 'actor_id'))
        return result
    except Exception as exc:
        _failure(node, exc)
        return {'observation_incomplete': True}


def _response(node, callback, request, response):
    try:
        # Successful queries/admissions are not failures; actual async terminal
        # failures are recorded separately at the OperationStatus outlet.
        if not (getattr(response, 'accepted', None) is False or
                getattr(response, 'success', None) is False):
            return
        result = _fields(response, ('accepted', 'success', 'operation_id', 'error_code',
                                    'message', 'actor_id', 'motion_id', 'object_id'))
        evidence = dict(_context(node), callback=callback, request=request,
                        response=result, operation_id=result.get('operation_id', ''),
                        outcome_kind='service_response')
        _emit(node, 'REQUEST', 'REJECTED', result.get('error_code', '') + ': ' +
              result.get('message', ''), evidence)
    except Exception as exc:
        _failure(node, exc)


def _callback_failed(node, callback, request, error):
    try:
        evidence = dict(_context(node), callback=callback, request=request,
                        outcome_kind='callback_exception', exception_type=type(error).__name__,
                        original_error=str(error), operation_id='')
        _emit(node, 'REQUEST', 'CALLBACK_EXCEPTION', str(error), evidence)
    except Exception as exc:
        _failure(node, exc)


def observe_service(method=None, *, owner_attribute=None):
    """Keep coroutine callbacks coroutines, and original exceptions unchanged."""
    def decorate(callback):
        def owner(instance):
            return getattr(instance, owner_attribute) if owner_attribute else instance
        if inspect.iscoroutinefunction(callback):
            @wraps(callback)
            async def call(self, request, response):
                node = owner(self)
                evidence = _request(node, request)
                try:
                    result = await callback(self, request, response)
                except Exception as exc:
                    _callback_failed(node, callback.__qualname__, evidence, exc)
                    raise
                _response(node, callback.__qualname__, evidence, result)
                return result
        else:
            @wraps(callback)
            def call(self, request, response):
                node = owner(self)
                evidence = _request(node, request)
                try:
                    result = callback(self, request, response)
                except Exception as exc:
                    _callback_failed(node, callback.__qualname__, evidence, exc)
                    raise
                _response(node, callback.__qualname__, evidence, result)
                return result
        return call
    return decorate(method) if method is not None else decorate


def operation_status(node, status):
    try:
        if status.state != status.FAILED:
            return
        evidence = dict(_context(node), outcome_kind='operation_terminal',
            original_status=_fields(status, ('operation_id', 'scene_epoch', 'state',
                'error_code', 'message', 'object_id', 'actor_id', 'motion_id', 'report_path')),
            operation_id=status.operation_id, motion_id=status.motion_id, actor_id=status.actor_id)
        _emit(node, 'REQUEST', 'OPERATION_FAILED', status.error_code + ': ' + status.message, evidence)
    except Exception as exc:
        _failure(node, exc)


def runtime_event(node, code, reason, *, context=None, collision=None, error=None, speed=None,
                  source_actor=None, ignored=None):
    try:
        evidence = dict(_context(node), outcome_kind='runtime_original_branch',
                        backend_safety_lock=node._faulted)
        if context is not None:
            evidence['requested_context'] = _fields(context, ('scene_epoch', 'task_id', 'control_allowed'))
        if collision is not None:
            evidence.update(carla_frame=collision.frame,
                other_actor_id=collision.other_actor.id, other_actor_type=collision.other_actor.type_id,
                normal_impulse=_fields(collision.normal_impulse, ('x', 'y', 'z')))
            evidence['ignored_by_original_collision_rule'] = ignored
        if source_actor is not None:
            evidence['source_actor'] = _fields(source_actor, ('id', 'type_id'))
            evidence['actor_id'] = source_actor.id
        if error is not None:
            evidence['original_error'] = str(error)
        if speed is not None:
            evidence['actual_speed_mps'] = speed
        _emit(node, 'RUNTIME_EVENT', code, reason, evidence)
    except Exception as exc:
        _failure(node, exc)



def capture_lease_receipt(node, message, gate, accepted, sim, wall):
    """Call under the original gate lock; capture scalars, never call valid()."""
    try:
        if getattr(node, '_module_diagnostics', None) is None:
            return None
        return dict(observed_monotonic_ns=time.monotonic_ns(),
            actual_epoch=gate.epoch, actual_task_id=gate.task,
            request=dict(scene_epoch=message.scene_epoch, task_id=message.task_id,
                sequence=message.sequence, enabled=message.enabled, suspended=getattr(message, 'suspended', False),
                stamp_sec=message.header.stamp.sec, stamp_nanosec=message.header.stamp.nanosec),
            receive_sim_seconds=sim, receive_wall_seconds=wall,
            accepted=accepted, original_reason=gate.last_receipt_reason,
            gate_after_receive=dict(sequence=gate.sequence, stamp=gate.stamp, wall=gate.wall,
                started=gate.started, enabled=gate.enabled, closed=gate.closed,
                confirming_renewal=getattr(gate, 'confirming_renewal', False)),
            scope='historical receipt only; not current lease validity or control authorization')
    except Exception as exc:
        _failure(node, exc)
        return None


def record_lease_receipt(node, receipt):
    """Call after releasing the business lock; failures never change control."""
    try:
        if receipt is not None:
            source = getattr(node, '_module_diagnostics', None)
            if source is not None:
                source.lease_received(receipt)
    except Exception as exc:
        _failure(node, exc)


def remember_lease_context(node, message):
    """Only after the original context callback accepts the message."""
    try:
        if getattr(node, '_module_diagnostics', None) is not None:
            node._diagnostic_lease_context = (message.scene_epoch, message.task_id,
                                              message.control_allowed)
    except Exception as exc:
        _failure(node, exc)


def capture_lease_evaluation(node, gate, result, sim, wall, *, expected=None,
                             required=True, evaluated=True):
    """Copy the original decision, never evaluate valid()/fresh() a second time.

    Runtime calls under its existing gate lock. Tracker callbacks are serialized.
    No diagnostic lock, JSON encoding or publication is done here.
    """
    try:
        if getattr(node, '_module_diagnostics', None) is None:
            return None
        if expected is None:
            context = getattr(node, '_diagnostic_lease_context', None)
            if context is not None and context[:2] == (gate.epoch, gate.task):
                expected = context[2]
        return dict(actual_epoch=gate.epoch, actual_task_id=gate.task,
            observed_monotonic_ns=time.monotonic_ns(), sim_seconds=sim, wall_seconds=wall,
            required=required, expected=expected, evaluated=evaluated,
            original_valid_result=result if evaluated else None,
            gate=dict(sequence=gate.sequence, stamp=gate.stamp, wall=gate.wall,
                      started=gate.started, enabled=gate.enabled, closed=gate.closed,
                      confirming_renewal=getattr(gate, 'confirming_renewal', False)),
            scope='original decision at control evaluation; not authorization; latch cause not inferred')
    except Exception as exc:
        _failure(node, exc)
        return None


def spin_exception_evidence(node, error):
    """Bounded stderr evidence only; the caller must re-raise the original error."""
    try:
        evidence = dict(observed_monotonic_ns=time.monotonic_ns(),
                        exception_type=type(error).__name__[:128],
                        error=str(error)[:1024], context_ok=None, subscription=None)
        try:
            evidence['context_ok'] = bool(node.context.ok())
        except Exception as exc:
            evidence['context_observation_error'] = type(exc).__name__[:128]
        cursor = error.__traceback__
        for _ in range(16):
            if cursor is None:
                break
            frame = cursor.tb_frame
            if (frame.f_globals.get('__name__') == 'rclpy.executors'
                    and frame.f_code.co_name == '_take_subscription'):
                try:
                    sub = frame.f_locals.get('sub')
                    message_type = sub.msg_type
                    evidence['subscription'] = dict(configured_topic=str(sub.topic)[:256],
                        message_type=(message_type.__module__ + '.' + message_type.__name__)[:256])
                except Exception as exc:
                    evidence['subscription_observation_error'] = type(exc).__name__[:128]
            cursor = cursor.tb_next
        evidence['traceback_truncated'] = cursor is not None
        print('SCENE_EXECUTOR_EXCEPTION ' + json.dumps(evidence), file=sys.stderr, flush=True)
    except Exception:
        pass  # Even stderr or traceback inspection failure cannot replace the original exception.
