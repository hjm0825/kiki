"""Actual S editor clicks for two verified versions and the isolated single-ego profile."""
from contextlib import closing
import json
import sqlite3

from P2.tests.native_review import q, button
from ego_config import encode, scene_key
from release_store import digest_file, FROZEN

from .author import type_value
from .contract import ensure, token
from .dual_scene import DualEditor, FIRST, SECOND, MISSING, isolate_planning, private
from .dual_scene import NAME as DUAL
from .editor_binding import PAIR
from .engineering_release import CAPPED, DEFAULT, NAME, PACKAGE, SPEED, VERSION, digest
from .inspect_dual_modules import EGO, READY, RECOVERY, select, verify_copy_geometry, acknowledge_save
from .inspect_modules import (
    BASE, CONTROL, PLANNING, ROW, STATUS, VALUE, dismiss, library, native_button,
)
from .verify import append, close_dialog, ego_form, native_scene, open_scene, picture


OLD = 'P1.0.0'
CTRL = 'C1.0.0'
LOG = 'engineering-modules.jsonl'
FUTURE = '[data-module="'+NAME+'"]'
SPEED_INPUT = '.t100-parameters [data-key="'+SPEED+'"] select'
P1_KEY = 'route_planner_node/route_planner.d_line'
LIBRARY = q('.module-management .t100-settings:not([aria-busy])')


def read(service, scene, ego, stage):
    reply = service.scene_config(dict(scene_id=scene,ego=ego))
    with closing(sqlite3.connect(service.egos.path.as_uri()+'?mode=ro',uri=True)) as db:
        row = db.execute('SELECT rev,value FROM configs WHERE k=?',(scene_key(scene,ego),)).fetchone()
    config = reply['config']
    ensure(row == (reply['revision'],encode(config)), '界面回执与主车持久配置不一致')
    append(service.state,LOG,dict(stage=stage,scene_id=scene,ego=ego,revision=reply['revision'],
           selected=config['selected'],blockers=reply['blockers'],config_sha256=digest(config),
           versions_sha256={k:digest(v) for k,v in config['versions'].items()}))
    return reply


def version_value(reply, version, key):
    return reply['config']['versions'][version]['values'][key]


def open_library(w):
    for key,kind in [('3','mousedown'),('3.3','mouseup')]:
        item = q('[data-menu-key="'+key+'"]')
        w.wait('!!'+item)
        w.js(item+'.dispatchEvent(new MouseEvent('+json.dumps(kind)+',{bubbles:true}))')
    w.wait('!!'+LIBRARY+' && !!'+q('#product-engineering-scan'))


def step(w, selector, value):
    """No assignment to the select. Require a real transition and use native key events."""
    node = q(selector)
    original = w.js('(()=>{const n='+node+';n.scrollIntoView({block:"center"});n.focus();'
                    'return {index:n.selectedIndex,values:[...n.options].map(o=>o.value),'
                    'focused:n===document.activeElement}})()')
    values = original['values']
    ensure(original['focused'] and values.count(value)==1 and original['index'] >= 0,
           '版本下拉框焦点或版本不唯一 · '+value)
    delta = values.index(value)-original['index']
    ensure(abs(delta)==1, '没有实际换版或出现额外选项')
    key, code = ('ArrowDown',40) if delta>0 else ('ArrowUp',38)
    for action in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent',type=action,key=key,code=key,windowsVirtualKeyCode=code)
    append(w.work,LOG,dict(stage='native-key',selector=selector,before=original,target=value,key=key))


