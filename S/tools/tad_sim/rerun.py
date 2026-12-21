"""Closed-loop inputs are reconstructed only from a verified, immutable run."""
from copy import deepcopy
from collections import defaultdict
import json

from module_binding import digest, ROLES
from module_parameters import tuning_target
from site_map import SiteMap


def _requests(run):
    events = run.events
    if any('missing' in e or e['action']=='manual_unprocessed' for e in events):
        raise ValueError('存在缺失或未处理的人工输入')
    inputs = [(e['sim_ms'], e['params']) for e in events if e['action']=='manual_request']
    recorded = [(frame['sim_ms'], r) for frame in run.frames(only=['navigation'])
                for r in frame['manual_requests']]
    if digest(inputs) != digest(recorded):
        raise ValueError('事件索引与逐帧人工请求不一致')
    return inputs


def _schedule(inputs, changes, binding, differences):
    if not isinstance(changes, dict):
        raise ValueError('请按事件编号指定调参修改')
    result, seen, found = [], set(), set()
    withdrawn = {r['undo'] for _,r in inputs if 'undo' in r}
    cancelled = {key for key,value in changes.items() if value is None}
    for t, original in inputs:
        r = deepcopy(original)
        key = r['event']
        if key in seen or type(t) is not int or t%50 or type(r['at_ms']) is not int or not 0<=r['at_ms']<=t:
            raise ValueError(f'事件编号或申请时刻无效 {key}')
        seen.add(key)
        if r.get('undo') in cancelled:
            differences.append(dict(path='events.'+key,before=original,after=None))
            continue
        if 'tune' in r and (key not in withdrawn or key in cancelled):
            # The human saw the previous frame. Replay at application time,
            # independent of the delay until the SDK polled the original inbox.
            t = r['at_ms']
            if key in changes:
                found.add(key)
                edit = changes[key]
                if edit is None:
                    differences.append(dict(path='events.'+key, before=original, after=None))
                    continue
                if not isinstance(edit,dict) or not edit or edit.keys()-{'at_ms','tune'}:
                    raise ValueError('调参事件只能修改申请时刻和目标值 '+key)
                r.update(edit)
                t = r['at_ms']
                if r!=original:
                    differences.append(dict(path='events.'+key,before=original,after=r))
            if type(t) is not int or t<0 or t%50:
                raise ValueError('调参申请须落在 50 ms 仿真步上 '+key)
            try:
                tuning_target(binding,r['tune'])
            except (KeyError, ValueError) as exc:
                raise ValueError(f'调参事件 {key} 不兼容，请修改或取消：{exc}') from exc
        result.append(dict(sim_ms=t, request=r))
    if changes.keys()-found:
        raise ValueError('不存在的调参事件 '+str(sorted(changes.keys()-found)))
    for row in result:
        r = row['request']
        if 'undo' in r:
            target = next((x for x in result if x['request']['event']==r['undo']),None)
            if not target or target['sim_ms']!=row['sim_ms']:
                raise ValueError('撤销目标缺失或不在同一批预览 '+r['undo'])
            # A withdrawn preview must never reach the worker, even for a tune.
            target['sim_ms']=row['sim_ms']
    return sorted(result,key=lambda row:row['sim_ms'])


def dispatch(manifest, epoch):
    queue = defaultdict(list)
    for row in manifest.get('rerun',{}).get('inputs',[]):
        request = dict(row['request'],scene_epoch=epoch)
        if 'task' in request:
            source, suffix = request['task'].split('/',1)
            if source!=manifest['baseline_id']:
                raise ValueError('导航输入不属于原任务')
            request['task']=manifest['request_id']+'/'+suffix
        queue[row['sim_ms']].append(request)
    return queue


def _member(service, role, original, edit, differences):
    if not isinstance(edit,dict) or edit.keys()-{'version','values'} or not isinstance(edit.get('values',{}),dict):
        raise ValueError('无效的版本或初值覆盖')
    version = edit.get('version',original['identity']['version'])
    entry = service.parameter_set(version)
    if entry.identity['role']!=role:
        raise ValueError('模块类别不符')
    same = version==original['identity']['version']
    if same and (entry.identity!=original['identity'] or entry.rules!=original['rules']):
        raise ValueError('原安装内容或参数声明已变化')
    if not same:
        differences.append(dict(path=role+'.version',before=original['identity'],after=entry.identity))
    before = original['values']
    values = entry.validate({**(before if same else entry.values),**edit.get('values',{})})
    overrides = {k:v for k,v in values.items() if v!=entry.values[k]}
    for key in sorted(before.keys()|values.keys()):
        if key not in before or key not in values or digest(before[key])!=digest(values[key]):
            differences.append(dict(path=role+'.'+key,before=before.get(key),after=values.get(key)))
    return dict(identity=entry.identity,values=values,overrides=overrides,rules=entry.rules)


