"""Bind installed identities to one native reset and its two independent SDK receipts."""
import hashlib
import json
from pathlib import Path

from ego_config import encode, ROLES
from adapter.sensor_config import validate as validate_observation
from adapter import weather
from release_store import identity, verify


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def bind(service, scene_id, revision):
    result = service.scene_config(dict(scene_id=scene_id, ego='Ego_001'))
    if type(revision) is not int or revision < 1 or result['revision'] != revision:
        raise ValueError('场景主车配置修订已变化，请重新准备')
    return bind_config(service, scene_id, revision, result)


def bind_config(service, scene_id, revision, result):
    if result['blockers']:
        raise ValueError('主车模块无法加载 '+encode(result['blockers']))
    config = result['config']
    binding = dict(scene_id=scene_id, revision=revision, ego='Ego_001')
    binding['observation'] = validate_observation(config['observation'])
    binding['weather'] = weather.validate(config['weather'])
    if 'barriers' in config:
        binding['barriers']=config['barriers']
    for role in ROLES:
        version = config['selected'][role]
        entry = service.parameter_set(version)
        fixed = config['versions'][version]
        if entry.identity != fixed['identity']:
            raise ValueError(f'{role} 安装内容变化')
        values = entry.validate(fixed['values'])
        changes = {k: v for k, v in values.items() if v != entry.values[k]}
        binding[role] = dict(identity=entry.identity, values=values, overrides=changes, rules=entry.rules)
    flags = binding['weather']['effects']
    if flags['algorithm'] and not binding['planning']['identity'].get('frozen'):
        raise ValueError('仅已核验的冻结 P1 支持环境输入')
    if flags['perception'] and binding['observation']['mode']=='truth':
        raise ValueError('全局真值调试不支持天气裁剪，请切换到理想或模拟感知')
    return binding


def sdk_receipt(state, manifest, name, role):
    binding = manifest.get('binding')
    record = verify(state/'modules', name)
    if record != manifest['version' if role == 'planning' else 'control'] or record['kind'] != role:
        raise ValueError(f'协调器选中的 {role} 模块与发车版本不一致')
    if not binding:
        return
    actual = identity(record)
    if binding[role]['identity'] != actual:
        raise ValueError(f'{role} 实际安装与固定成员不一致')
    receipt = dict(token=manifest['request_id'], role=role, identity=actual,
                   scheme_id=manifest['scheme_id'], manifest_digest=digest(manifest))
    path = state/'sessions'/manifest['request_id']/(role+'-reset.json')
    with path.open('x') as out:
        json.dump(receipt, out)


def check_receipts(job):
    evidence = {}
    for role in ROLES:
        receipt = json.loads((job.directory/(role+'-reset.json')).read_bytes())
        if not isinstance(receipt, dict):
            raise ValueError(f'{role} 重置回执格式错误')
        if receipt != dict(token=job.token, role=role, identity=job.manifest['binding'][role]['identity'],
                           scheme_id=job.manifest['scheme_id'], manifest_digest=digest(job.manifest)):
            def version(entry):
                return entry.get('version', '缺失') if isinstance(entry, dict) else '未知'
            expected = job.manifest['binding'][role]['identity']
            actual = receipt.get('identity')
            raise ValueError(f"{role} 重置回执与当前会话或固定成员不一致，"
                             f"选定 {version(expected)}，回执 {version(actual)}")
        evidence[role] = receipt
    return evidence


def check_prepared(service, job):
    manifest = job.manifest
    binding = manifest['binding']
    if manifest.get('baseline_id'):
        from rerun import checked
        from native_scene import loaded_inputs
        rerun = manifest['rerun']
        _, snapshot, expected, plan = checked(service,dict(baseline_id=manifest['baseline_id'],
                                                          changes=rerun['changes'],checked_digest=rerun['checked_digest']))
        frozen=dict(snapshot,scene_digest=manifest['snapshot']['scene_digest'],
                    native_scene_digest=snapshot['scene_digest'])
        if (digest([expected,plan,frozen]) != digest([binding,rerun,manifest['snapshot']])
                or digest(json.loads(Path(job.path).with_suffix('.t100.json').read_bytes()))!=digest(manifest)
                or loaded_inputs(Path(job.path))!=manifest['loaded_inputs']):
            raise ValueError('重跑配置或原生依赖已改变')
        return
    if manifest.get('campaign'):
        from batch_runtime import override
        expected = override(service, manifest['campaign'])
    else:
        expected = bind(service, binding['scene_id'], binding['revision'])
    if expected != binding:
        raise ValueError('主车配置已变化，请重新准备')
    if digest(json.loads(Path(job.path).with_suffix('.t100.json').read_bytes())) != digest(manifest):
        raise ValueError('准备清单已变化，请重新准备')
    from editor_scenes import EditorScenes
    scenes = EditorScenes(service.scenes.userdata, job.directory/'inputs')
    scene = scenes.capture(binding['scene_id'])
    snapshot=manifest['snapshot']
    if scene.digest != snapshot.get('native_scene_digest',snapshot['scene_digest']):
        raise ValueError('场景内容已变化，请重新准备')
    if 'native_scene_digest' in snapshot:
        archive=service.scenes if manifest['record'] else scenes
        frozen=archive.restore(snapshot['scene_digest'])
        original=dict(snapshot,scene_digest=scene.digest)
        del original['native_scene_digest']
        if digest(frozen.configuration)!=digest(dict(schema=2,snapshot=original,binding=binding)):
            raise ValueError('已冻结的原生场景与 S 配置不一致')
    from site_map import SiteMap
    site = SiteMap.for_scene(service.state, scene.map_path) if manifest['snapshot'].get('map_kind') == 'business' else None
    if hasattr(service,'map_store'):
        from representative_cases import active_row, frozen_business
        current=frozen_business(service.map_store,binding['scene_id'],site or service.city,
                                snapshot.get('scene_objects', []),active_row(manifest))
        if current.get('business_sha256')!=manifest['snapshot'].get('business_sha256'):
            raise ValueError('场景业务配置已变化，请重新准备')
    for key, value in service.resources(site).items():
        if manifest['snapshot'].get(key) != value:
            raise ValueError(f'{key} 已变化，请重新准备')