def inspect_import(w, service, *, edit_defaults):
    open_library(w)
    previous = service.module_config(dict(action='list'))
    ensure([x['version'] for x in previous['versions'] if x['role']=='planning']==[OLD],
           '本工作台没有单一原规划版本')
    w.click(q('#product-engineering-scan'))
    item = q('[data-package="'+NAME+'"]')
    w.wait('!!'+LIBRARY+' && !!'+item)
    store = service.engineering
    ensure(not store.root.exists() and store.offer, '扫描已提前安装')
    receipt = service.get('/api/p2/module-candidate',{'token':[store.offer[0]]})
    ensure(receipt['sha256'] == digest_file(store.build.folder/PACKAGE)
           and receipt['identity']['version'] == VERSION and receipt['identity']['engineering'] is True,
           '工作台候选与真实工程包不一致')
    w.click(item)
    w.wait('!!'+LIBRARY+' && !!'+q(FUTURE))
    entry = service.module_config(dict(action='describe',version=VERSION))
    ensure(entry['identity']==receipt['identity'] and set(entry['plugins'])=={'behavior','path','speed'}
           and entry['values'][SPEED] == DEFAULT and
           digest_file(store.root/'p2_sim')==digest_file(store.build.binary)==entry['identity']['build_sha256'],
           '安装后构建、参数或插件不一致')
    w.click(button(FUTURE,'版本详情'))
    text = w.wait(q('.t100-parameters pre')+'?.textContent')
    ensure(all(str(entry['identity'][k]) in text for k in
               ('build_sha256','source_sha256','protocol_sha256','parameter_sha256','registration'))
           and '未发布' in text and DEFAULT in text, '详情没有完整显示工程构建、协议或组合')
    picture(w,'version-import',receipt=receipt)
    dismiss(w)
    w.click(q('#t100-compare-versions'))
    comparison = w.wait(q('.t100-parameters pre')+'?.textContent')
    diff = service.module_config(dict(action='compare',source=OLD,version=VERSION))
    ensure(SPEED in diff['added'] and P1_KEY in diff['removed'] and diff['compatible']==[]
           and all(k in comparison for k in (P1_KEY,SPEED,DEFAULT,'可继承 0','目标插件')),
           '版本比较、插件或兼容继承依据不完整')
    picture(w,'version-comparison',counts={k:len(v) for k,v in diff.items()})
    dismiss(w)
    after = service.module_config(dict(action='list'))
    ensure(after['revision']==previous['revision'] and after['config']==previous['config'],
           '导入或版本对比改变了既有默认值')
    if edit_defaults:
        w.click(button(FUTURE,'参数管理'))
        w.wait(q(SPEED_INPUT)+'?.value==='+json.dumps(DEFAULT))
        step(w,SPEED_INPUT,CAPPED)
        w.wait(q(SPEED_INPUT)+'.value==='+json.dumps(CAPPED))
        picture(w,'version-default-changed')
        w.click(q('#t100-accept'))
        w.wait('!'+q('.t100-parameters')+' && !!'+LIBRARY)
        pending = service.module_config(dict(action='list'))
        ensure(pending['config']['selected']==previous['config']['selected'] and
               version_value(pending,VERSION,SPEED)==CAPPED, '修改默认参数改变了默认版本')
        w.click(button(FUTURE,'设为默认'))
        w.wait('!!'+LIBRARY+' && '+button(FUTURE,'设为默认')+'.disabled')
        w.click(button('[data-module="'+MISSING+'"]','参数管理'))
        selector = '.t100-parameters [data-key="'+P1_KEY+'"] input'
        w.wait('!!'+q(selector))
        before = float(w.js(q(selector)+'.value'))
        type_value(w,selector,str(before+.125))
        w.click(q('#t100-accept'))
        w.wait('!'+q('.t100-parameters')+' && !!'+LIBRARY)
        result = service.module_config(dict(action='list'))
        ensure(result['config']['selected']==PAIR and version_value(result,VERSION,SPEED)==CAPPED and
               version_value(result,OLD,P1_KEY)==before+.125 and
               result['config']['versions'].get(CTRL)==previous['config']['versions'].get(CTRL),
               '类别默认、版本参数或控制选择越界')
        append(w.work,LOG,dict(stage='defaults',selection=PAIR,previous=before,current=before+.125,
                               version=OLD,key=P1_KEY,settings=digest(result['config'])))
        picture(w,'version-library-default')
    close_dialog(w)