def inspect(service, baseline_id, changes):
    if not isinstance(changes,dict) or changes.keys()-{'planning','control','events'}:
        raise ValueError('重跑只支持按模块修改版本、初值及调参事件')
    run = service.recorded_run(baseline_id)
    m = run.manifest
    snapshot = m.get('snapshot',{})
    binding = deepcopy(m.get('binding',{}))
    blockers, differences = [], []
    reply = dict(baseline_id=baseline_id,runnable=False,blockers=blockers,differences=differences,
                 tuning=[],parameters={},versions={})
    if m.get('pilot'):
        blockers.append('试跑须从已准入批次另行复测')
    if snapshot.get('first_case') and changes:
        blockers.append('真实路界首测仅允许按原始条件重跑')
    if run.schema!=2 or not snapshot.get('native_scene_digest') or not binding:
        blockers.append('旧录制缺少完整场景快照、主车绑定或有效参数，仍可回看')
    if run.status!='complete' or not m.get('events_complete'):
        blockers.append('原运行未完整结束，无法确认全部输入')
    if not binding:
        return reply, None
    if m.get('step_ms')!=50 or m.get('request_id')!=baseline_id:
        blockers.append('原运行编号或步长不一致')
    try:
        scene = service.scenes.restore(snapshot['scene_digest'])
        native = dict(snapshot)
        native['scene_digest']=native.pop('native_scene_digest')
        if digest(scene.configuration)!=digest(dict(schema=2,snapshot=native,binding=binding)):
            blockers.append('已冻结的原生场景与 S 配置不一致')
        site = SiteMap.load(service.state,snapshot['bundle_id'],scene.map_path) if snapshot.get('map_kind')=='business' else None
        for key, actual in service.resources(site).items():
            if snapshot.get(key)!=actual:
                blockers.append('环境或地图已改变 '+key)
                differences.append(dict(path='snapshot.'+key,before=snapshot.get(key),after=actual))
    except (KeyError,ValueError,OSError,TypeError) as exc:
        blockers.append('场景快照无法恢复 '+str(exc))
    try:
        loaded = json.loads((run.path/'module-readback.json').read_bytes())
        if loaded['token']!=run.run_id or loaded['differences']!={}:
            raise ValueError('原运行参数回读不匹配')
        for role in ROLES:
            for key,value in binding[role]['values'].items():
                if digest(loaded['parameters'][key])!=digest(value):
                    raise ValueError('有效参数不符 '+key)
    except (KeyError,ValueError,OSError,TypeError) as exc:
        blockers.append('原始有效参数缺失或不一致 '+str(exc))
    for role in ROLES:
        try:
            original=binding[role]
            reply['versions'][role]=original['identity']['version']
            reply['parameters'][role]={k:original['values'][k] for k in original['rules']}
            member=_member(service,role,original,changes.get(role,{}),differences)
            if not changes.get(role) and digest(member)!=digest(original):
                raise ValueError('初始配置与原始参数不一致')
            binding[role]=member
            reply['parameters'][role]={k:member['values'][k] for k in member['rules']}
        except (KeyError,ValueError,OSError,TypeError) as exc:
            blockers.append(role+' '+str(exc))
    if all(role in binding and 'identity' in binding[role] for role in ROLES):
        p,c = (binding[role]['identity'] for role in ('planning','control'))
        if any(p.get(k)!=c.get(k) for k in ('interface','protocol_sha256')):
            blockers.append('规划和控制协议不兼容')
        if binding.get('weather',{}).get('effects',{}).get('algorithm') and not p.get('frozen'):
            blockers.append('天气算法输入与目标版本不兼容')
    try:
        if run.schema==2 and run.status=='complete':
            audit=run.audit()
            if audit['gaps']:
                blockers.append('原始通道缺失 '+str(audit['gaps'][0]))
            inputs=_requests(run)
            reply['tuning']=[r for _,r in inputs if 'tune' in r]
            schedule=_schedule(inputs,changes.get('events',{}),binding,differences)
    except (KeyError,ValueError,OSError,TypeError) as exc:
        blockers.append('事件无法还原 '+str(exc))
    if blockers:
        return reply, None
    plan=dict(changes=changes,inputs=schedule,differences=differences)
    reply['runnable']=True
    reply['checked_digest']=digest([baseline_id,snapshot,binding,plan])
    plan['checked_digest']=reply['checked_digest']
    return reply, (scene,native,binding,plan)


def checked(service, body):
    reply, result=inspect(service,body['baseline_id'],body.get('changes',{}))
    if not result:
        raise ValueError('；'.join(reply['blockers']))
    if body.get('checked_digest')!=reply['checked_digest']:
        raise ValueError('请重新核对重跑差异')
    return result
