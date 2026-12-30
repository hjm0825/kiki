"""Checked single-ego module selection for S engineering runs. No archive or ROS imports."""
import hashlib
import json
import re

PREFIX = 'S-module-v1-'
HASHES = ('config_sha256', 'source_scene_sha256', 'case_sha256', 'bundle_id',
          'planner_sha256', 'sources_sha256', 'interfaces_sha256', 'control_sha256', 'parameter_sha256')
FIELDS = {'schema', 'ego', 'scene_id', 'revision', 'slot', 'speed', 'parameters', *HASHES}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError('主车配置 · '+reason)


def selected(supplement):
    return isinstance(supplement, str) and supplement.startswith(PREFIX)


def shape(profile):
    require(type(profile) is dict and set(profile) == FIELDS and
            all(type(profile[k]) is int and profile[k] > 0 for k in ('schema', 'scene_id', 'revision', 'slot'))
            and profile['schema'] == profile['slot'] == 1 and profile['ego'] == 'Ego_001'
            and profile['speed'] == 'envelope.v1' and all(isinstance(profile[k], str) and
            re.fullmatch('[0-9a-f]{64}', profile[k]) for k in HASHES),
            '配置来源、原场景、修订或算法组合不完整')
    values = profile['parameters']
    require(type(values) is dict and len(values) == 7 and values.get('lookahead_base') in (.5, .6)
            and all(type(n) is float and n > 0 for n in values.values()), '参数不在工程实装范围')
    return PREFIX+digest(profile)


def configure(case, supplement, profile):
    require(shape(profile) == supplement and case['slot'] == case['rep'] == 1 and case['supported'] is True
            and case['category'] == 'S01' and profile['bundle_id'] == case['bundle_id']
            and profile['case_sha256'] == digest(case) and not case.get('supplement'),
            '原登记条件、工程场地或参数发生变化')
    case.update(source='P2-engineering', layer='新增', supplement=supplement, module_profile=profile,
                display_id=case['display_id']+'-module-'+digest(profile)[:10], label='主车参数实装 · '+case['label'])


def tracker_config(profile):
    if profile is None:
        return None
    shape(profile)
    return dict(profile_sha256=digest(profile), parameters=profile['parameters'].copy())


def binding(profile, planner, control, interfaces):
    shape(profile)
    require(planner['frozen'] is False and planner['version'] == 'P2.0.0'
            and planner['registration'] == 'P2Product_Planning' and planner['role'] == 'planning'
            and planner['interface'] == 'p2-simulation-v3' and planner['candidate'] is True
            and profile['planner_sha256'] == planner['build_sha256']
            and profile['sources_sha256'] == planner['source_sha256']
            and profile['interfaces_sha256'] == interfaces and control['frozen'] is True
            and profile['control_sha256'] == control['build_sha256']
            and profile['parameter_sha256'] == control['parameter_sha256']
            and digest(profile['parameters']) == digest(control['effective_parameters'])
            and control['engineering_edit'] == dict(profile_sha256=digest(profile),
                                                     parameters_sha256=digest(profile['parameters'])),
            '工程实装与当前构建、原始控制包或保存值不同')


def parameter_id(control):
    """Keep package identity intact. Bind this run to the separate effective values and saved revision."""
    if 'engineering_edit' not in control:
        return control['parameter_sha256']
    edit = control['engineering_edit']
    require(set(edit) == {'profile_sha256', 'parameters_sha256'}
            and isinstance(edit['profile_sha256'], str) and re.fullmatch('[0-9a-f]{64}', edit['profile_sha256'])
            and edit['parameters_sha256'] == digest(control['effective_parameters']), '生效控制参数摘要无效')
    return digest(dict(package=control['parameter_sha256'], **edit))


def verified_control(case, versions, controller, baseline):
    """Check every frozen field even for a non-default selection, without consulting today's install."""
    if 'module_profile' not in case and not selected(case.get('supplement')):
        return digest(controller) == baseline
    try:
        profile = case['module_profile']
        require(case['supplement'] == shape(profile) and case['layer'] == '新增' and
                case['slot'] == case['rep'] == 1 and case['bundle_id'] == profile['bundle_id']
                and versions['control'] == controller and not case.get('operator_actions')
                and not case.get('destination'), '实装来源不符')
        binding(profile, versions['planning'], controller, versions['interfaces_sha256'])
        original = dict(controller)
        del original['engineering_edit']
        original['effective_parameters'] = dict(controller['effective_parameters'], lookahead_base=.5)
        return (digest(original) == baseline and versions['deployment']['controller']['parameters_sha256']
                == parameter_id(controller))
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def check_archive(case, freeze, baseline):
    """Selections are never admissible on a campaign, replay without binding, or mixed case batch."""
    from .cases import verify
    versions = freeze['versions']
    require(freeze.get('interactive') is True and freeze['acceptance'] is False and
            len(freeze['cases']) == 1 and freeze['cases'][0] == case
            and freeze['supplement'] == case['supplement'] and selected(case['supplement'])
            and digest(versions['sources']) == versions['planning']['source_sha256']
            and verified_control(case, versions, versions['control'], baseline),
            '不得跨候选、跨位置或复用其他配置的实装回执')
    verify(case)