def change(w, target, stage, *, confirm=True, missing=False, previous=False):
    before = w.js(q(PLANNING)+'.value')
    step(w,PLANNING,target)
    if not previous or missing:
        header = w.wait(q('.t100-parameters h3')+'?.textContent')
        text = w.js(q('.t100-parameters pre')+'.textContent')
        ensure(header == '换版 · '+before+' → '+target and SPEED in text and P1_KEY in text and
               '可继承 0' in text and ('原包缺失' in text) is missing and
               not w.js('!!'+q('.t100-parameters input[type=checkbox]')), '换版差异或继承资格不符')
        picture(w,stage,source=before,target=target,confirmed=confirm,missing=missing)
        w.click(button('.t100-parameters','确定' if confirm else '取消'))
        w.wait('!'+q('.t100-parameters'))
    w.wait('!!'+READY+' && '+q(PLANNING)+'.value==='+json.dumps(target if confirm else before))


def remove_private_p2(service):
    store = service.engineering
    root = service.state
    ensure(root.name.startswith('p2-workbench-') and root.resolve(strict=True)==root and
           store.root==root/'modules'/NAME and not service.sessions and
           not getattr(service.catalog,'process',None) and not getattr(service.catalog,'bindings',{}),
           '只能隔离工作台内尚未运行的工程安装')
    prior = store.read(installed=True)
    store.root.rename(root/'editor-original-P2')
    ensure(not store.root.exists() and digest_file(root/'editor-original-P2'/PACKAGE)==prior['package_sha256'],
           '私有缺包条件未成立')
    return prior


def restore(w, service, registration, saved):
    version = saved['config']['selected']['planning']
    w.click(q('#product-recover-planning'))
    w.wait('!!'+q(RECOVERY+'[open]'))
    original = json.loads(w.js(q(RECOVERY+' details pre')+'.textContent'))
    ensure(original == saved['config']['versions'][version], '原包身份或参数不可回看')
    w.click(q('#product-recovery-check'))
    w.wait(q(RECOVERY)+'?.dataset.restored==="false"')
    w.click(q('#product-recovery-scan'))
    button_selector = q(RECOVERY+' [data-recover-package="'+registration+'"]')
    w.wait('!!'+button_selector+' && !'+q(RECOVERY)+'.hasAttribute("aria-busy")',90)
    root = service.modules.store
    sha = (digest_file(service.engineering.build.folder/PACKAGE) if version==VERSION
           else FROZEN[registration]['archive'])
    ensure(not (root/registration).exists() and sha in w.js(q(RECOVERY)+'.textContent'),
           '未显示正确候选或已提前导入')
    picture(w,'version-missing-scan-'+version,package_sha256=sha)
    w.click(button_selector)
    w.wait(q(RECOVERY)+'?.dataset.restored==="true" && !'+q(RECOVERY)+'.hasAttribute("aria-busy")',90)
    picture(w,'version-recovered-'+version,package_sha256=sha)
    dismiss(w)
    ensure(w.js(q(PLANNING)+'.value')==version and not w.js('!!'+q('#product-recover-planning')),
           '重导后错误地更换了版本或仍缺包')


