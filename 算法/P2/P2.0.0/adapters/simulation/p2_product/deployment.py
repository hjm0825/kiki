"""Private S binding of the actual planner, its plugins and the frozen C1 process."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from .scenarios import CONTROLLER, PLANNER, STEP, digest, vehicle

DEFAULT_SPEED = 'envelope.v1'
CAPPED_SPEED = 'envelope.capped.v1'
PLUGINS = {'behavior': ('p2.behavior/1', 'p2.motion.v1'),
           'path': ('p2.path/1', 'offset.v1'),
           'speed': ('p2.speed/1', DEFAULT_SPEED)}
TRACKS = frozenset((source, kind) for source in ('map', 'gp', 'ld', 'lp', 'c1')
                   for kind in ('health', 'business'))


def require(ok, reason):
    if not ok:
        raise ValueError('P2 deployment: '+reason)


def instance(token, pid):
    """Use the PID namespace visible to the two actual SDK peers and the planner."""
    require(type(pid) is int and pid > 1, 'invalid PID')
    raw = (Path('/proc')/str(pid)/'stat').read_bytes()
    fields = raw[raw.rindex(b')')+2:].split()
    require(raw.split(None,1)[0] == str(pid).encode() and fields[0] not in (b'Z', b'X')
            and fields[19].isdigit() and int(fields[19]) > 0, 'retired process')
    return f'{token}/{pid}/{int(fields[19])}'


def package(identity, registration, version, parameters):
    require(identity['registration'] == registration and identity['version'] == version
            and all(isinstance(s,str) and re.fullmatch('[0-9a-f]{64}',s)
                    for s in (identity['build_sha256'], parameters)), 'unverified package')
    return dict(registration=registration, version=version,
                build_sha256=identity['build_sha256'], parameters_sha256=parameters)


def selection(planning, control, experiment=None):
    require(control['frozen'] is True and control['role']=='control' and
            planning['role']=='planning' and planning['interface']=='p2-simulation-v3',
            'wrong adapter or unfrozen control')
    from .edited import parameter_id
    # The requested configuration is distinct from the values actually loaded by LP.
    settings = dict(step_ms=STEP, vehicle=vehicle(), plugins=PLUGINS,
                    interface=planning['interface'], schema=1)
    selection=dict(speed=DEFAULT_SPEED)
    if experiment is not None:
        from .speed_exercise import settings as speed_settings, PROFILES
        require('engineering_edit' not in control and planning.get('frozen') is False and
                isinstance(experiment,dict) and
                experiment.get('profile') in PROFILES and
                digest(experiment)==digest(speed_settings(experiment['profile'])),
                'speed profile is not an engineering registration')
        selection['speed']=experiment['speed']
        if 'resume_speed' in experiment:
            selection['resume_minimum_m']=experiment['resume_minimum_m']
        settings.update(plugins=dict(PLUGINS,speed=(PLUGINS['speed'][0],selection['speed'])),
                        speed_exercise=experiment)
    return dict(planner=package(planning, PLANNER, 'P2.0.0', digest(settings)),
                controller=package(control, 'C1_Control', 'C1.0.0', parameter_id(control)),
                **selection)


def check_setup(request, actual, planner_id):
    require(isinstance(actual,dict) and all(actual.get(k)==v for k,v in request.items())
            and actual.get('planner_instance')==planner_id and actual.get('control_adapter')==CONTROLLER,
            'deployment not acknowledged')
    transition='resume_minimum_m' in request
    extra={'resume_minimum_m','resume_speed'} if transition else set()
    require(set(actual)=={'planner','controller','speed','control_adapter','planner_instance','plugins'}|extra
            and request['speed'] in (DEFAULT_SPEED,CAPPED_SPEED) and
            (not transition or (request['speed']==DEFAULT_SPEED and
             type(actual['resume_minimum_m']) in (int,float) and actual['resume_minimum_m'] in (0.,80.))),
            'unexpected deployment fields')
    loaded=actual['plugins']
    require(loaded.keys()==PLUGINS.keys(), 'incomplete plugin registry')
    registry=dict(PLUGINS,speed=(PLUGINS['speed'][0],request['speed']))
    if transition:
        registry['resume_speed']=(PLUGINS['speed'][0],CAPPED_SPEED)
    for name,(api,plugin) in registry.items():
        item=actual[name] if name=='resume_speed' else loaded[name]
        params=item['parameters']
        require(set(item)=={'id','api','version','build_sha256','parameters','parameters_sha256'}
                and item['id']==plugin and item['api']==api and item['version']=='1'
                and item['build_sha256']==request['planner']['build_sha256']
                and isinstance(params,str) and isinstance(json.loads(params),dict)
                and hashlib.sha256(params.encode()).hexdigest()==item['parameters_sha256'],
                name+' identity or parameters')
    require(loaded['behavior']['parameters']==loaded['path']['parameters'], 'motion settings diverged')
    common=loaded['path']['parameters']
    if request['speed']==DEFAULT_SPEED:
        require(loaded['speed']['parameters']==common,'native speed settings diverged')
    if transition or request['speed']==CAPPED_SPEED:
        alternative=actual['resume_speed'] if transition else loaded['speed']
        base=json.loads(common)
        require(not {'cap_mps','domain','min_activation_remaining_m'} & base.keys(),
                'calibration in unmodified motion settings')
        params=dict(base,cap_mps=.6,domain='clear_straight')
        if request.get('resume_minimum_m'):
            params['min_activation_remaining_m']=request['resume_minimum_m']
        require(digest(json.loads(alternative['parameters']))==digest(params),
                'wrong speed cap or activation calibration')
    return actual


def verify_step(request, result, actual, controller, proof=None):
    """Cross-check the current reply before it can go to the controller."""
    now=request['now_ms']
    stamp=now*1_000_000
    permit=result['permission']
    raw=result['product']
    comp=raw.get('composition')
    feedback=raw.get('feedback')
    publish=bool(result.get('trajectory'))
    require(comp and comp.get('planner_instance')==actual['planner_instance']
            and comp.get('controller_instance')==controller==request.get('controller_instance')
            and comp.get('published') is publish, 'wrong process or publication')
    if now:
        require(controller, 'controller instance missing')
    plugins=actual['plugins']
    if proof is not None:
        require(proof.actual is actual,'proof for another installation')
        plugins=dict(plugins,speed=proof.step(request,result))
    else:
        require('resume_speed' not in actual and 'handover' not in comp and
                actual['speed']==DEFAULT_SPEED,'speed policy needs its own receipt chain')
    trace=comp.get('active')
    attempted=comp.get('attempt')
    trial=comp.get('trial')
    if trial:
        require(trial['trial'] is True and trial['stamp_ns']==stamp and
                trial['context']==permit['context'], 'trial context')
    if trace is not None:
        require(permit['move'] is True and trace==attempted and trace!=trial and trace['trial'] is False
                and trace['state'] in ('activated','continued') and trace['status']['ok'] is True
                and trace['stamp_ns']==stamp and trace['context']==permit['context']
                and trace['grant']==permit['grant'] and trace['vehicle']=='T100' and
                all(trace[k]==p['id'] for k,p in plugins.items()), 'active plugin trace')
    if not publish:
        return
    require(trace and permit['move'] is True and result['validation']['ok'] is True,
            'trajectory without current authorization')
    require(feedback and feedback['evaluated'] is True
            and feedback['evidence']['ok'] is True and feedback['health']['ok'] is True
            and feedback['business']['ok'] is True and feedback['context']==permit['context']
            and feedback['grant']==request['receipt']['grant'], 'unverified feedback')
    pairs=feedback['tracks']
    require(len(pairs)==len(TRACKS) and {(e['source'],e['track']) for e in pairs}==TRACKS
            and all(e['instance']==permit['context']['task'] and e['usable'] is True
                    and 0<=e['source_ns']<=stamp<e['deadline_ns'] for e in pairs),
            'missing, expired or mislabeled feedback')


    # Role equality alone is insufficient. Match source clocks and references
    # to the actual packets consumed in this cycle, including C1's prior grant.
    prior=request['receipt']
    h=prior['header']
    require(h['context']==permit['context'] and h['source']=='c1'
            and h['instance']==permit['context']['task'] and prior['accepted'] is True,
            'control reference')
    for e in pairs:
        role=e['source']
        require(type(e['sequence']) is int and e['sequence']>0 and
                bool(e['reference']), 'missing source reference')
        if role=='c1':
            require(e['sequence']==h['sequence'] and e['reference']==str(prior['grant'])
                    and e['source_ns']==h['stamp_ms']*1_000_000
                    and e['deadline_ns']==h['expires_ms']*1_000_000, 'controller trace')
        elif role in ('ld','lp'):
            src=raw[role]
            require(e['sequence']==trace['cycle'] and e['source_ns']==src['source_ns']==stamp
                    and e['deadline_ns']==src['deadline_ns' if role=='ld' else 'expires_ns'],
                    role+' trace')


def registered(r, token):
    instance_id=r.get('runtime_instance')
    require(isinstance(instance_id,str) and
            re.fullmatch(re.escape(token)+'/'+str(r['pid'])+'/[1-9][0-9]*',instance_id)
            and r['token']==token, 'unbound SDK instance')
    return instance_id


def read_archive(manifest, versions, reset, route):
    """Validate a closed recording without consulting today's /proc namespace."""
    from .speed_exercise import exercise
    exp=exercise(manifest.get('condition') or {})
    expected=selection(versions['planning'],versions['control'],exp)
    if exp:
        require(route['request'].get('private_lp')==dict(restart=False) and
                manifest['snapshot']['p2_product']['acceptance'] is False,
                'unbound engineering worker or acceptance flag')
    require(expected==versions['deployment']==manifest['deployment']==route['request']['deployment'],
            'configuration differs from freeze')
    ctx=manifest['p2_context']
    token=ctx['task']
    require(ctx['composition']==int(digest(expected)[:13],16), 'composition context')
    planner=route['reply']['deployment']['planner_instance']
    require(isinstance(planner,str) and re.fullmatch(re.escape(token)+'/[1-9][0-9]*/[1-9][0-9]*',planner)
            and int(planner.split('/')[1]) not in (1, reset['control']['pid'],reset['planning']['pid']),
            'planner instance not independent')
    registered(reset['planning'],token)
    controller_id=registered(reset['control'],token)
    return check_setup(expected,route['reply']['deployment'],planner),controller_id


def installed_identity(actual):
    """Per-frame projection of Reset, without duplicating full parameter JSON."""
    plugins={k:{field:item[field] for field in ('id','version','api','parameters_sha256')}
             for k,item in actual['plugins'].items()}
    out=dict(planner=actual['planner'],controller=actual['controller'],
             planner_instance=actual['planner_instance'],control_adapter=actual['control_adapter'],
             plugins=plugins)
    if 'resume_speed' in actual:
        out['resume_speed']={k:actual['resume_speed'][k] for k in plugins['speed']}
        out['resume_minimum_m']=actual['resume_minimum_m']
    return out
