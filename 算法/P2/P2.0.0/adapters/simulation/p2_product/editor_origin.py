"""Local S editor provenance for a single, non-acceptance engineering run.

The private desktop verifies the installed package against its actual bytes at
start. Archives retain the build record, saved configuration and native .sim.
Replay verifies their bindings without consulting a mutable editor or install.
This is a local trusted-process contract, not third-party package attestation.
"""
import base64
import hashlib
import json
import re
from xml.etree import ElementTree as ET

from .edited import digest, require, shape

MAX_SCENE = 512 * 1024
MAX_SOURCE = 2 * 1024 * 1024
PROTOCOL = 'S-native-modules-v1'


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(',', ':')).encode()


def token(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{32}', value)


def challenge(campaign, run_id, profile, case_sha256):
    require(isinstance(campaign, str) and re.fullmatch('p2-product-probe-[a-zA-Z0-9_-]{1,96}', campaign)
            and token(run_id) and re.fullmatch('[0-9a-f]{64}', case_sha256),
            '不是本机单场工程派发')
    return dict(protocol=PROTOCOL, campaign=campaign, run_id=run_id,
                profile_sha256=digest(profile), case_sha256=case_sha256)


def receipt(origin):
    return dict(**origin['challenge'], request_id=origin['request_id'],
                origin_sha256=digest(origin), record_sha256=digest(origin['record']),
                package_sha256=origin['record']['package_sha256'])


def _scene(text, expected):
    require(isinstance(text, str) and 0 < len(text) <= 4*((MAX_SCENE+2)//3),
            '缺少原生场景或场景过大')
    raw = base64.b64decode(text, validate=True)
    require(len(raw) <= MAX_SCENE and text == base64.b64encode(raw).decode('ascii') and
            hashlib.sha256(raw).hexdigest() == expected, '原生场景原件与保存时不一致')
    try:
        tree = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError('主车配置 · 原生场景损坏') from exc
    entries = tree.findall('planner/egolist/egoinfo')
    require(len(tree.findall('planner')) == len(tree.findall('planner/egolist')) == len(entries) == 1,
            '缺少唯一单主车来源')
    cars, routes, legacy = entries[0].findall('ego'), entries[0].findall('route'), tree.findall('planner/ego')
    require(len(cars) == len(routes) == 1 and routes[0].get('id') and len(legacy) <= 1 and
            all(car.get('name') == 'T100' and car.get('group') == 'Ego_001' for car in cars+legacy),
            '原生场景主车或路线不符')


def _installed(record, config, versions):
    from .deployment import PLUGINS, selection
    from .scenarios import STEP, vehicle
    require(set(record) == {'metadata','package_sha256'} and
            re.fullmatch('[0-9a-f]{64}', record['package_sha256']), '缺少已核验的工程包登记')
    meta = record['metadata']
    planner, control = versions['planning'], versions['control']
    selection_id = selection(planner, control)
    require(digest(versions['deployment']) == digest(selection_id),
            '工程启动组合、速度插件或生效参数不符')
    plan = dict(planner, legacy=False, engineering=True, launch_package='adapters/simulation/p2_product',
                launch_file='run_sdk.sh', parameter_sha256=selection_id['planner']['parameters_sha256'],
                protocol_sha256=versions['interfaces_sha256'])
    frozen = {k:v for k,v in control.items() if k not in {
        'effective_parameters','engineering_edit','control_yaml_sha256','tracker_core_sha256','vehicle_yaml_sha256'}}
    plugins = {k:dict(api=v[0], id=v[1]) for k,v in PLUGINS.items()}
    require(set(meta) == {'schema','kind','identity','control','adapter','plugins','vehicle','step_ms',
                          'sources','interfaces','logs','commands'} and
            set(meta['logs']) == {'configure.log','compile.log'} and
            all(re.fullmatch('[0-9a-f]{64}', v) for v in meta['logs'].values()) and
            type(meta['commands']) is list and len(meta['commands']) == 2 and
            all(type(cmd) is list and cmd and cmd[0]=='cmake' and all(type(x) is str for x in cmd)
                for cmd in meta['commands']) and
            type(meta['schema']) is int and meta['schema'] == 1 and
            meta['kind'] == 'p2-simulation-engineering' and meta['adapter'] == 'C1Product_Control' and
            digest(meta['identity']) == digest(plan) and digest(meta['control']) == digest(frozen) and
            digest(meta['sources']) == digest(versions['sources']) == planner['source_sha256'] and
            digest(meta['interfaces']) == versions['interfaces_sha256'] and
            digest(meta['plugins']) == digest(plugins) and digest(meta['vehicle']) == digest(vehicle()) and
            type(meta['step_ms']) is int and meta['step_ms'] == STEP, '工程包版本、源码、接口或参数来源不符')
    values = {'p2_product/'+k:v['id'] for k,v in plugins.items()}
    values['p2_product/step_ms'] = STEP
    values.update({'p2_product/vehicle.'+k:v for k,v in vehicle().items()})
    ctl = {'c1_control/'+k:v for k,v in control['effective_parameters'].items()}
    ctl['c1_control/use_sim_time'] = True
    require(config['selected'] == dict(planning='P2.0.0', control='C1.0.0') and
            digest(config['versions']['P2.0.0']) == digest(dict(identity=plan, values=values)) and
            digest(config['versions']['C1.0.0']) == digest(dict(identity=frozen, values=ctl)),
            '保存的具体版本、规划组合或 C1 七项参数与实装不一致')


def validate(origin, expected, case, versions):
    """Require an independently supplied challenge, not a caller's self-hash."""
    from .edited import verified_control
    from .receipt_audit import C1_DIGEST
    profile = case['module_profile']
    require(type(origin) is dict and set(origin) ==
            {'challenge','request_id','ref','config','scene_b64','record'} and
            len(encoded(origin)) <= MAX_SOURCE and origin['challenge'] == expected and
            token(origin['request_id']) and origin['request_id'] != expected['run_id'] and
            case['supplement'] == shape(profile) and case['case_sha256'] == expected['case_sha256'] and
            digest(profile) == expected['profile_sha256'] and
            verified_control(case, versions, versions['control'], C1_DIGEST),
            '本次工程请求、来源、候选或控制参数不匹配')
    ref = {k:profile[k] for k in ('scene_id','revision','config_sha256')}
    require(digest(origin['ref']) == digest(ref) and digest(origin['config']) == ref['config_sha256'],
            '原生配置修订或规范内容不符')
    _scene(origin['scene_b64'], profile['source_scene_sha256'])
    _installed(origin['record'], origin['config'], versions)
    return receipt(origin)


def verify(freeze, campaign, run_id, manifest):
    """SDK and readers both bind the receipt to the real run and Reset input."""
    require('module_origin' in freeze, '此录制缺少原生配置、场景或工作台交接原件，仅可回放，无法核实编辑来源')
    case = manifest['condition']
    require(freeze.get('interactive') is True and freeze['acceptance'] is False and
            freeze['cases'] == [case] and freeze['supplement'] == case['supplement'] and
            manifest['request_id'] == run_id and
            digest(manifest['deployment']) == digest(freeze['versions']['deployment']),
            '工作台来源与采集任务不符')
    expected = challenge(campaign, run_id, case['module_profile'], case['case_sha256'])
    result = validate(freeze['module_origin'], expected, case, freeze['versions'])
    require(digest(manifest.get('module_receipt')) == digest(result), '本次启动缺少一致的工作台回执')
    return result


def verify_reset(manifest, inputs):
    """An archive may append fields, but cannot retroactively add an editor grant to Reset."""
    # Each SDK member hashes the original .t100.json, not the expanded archive
    # manifest. Comparing just the keys present in that input misses omissions.
    fields = {'request_id', 'condition', 'module_receipt', 'deployment', 'p2_context',
              'binding', 'scheme_id', 'version', 'control', 'snapshot', 'loaded_inputs',
              'step_ms', 'record', 'recording'}
    require(type(inputs) is dict and fields <= inputs.keys() and fields <= manifest.keys() and
            type(inputs['module_receipt']) is dict and type(inputs['deployment']) is dict and
            inputs['request_id'] == inputs['module_receipt'].get('run_id') == manifest['run_id'] and
            inputs['module_receipt'].get('protocol') == PROTOCOL and
            digest({k:inputs[k] for k in fields}) == digest({k:manifest[k] for k in fields}),
            'SDK Reset 原件缺少本次工作台回执、实装组合或运行输入不一致')