def run(w, service, *, reloaded=False):
    ensure(isinstance(service,DualEditor) and private(service)==w.work and service.engineering,
           '需要有可验证工程包的双车编辑器，禁止发车')
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    w.click(q('#shortcut-scenario-edit'))
    w.wait('!'+q('#t100-project-recordings'))
    scene = open_scene(w,DUAL)
    ensure(scene==service.dual_scene and w.js('window.t100Product.vehicles()')==[FIRST,SECOND],
           '没有进入真实双主车场景')
    original_scheme = service.modules.selected()
    library(w)
    ego_form(w)
    select(w,PLANNING,OLD)
    select(w,CONTROL,CTRL)
    if reloaded:
        from . import inspect_reloaded
        original_state = inspect_reloaded.edit(w,service,scene)
    native_button(w,'保存')
    first = read(service,scene,FIRST,'before-import')
    if reloaded:
        inspect_reloaded.fixed(first,original_state)
    ensure(not first['blockers'] and not service.scene_config(dict(scene_id=scene,ego=SECOND))['revision'],
           '另一主车已提前固定')
    close_dialog(w)
    inspect_import(w,service,edit_defaults=True)
    ensure(read(service,scene,FIRST,'after-import')['config']==first['config'],
           '修改版本默认值污染原场景')
    ego_form(w)
    select(w,EGO,SECOND)
    current = read(service,scene,SECOND,'new-ego')
    ensure(current['config']['selected']==PAIR and not current['blockers']
           and version_value(current,VERSION,SPEED)==CAPPED
           and version_value(current,CTRL,BASE)==.5, '新增主车未继承本类别默认值')
    w.click(q('#t100-params-planning'))
    w.wait(q(SPEED_INPUT)+'?.value==='+json.dumps(CAPPED))
    step(w,SPEED_INPUT,DEFAULT)
    w.click(q('#t100-accept'))
    w.wait('!'+q('.t100-parameters')+' && !!'+READY)
    native_button(w,'保存')
    second = read(service,scene,SECOND,'new-ego-custom')
    ensure(version_value(second,VERSION,SPEED)==DEFAULT, '本车改动未单独保存')
    change(w,OLD,'version-cancel',confirm=False)
    ensure(read(service,scene,SECOND,'cancel')==second,'取消换版改变了已保存配置')
    change(w,OLD,'version-accepted')
    native_button(w,'保存')
    old = read(service,scene,SECOND,'old-on-second')
    ensure(version_value(old,OLD,P1_KEY)!=version_value(first,OLD,P1_KEY)
           and old['config']['versions'][CTRL]==second['config']['versions'][CTRL],
           '首次切换未使用目标默认值或更换了控制')
    change(w,VERSION,'version-return',previous=True)
    native_button(w,'保存')
    again = read(service,scene,SECOND,'back-to-p2')
    ensure(again['config']['versions'][VERSION]==second['config']['versions'][VERSION]
           and again['config']['versions'][OLD]==old['config']['versions'][OLD]
           and read(service,scene,FIRST,'kept-first')['config']==first['config'],
           '切回版本未恢复本车独立参数')
    picture(w,'version-switched-back',second_sha=digest(again['config']))
    close_dialog(w)

    w.call('Emulation.setDeviceMetricsOverride',width=1366,height=800,deviceScaleFactor=1,mobile=False)
    isolate_planning(service)
    if reloaded:
        inspect_reloaded.missing(w,service)
    else:
        ego_form(w)
    missing = read(service,scene,FIRST,'missing-p1')
    ensure(set(missing['blockers'])=={'planning'} and missing['config']==first['config'] and
           read(service,scene,SECOND,'unaffected-second')==again,
           '缺包改变其他主车或设置')
    change(w,VERSION,'version-missing-choice',missing=True)
    ensure(read(service,scene,FIRST,'before-variant')==missing, '候选预览提前保存')
    w.click(q('#product-copy-version'))
    w.wait('!!'+q('#product-variant-name'))
    picture(w,'version-save-as')
    w.click(q('#product-variant-save'))
    result = w.wait('(()=>{const b='+q('#product-variant-save')+';if(!b)return null;'
                    'const d=b.closest("dialog");return b.disabled&&!d.querySelector("#t100-dismiss").disabled'
                    '?{id:d.dataset.copied,status:d.querySelector("output").textContent}:null})()',90)
    ensure(result.get('id'),'另存场景未完成 · '+str(result))
    new = int(result['id'])
    copied = read(service,new,FIRST,'copied-primary')
    ensure(new!=scene and copied['config']['selected']==PAIR and not copied['blockers']
           and version_value(copied,VERSION,SPEED)==CAPPED
           and copied['config']['versions'][CTRL]==first['config']['versions'][CTRL]
           and read(service,new,SECOND,'copied-secondary')['config']==again['config']
           and read(service,scene,FIRST,'retained-source')==missing,'另存配置未隔离')
    picture(w,'version-copy-confirmed',source=scene,scene_id=new,dimensions=verify_copy_geometry(service,new))
    dismiss(w)
    acknowledge_save(w,'version-copy-notice')
    if w.js('!!'+q('#t100-ego-config')):
        close_dialog(w)
    def pristine():
        ensure(read(service,scene,FIRST,'before-open')==missing, '源配置有变')
    open_scene(w,'路口转弯',saved_profile=pristine)
    ensure(open_scene(w,DUAL,saved_profile=pristine)==scene,'未重新打开原双车场景')
    ego_form(w)
    restore(w,service,MISSING,first)
    ensure(read(service,scene,FIRST,'restored')['config']==first['config'] and
           read(service,scene,SECOND,'unchanged-secondary')==again and
           read(service,new,FIRST,'unchanged-copy')==copied and
           service.modules.selected()==original_scheme and not service.sessions,
           '导入改动了旧配置或调度')
    close_dialog(w)
    observed = dict(scene_id=scene,copy_id=new,package_sha256=digest_file(service.engineering.build.folder/PACKAGE),
                    primary=digest(first['config']),secondary=digest(again['config']),copy=digest(copied['config']))
    if reloaded:
        observed['independent_readback'] = inspect_reloaded.complete(
            w,service,scene,new,first,again,copied,original_state,original_scheme)
    return observed


def original(catalog, ident, expected, *, start_id, record):
    from native_scene import loaded_inputs
    from .module_evidence import loaded
    base = catalog.bindings[ident]
    run = catalog.get(ident)
    m = run.manifest
    state = base.state
    meta = base.freeze
    case, = meta['cases']
    profile = expected['module_profile']
    source, = (state/'sessions'/ident/'input/scene').glob('*.sim')
    actual = state/'sessions'/ident/'data/scenario/scene'/source.name
    ensure(not meta['acceptance'] and meta['interactive'] and
           digest(m['condition'])==digest(case) and case['layer']=='新增' and
           digest(case['module_profile'])==digest(profile) and
           case['supplement']=='S-module-v1-'+digest(profile) and
           m['loaded_inputs']==loaded_inputs(actual) and
           digest_file(source)==m['snapshot']['native_scene_digest'] and
           profile['source_scene_sha256']!=digest_file(source) and
           profile['bundle_id']==case['bundle_id']==m['snapshot']['bundle_id'] and
           profile['planner_sha256']==m['version']['build_sha256'] and
           profile['sources_sha256']==m['version']['source_sha256'] and
           profile['interfaces_sha256']==meta['versions']['interfaces_sha256'],
           '工程场景、位置、主车配置或已安装版本不匹配')
    evidence = loaded(catalog,ident)
    receipt = evidence['proof']['module_receipt']
    ensure(receipt['request_id'] == start_id and receipt['run_id'] == ident and
           receipt['campaign'] == state.name and receipt['profile_sha256'] == digest(profile) and
           receipt['record_sha256'] == digest(record) and receipt['package_sha256'] == record['package_sha256']
           and receipt['origin_sha256'] == digest(meta['module_origin']) and
           receipt['case_sha256'] == case['case_sha256'],
           '启动请求号、工程包或原生配置不属于本次工作台')
    members = evidence['members']
    control = members['control']
    actual_id = control['identity']
    params = actual_id['effective_parameters']
    expected_edit = dict(profile_sha256=digest(profile), parameters_sha256=digest(profile['parameters']))
    ensure(actual_id['frozen'] is True and actual_id['version']==CTRL and
           actual_id['build_sha256']==profile['control_sha256'] and
           actual_id['parameter_sha256']==profile['parameter_sha256'] and
           actual_id['engineering_edit']==expected_edit and params['lookahead_base']==.6 and
           encode(params)==encode(profile['parameters']) and len(params)==7 and
           digest(actual_id)==digest(m['binding']['control']['identity']),
           'C1 原包、七项实装或编辑配置回执不符')
    trace = evidence['proof']['tracker_readback']
    count, executed = trace['frames'], trace['tracker_frames']
    ensure(count==m['frame_count']==evidence['frames'] and
           trace['parameters_sha256']==expected_edit['parameters_sha256'],
           '逐帧实装参数或总帧数与归档不一致')
    return dict(run_id=ident,state=str(state),frames=count,tracker_frames=executed,profile=profile,
                engineering_edit=expected_edit,module_receipt=receipt,tracker_readback=trace,
                input_digest=evidence['proof']['input_digest'],resets=evidence['proof']['resets'],
                sdk=evidence['proof']['service'],
                native_scene_sha256=digest_file(source), outcome=run.outcome)


def saved_single_copy(w, service, source, base):
    """Use explicit Save As before Play. Never confirm a native auto-save over the source."""
    from .editor_binding import saved_scene
    state = "document.querySelector('#app').__vue_app__.config.globalProperties.$store.state.scenario"
    original = saved_scene(service.egos,source)
    target = '单车实装副本'
    ensure(original['name']=='横车穿行' and list(original['groups'])==[FIRST]
           and w.js('Number('+state+'.currentScenario.id)')==source
           and not w.js(state+'.scenarioList.some(x=>x.name==='+json.dumps(target)+')'),
           '单车另存的场景身份不唯一')
    for kind in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent',type=kind,key='S',code='KeyS',modifiers=10,windowsVirtualKeyCode=83)
    field = '.save-as input[maxlength="50"]'
    w.wait(q(field)+'?.value==='+json.dumps(original['name']))
    type_value(w,field,target)
    picture(w,'editor-explicit-save-as',source=source)
    w.click(q('.save-as .dialog-ok'))
    w.wait('!'+q('.save-as')+' && '+state+'.currentScenario?.name==='+json.dumps(target),90)
    acknowledge_save(w,'editor-copy-confirm')
    copy = w.js('Number('+state+'.currentScenario.id)')
    saved = saved_scene(service.egos,copy)
    inherited = read(service,copy,FIRST,'editor-inherited')
    ensure(copy!=source and saved['map']==original['map'] and saved['name']==target
           and saved['groups']==original['groups'] and
           inherited['config']==base['config'] and inherited['revision']==1 and
           saved_scene(service.egos,source)==original and read(service,source,FIRST,'retained-original')==base
           and not w.js(state+'.isDirty'), '单车另存后来源、配置或新场景不符')
    append(w.work,LOG,dict(stage='single-copy',source=source,scene_id=copy,
                            source_sha256=original['sha256'],copy_sha256=saved['sha256']))

    def pristine(phase):
        ensure(saved_scene(service.egos,source)==original and saved_scene(service.egos,copy)==saved
               and read(service,source,FIRST,phase)==base,'单车工程操作改写了来源或场景文件')
    def check_copy():
        pristine('editor-before-reopen')
        ensure(read(service,copy,FIRST,'copy-before-reopen')==inherited, '重新打开前副本配置已变化')

    parser = 'window.t100Native.editor.wrapper.simuScene.sceneParser'
    parsed = w.js('Number('+parser+'.sceneID)')
    append(w.work,LOG,dict(stage='parser-after-save',source=source,copy=copy,parser=parsed))
    open_scene(w,'路口转弯',saved_profile=check_copy)
    ensure(open_scene(w,target,saved_profile=check_copy)==copy,'未重新打开单车副本')
    check_copy()
    ensure(w.js('Number('+parser+'.sceneID)') == copy and
           w.js('window.t100Product.vehicles()') == [FIRST],'原生解析器未绑定单车副本')
    dirty = w.js('!!'+state+'.isDirty')
    picture(w,'editor-copy-reopened',source=source,copy=copy,parser=copy,dirty=dirty)
    ensure(not dirty,'另存的新副本重新打开后仍提示待保存')
    return copy, inherited, pristine


def drive(w,service,slot):
    """A single dispatch. Failures before or after start are never retried."""
    from p2_product import cases
    from .exercise import FOLLOW
    catalog = service.catalog
    ensure(slot==1 and service.engineering and not catalog.preflight and not catalog.bindings and
           not catalog.process and {'check','start'}<=set(service.actions.supported),
           '仅支持新的单车工程编辑器和位置 1')
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    scene = native_scene(w)
    library(w)
    ego_form(w)
    select(w,PLANNING,OLD)
    select(w,CONTROL,CTRL)
    native_button(w,'保存')
    base = read(service,scene,FIRST,'editor-original')
    ensure(not base['blockers'] and version_value(base,CTRL,BASE)==.5,'原场景主车配置不完整')
    close_dialog(w)
    scene,base,pristine = saved_single_copy(w,service,scene,base)
    inspect_import(w,service,edit_defaults=False)
    ego_form(w)
    change(w,VERSION,'editor-choose-p2')
    w.click(q('#t100-params-control'))
    w.wait(q(VALUE)+'?.value==="0.5"')
    type_value(w,VALUE,'0.6')
    w.wait(q(ROW)+'.classList.contains("difference")')
    picture(w,'editor-control-change')
    w.click(q('#t100-accept'))
    w.wait('!'+q('.t100-parameters')+' && !!'+READY)
    ensure(read(service,scene,FIRST,'editor-preview')==base, '预览越过保存边界')
    native_button(w,'保存')
    saved = read(service,scene,FIRST,'editor-saved')
    ensure(saved['config']['selected']==PAIR and version_value(saved,VERSION,SPEED)==DEFAULT
           and version_value(saved,CTRL,BASE)==.6 and not saved['blockers'], '更换版本或参数保存失败')
    close_dialog(w)
    ref = dict(scene_id=scene,revision=saved['revision'],config_sha256=digest(saved['config']))
    case = cases.compile_case(slot)
    before = service.verified_profile(ref,case)
    removed = remove_private_p2(service)
    missing = read(service,scene,FIRST,'editor-missing')
    ensure(missing['config']==saved['config'] and set(missing['blockers'])=={'planning'},
           '缺少工程包改变了已保存的主车设置')
    try:
        service.verified_profile(ref,case)
    except ValueError as exc:
        ensure('原包缺失' in str(exc),'未由规划缺包实际阻断')
        append(w.work,LOG,dict(stage='editor-missing-rejected',error=str(exc)))
    else:
        raise ValueError('缺少工程包仍可取得工程授权')
    ego_form(w)
    ensure(w.js(q('#product-bind-modules')+'.disabled'), '原包缺失仍可将配置用于工程任务')
    restore(w,service,NAME,saved)
    ensure(read(service,scene,FIRST,'editor-restored')==saved and service.verified_profile(ref,case)==before
           and service.engineering.read(installed=True)==removed,'原包、场景或编辑参数复核不一致')
    w.click(q('#product-bind-modules'))
    w.wait(STATUS+'?.textContent.includes("已选本车保存的算法") && !!'+READY)
    ensure(w.js('window.t100Engineering.read().ref')==ref and not catalog.process,
           '已选配置与保存的修订不一致或已经发车')
    picture(w,'editor-profile-selected',ref=ref)
    close_dialog(w)
    pristine('editor-source-before-play')
    state = "document.querySelector('#app').__vue_app__.config.globalProperties.$store.state.scenario"
    ensure(not w.js(state+'.isDirty') and w.js('Number('+state+'.currentScenario.id)')==scene,
           '进入播放前场景仍有未保存编辑，请另存副本')
    w.click(q('#shortcut-play'))
    w.wait('!!'+q('#product-config'),60)
    pristine('editor-source-after-play')
    w.click(q('#product-config'))
    w.wait(q('#product-mission select[name=choice]')+'?.options.length===1343')
    saved_option = q('#product-mission input[name=saved_algorithm]')
    w.wait('!!'+saved_option)
    ensure(not w.js(saved_option+'.checked'), '不应默认使用编辑配置')
    w.click(saved_option)
    check = button('#product-mission','发车检查')
    w.wait('!'+check+'.disabled && '+q('#product-mission .p2-description')+'?.textContent.includes("位置 1")')
    w.click(check)
    output = q('#product-mission footer output')
    w.wait('["applied","unknown","rejected"].includes('+output+'.dataset.status)',75)
    ensure(w.js(output+'.dataset.status')=='applied' and catalog.checked and not catalog.process,
           '发车检查未取得配置回执 · '+str(w.js(output+'.textContent')))
    expected = catalog.checked[2]
    ensure(digest(expected['module_profile'])==digest(before),'发车检查没有绑定实装配置')
    picture(w,'editor-profile-checked',module_profile=before)
    print('EDITED_CONTROLLER_CHECKED',slot,digest(before),flush=True)
    check_id = w.js(output+'.dataset.request')
    checked_ids = set(catalog.issued)
    ensure(token(check_id) and check_id in checked_ids, '发车检查没有对应的工作台请求号')
    from .inspect_storage import check_storage
    from p2_product.scenarios import S
    timing = check_storage(w.work,S/'runs')
    append(w.work,'editor-storage.jsonl',timing)
    print('EDITOR_STORAGE',timing['consecutive'],max(timing['sample_ns']),flush=True)
    ensure(timing['ready'],'原生点验前未取得连续一秒按 50 ms 同步写入的窗口，未发车')
    ensure(catalog.checked and set(catalog.issued)==checked_ids and not catalog.process,
           '检查后出现其他请求，停止点验')
    w.click(button('#product-mission','确认导航'))
    w.wait('!!'+FOLLOW+' && !'+q('#product-mission')+' && !!'+q('#t100-decision.p2'),130)
    ident = catalog.current_id
    ensure(token(ident) and list(catalog.bindings)==[ident], '非唯一的工程派发')
    # The dialog closes on live handoff. Match the sole new server-side
    # request to the desktop's exclusive Start log and then to both Resets.
    requests = catalog.issued - checked_ids
    ensure(len(requests)==1 and requests <= service.actions.issued, '确认导航后没有唯一的新请求')
    start_id, = requests
    ensure(token(start_id) and start_id != ident and
           (w.work/('dispatch-'+start_id+'.log')).is_file(), '发车请求缺少本次工作台的调度记录')
    append(w.work,LOG,dict(stage='editor-start',check_id=check_id,request_id=start_id,
                          run_id=ident,campaign=catalog.state.name))
    print('EDITED_CONTROLLER_LIVE',ident,catalog.state,flush=True)
    w.wait(q('#t100-decision')+'?.dataset.run==='+json.dumps(ident)+' && Number('+
           q('.native-viewports')+'?.dataset.time)>=3500',25)
    picture(w,'editor-controller-running',run_id=ident)
    catalog.monitor.join(300)
    ensure(not catalog.monitor.is_alive() and catalog.process.returncode==0 and not catalog.pending
           and list(catalog.bindings)==[ident], '归档不完整或存在额外派发')
    proof = original(catalog,ident,expected,start_id=start_id,record=removed)
    ensure(read(service,scene,FIRST,'editor-after-run')==saved,'工程运行回写了原编辑场景')
    pristine('editor-source-after-run')
    # Preserve independently checked parameter evidence even on a rejected tick.
    append(w.work,'edited-controller.jsonl',proof)
    trace = proof['tracker_readback']
    outcome = proof['outcome']
    ensure(trace['accepted_frames']==proof['frames'] and trace['first_rejected'] is None
           and proof['tracker_frames']>0 and outcome['arrived'] and not outcome['collision']
           and outcome['measured_stop'],
           f"未全帧接受、执行或无碰撞停稳到位 · {trace['first_rejected']} · {outcome}")
    print('EDITED_CONTROLLER_ARCHIVE',ident,proof['frames'],proof['tracker_frames'],flush=True)
