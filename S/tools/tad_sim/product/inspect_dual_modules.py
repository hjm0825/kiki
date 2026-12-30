"""Q17.1–17.3. Native editor interaction on an isolated pair of T100s, never a run."""
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import sqlite3
from xml.etree import ElementTree as ET

from P2.tests.native_review import q
from ego_config import encode, scene_key
from release_store import FROZEN, digest_file, identity

from .author import type_value
from .contract import ensure
from .dual_scene import DualEditor, FIRST, SECOND, NAME, MISSING, ROUTES, isolate_planning, package_hashes, private
from .editor_egos import groups
from .inspect_modules import BASE, CONTROL, PLANNING, ROW, STATUS, VALUE, dismiss, library, native_button
from .verify import append, close_dialog, ego_form, open_scene, picture


EGO = '#product-ego-select'
FORM = '#t100-ego-config'
READY = q(FORM+' .t100-settings:not([aria-busy])')
RECOVERY = 'dialog[data-module-recovery="planning"]'
PLAN, CTRL = 'P1.0.0','C1.0.0'
BOTH = dict(planning=PLAN,control=CTRL)
EVIDENCE = 'dual-modules.jsonl'


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def saved(service, ego, stage, value, *, missing=False):
    """Read the persisted row separately. A preview, draft or UI label is insufficient."""
    scene = service.dual_scene
    actual = service.scene_config(dict(scene_id=scene,ego=ego))
    with closing(sqlite3.connect(service.egos.path.as_uri()+'?mode=ro',uri=True)) as db:
        revision, raw = db.execute('SELECT rev,value FROM configs WHERE k=?',(scene_key(scene,ego),)).fetchone()
    config = actual['config']
    ensure(actual['revision'] == revision > 0 and raw == encode(config)
           and config['selected'] == BOTH and set(config['versions']) == {PLAN,CTRL},
           '显示配置与本车已保存的版本不符')
    versions = config['versions']
    for registration,version in ((MISSING,PLAN),('C1_Control',CTRL)):
        ensure(versions[version]['identity'] == identity(FROZEN[registration]['registration'])
               and versions[version]['values'], '版本身份或参数不完整')
    ensure(versions[CTRL]['values'][BASE] == value and
           set(actual['blockers']) == ({'planning'} if missing else set()), '参数或缺包状态不符')
    append(service.state,EVIDENCE,dict(stage=stage,scene_id=scene,ego=ego,revision=revision,
           selected=config['selected'],lookahead_m=value,blockers=actual['blockers'],
           config_sha256=digest(config),versions_sha256={k:digest(v) for k,v in versions.items()}))
    return actual


def changed(previous, current, value):
    expected = deepcopy(previous)
    expected['revision'] += 1
    expected['config']['versions'][CTRL]['values'][BASE] = value
    ensure(encode(expected) == encode(current),'本车保存越出单参数范围或修订不符')


def select(w, selector, target):
    """Use native key events on the focused select. The server receives the real change handler."""
    node = q(selector)
    w.wait('!!'+READY+' && !!'+node+' && !'+node+'.disabled')
    choice = w.js('(()=>{const s='+node+';s.scrollIntoView({block:"center"});s.focus();'
                  'return {from:s.selectedIndex,items:[...s.options].map(o=>o.value),'
                  'focus:s===document.activeElement}})()')
    values = choice['items']
    ensure(choice['focus'] and values.count(target) == 1,'原生下拉框或选项不唯一 · '+target)
    offset = values.index(target)-choice['from']
    ensure(abs(offset) <= 1,'测试配置出现其他候选，禁止自动换版')
    if offset:
        key, code = ('ArrowDown',40) if offset > 0 else ('ArrowUp',38)
        for kind in ('keyDown','keyUp'):
            w.call('Input.dispatchKeyEvent',type=kind,key=key,code=key,windowsVirtualKeyCode=code)
    w.wait('!!'+READY+' && !!'+node)
    append(w.work,EVIDENCE,dict(stage='select',selector=selector,requested=target,
           options=values,previous_index=choice['from'],key=key if offset else None,shown=w.js(node+'.value')))


def check_form(w, ego, missing=False):
    w.wait('!!'+READY+' && '+q(EGO)+'?.value==='+json.dumps(ego))
    ui = w.js("""(()=>{
        const root=document.querySelector('#t100-ego-config')
        return {groups:[...root.querySelector('#product-ego-select').options].map(o=>o.value),
          selected:Object.fromEntries(['planning','control'].map(k=>[k,root.querySelector('#t100-version-'+k).value])),
          disabled:['planning','control'].map(k=>root.querySelector('#t100-params-'+k).disabled),
          compatible:root.querySelectorAll('.compatible').length,
          recover:[...root.querySelectorAll('[id^=product-recover-]')].map(n=>n.id),
          warnings:[...root.querySelectorAll('.module-warning')].map(n=>n.textContent)}
    })()""")
    ensure(ui['groups'] == [FIRST,SECOND] and ui['selected'] == BOTH and
           ui['disabled'] == [missing,False] and ui['compatible'] == (1 if missing else 2) and
           ui['recover'] == (['product-recover-planning'] if missing else []) and
           len(ui['warnings']) == int(missing) and (not missing or PLAN in ui['warnings'][0]),
           '界面主车、固定版本、逐模块兼容性或缺包恢复范围错误 · '+str(ui))
    return ui


def details(w, ego):
    # Only one confirmed version of each kind is available. Do not invent
    # a second version to force a change event on a preselected default.
    for selector,role,label,registration in ((PLANNING,'planning','规划',MISSING),
                                             (CONTROL,'control','控制','C1_Control')):
        version = BOTH[role]
        select(w,selector,version)
        w.wait(q(selector)+'.value==='+json.dumps(version))
        w.click(q(selector)+'.closest(".module-row").nextElementSibling.querySelector("button")')
        info = w.wait(q('.t100-parameters pre')+'?.textContent')
        record = FROZEN[registration]['registration']
        ensure(w.js(q('.t100-parameters h3')+'.textContent') == label+' · '+version and
               all(record[key] in info for key in ('id','build_sha256','parameter_sha256','protocol_sha256')),
               '原生模块详情与原包不符')
        picture(w,'dual-'+ego+'-'+role,ego=ego,version=version,build=record['build_sha256'])
        dismiss(w)
    check_form(w,ego)


def parameters(w, ego, expected, new=None, *, scene_name=NAME):
    w.click(q('#t100-params-control'))
    w.wait('!!'+q(VALUE))
    header = w.js(q('.t100-parameters h3')+'.textContent')
    ensure(header == '当前场景主车参数 · '+scene_name+' · '+ego+' · 控制 · '+CTRL
           and float(w.js(q(VALUE)+'.value')) == expected
           and float(w.js(q(ROW+' span:nth-child(2)')+'.textContent')) == .5,
           '参数窗口的场景、主车、版本、默认值或编辑值错误')
    if new is None:
        if scene_name != NAME:
            picture(w,'dual-ordinary-read-'+ego,scene=scene_name,ego=ego,heading=header,lookahead_m=expected)
        dismiss(w)
        return
    type_value(w,VALUE,str(new))
    w.wait(q(ROW)+'.classList.contains("difference")')
    picture(w,'dual-'+ego+'-'+str(round(new*100)),heading=header,previous=expected,new=new)
    w.click(q('#t100-accept'))
    w.wait('!'+q('.t100-parameters')+' && '+STATUS+'?.textContent==="尚未保存"')


def preflight(w, service, missing):
    """Never click Confirm. The full check also rejects an unsupported multi-ego drive."""
    w.click(q('#t100-nav-goal'))
    status = q('.t100-check')
    message = w.wait(status+'?.textContent && !'+status+'.textContent.includes("正在核对") && '+
                     status+'.textContent')
    ensure('多主车场景仅支持编辑' in message and 'Ego_001' in message and
           w.js(q('#t100-confirm-goal')+'.disabled'),'双主车编辑须说明不可发车的原因')
    _, path, _ = service.scenes._row(service.dual_scene)
    goal = list(map(float,ET.parse(path).find('planner/egolist/egoinfo/route').get('end').split(',')[:2]))
    reply = service.browse('/api/v2/scenes',dict(scene_id=service.dual_scene,ego=FIRST,
                           action='check_navigation',goal_wgs84=goal))
    issues = reply['issues']
    causes = [x['target'] for x in issues if x['target'] in BOTH]
    ensure(reply['summary']['selected'] == BOTH and not reply.get('checked_digest') and
           causes == (['planning'] if missing else []) and
           any(x['target'] == 'scene' and 'T100 · Ego_001' in x['error'] for x in issues),
           '双车场景与规划缺包未能独立阻止发车')
    stage = 'dual-missing-check' if missing else 'dual-reimport-check'
    picture(w,stage,ui_message=message,backend_issues=issues)
    append(w.work,EVIDENCE,dict(stage=stage,ui_message=message,backend=reply))
    w.click(q('#t100-cancel-goal'))
    w.wait('!'+q('.t100-goal-panel'))


def recover(w, service, ego, original, *, install):
    w.click(q('#product-recover-planning'))
    w.wait('!!'+q(RECOVERY+'[open]'))
    heading = w.js(q(RECOVERY+' h3')+'.textContent')
    shown = json.loads(w.js(q(RECOVERY+' details pre')+'.textContent'))
    ensure(heading == '原版本复查 · '+NAME+' · '+ego+' · 规划 · '+PLAN
           and shown == original['config']['versions'][PLAN], '缺失版本的原参数或身份展示不完整')
    picture(w,'dual-missing-'+ego,heading=heading,parameters=len(shown['values']))
    ensure(w.js(q('#t100-dismiss')+'.textContent') == '暂不处理','缺少暂不处理入口')
    if install:
        w.click(q('#product-recovery-check'))
        w.wait(q(RECOVERY)+'?.dataset.restored==="false"')
        w.click(q('#product-recovery-scan'))
        target = q(RECOVERY+' [data-recover-package="'+MISSING+'"]')
        w.wait('!!'+target+' && !'+q(RECOVERY)+'.hasAttribute("aria-busy")',90)
        ensure(w.js('document.querySelectorAll("dialog[open] [data-recover-package]").length') == 1 and
               FROZEN[MISSING]['archive'] in w.js(q(RECOVERY)+'.textContent')
               and not (service.modules.store/MISSING).exists(),'候选范围或摘要不符，或扫描阶段提前安装')
        picture(w,'dual-scan',archive_sha256=FROZEN[MISSING]['archive'])
        w.click(target)
        w.wait(q(RECOVERY)+'?.dataset.restored==="true" && !'+q(RECOVERY)+'.hasAttribute("aria-busy")',75)
        ensure('请重新检查发车条件' in w.js(q(RECOVERY+' output')+'.textContent'),'缺少重新检查提示')
        picture(w,'dual-reimport',heading=heading)
    dismiss(w)
    check_form(w,ego,missing=not install)


def acknowledge_save(w, stage):
    # The native success dialog is a separate modal, above the scene editor.
    popup = '''[...document.querySelectorAll(".sim-message-box")].find(n=>
      n.offsetWidth && n.innerText.includes("场景保存成功"))'''
    w.wait('!!('+popup+')')
    button = '''[...(%s)?.querySelectorAll("button")||[]].find(n=>
      n.textContent.trim()==="确定" && n.offsetWidth)''' % popup
    w.wait('!!('+button+')')
    picture(w,stage,message=w.js('('+popup+').innerText'))
    w.click(button)
    w.wait('!('+popup+')')


def verify_copy_geometry(service, scene_id):
    import yaml
    from ego_geometry import expected
    from .editor_geometry import verify_geometry
    _, path, _ = service.scenes._row(scene_id)
    tree = ET.parse(path)
    ensure(set(groups(tree)) == set(ROUTES), '另存主车清单不一致')
    verify_geometry(tree,expected(yaml.safe_load(service.vehicle.read_text())))
    return {info.find('ego').get('group'):dict(info.find('dimensions').attrib)
            for info in tree.findall('planner/egolist/egoinfo')}


def ordinary_copy(w, service, opened, first, snapshot, storage):
    """Use the native Save As dialog once. Inspect both rows before opening the copy."""
    private(service)
    ego_form(w)
    select(w,EGO,SECOND)
    parameters(w,SECOND,.5,.65)
    native_button(w,'保存')
    second = saved(service,SECOND,'ordinary-source',.65)
    close_dialog(w)
    before, original = storage(), snapshot()
    target = '双车另存回读'
    state = "document.querySelector('#app').__vue_app__.config.globalProperties.$store.state.scenario"
    ensure(w.js('Number('+state+'.currentScenario.id)') == opened and
           not w.js(state+'.scenarioList.some(s=>s.name==='+json.dumps(target)+')'),
           '普通另存的来源或目标场景不唯一')
    # TAD 1.0.0 binds uppercase S with Ctrl to the native SaveAs mission.
    for kind in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent',type=kind,key='S',code='KeyS',modifiers=10,
               windowsVirtualKeyCode=83)
    field = '.save-as input[maxlength="50"]'
    w.wait(q(field)+'?.value==='+json.dumps(NAME))
    w.wait('!!'+q('.save-as .el-form-item.is-error')+'?.offsetWidth')
    picture(w,'dual-ordinary-duplicate',source_id=opened,
            validation=w.js('('+q('.save-as .el-form-item.is-error')+').innerText'))
    type_value(w,field,target)
    picture(w,'dual-ordinary-save-as',source_id=opened,target=target)
    w.click(q('.save-as .dialog-ok'))
    w.wait('!'+q('.save-as')+' && '+state+'.currentScenario?.name==='+json.dumps(target),90)
    copied = w.js('Number('+state+'.currentScenario.id)')
    name, path, _ = service.scenes._row(copied)
    ensure(copied != opened and name == target and path.suffix == '.sim'
           and set(groups(ET.parse(path))) == set(ROUTES), '普通另存后的场景或主车登记错误')
    expected = sorted(before+[(scene_key(copied,ego),1,encode(model['config']))
                             for ego,model in ((FIRST,first),(SECOND,second))])
    def intact():
        current = snapshot()
        ensure(all(current.get(key)==value for key,value in original.items()) and storage()==expected
               and not service.sessions, '普通另存修改原件、漏存主车或覆盖参数')
    intact()
    append(w.work,EVIDENCE,dict(stage='ordinary-before-open',source_id=opened,scene_id=copied,
           scene_sha256=digest_file(path),dimensions=verify_copy_geometry(service,copied),
           configs={ego:digest(model['config'])
           for ego,model in ((FIRST,first),(SECOND,second))}))
    acknowledge_save(w,'dual-ordinary-confirm')
    intact()
    open_scene(w,'路口转弯',saved_profile=intact)
    ensure(open_scene(w,target,saved_profile=intact)==copied, '普通另存后未重新打开副本')
    ego_form(w)
    for ego,value in ((FIRST,.6),(SECOND,.65)):
        if ego == SECOND:
            select(w,EGO,SECOND)
        check_form(w,ego)
        parameters(w,ego,value,scene_name=target)
        intact()
    close_dialog(w)
    intact()
    return copied


def run(w,service):
    ensure(isinstance(service,DualEditor) and w.work == private(service),'只允许私有双车编辑器点验')
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    w.click(q('#shortcut-scenario-edit'))
    w.wait('!'+q('#t100-project-recordings'))
    opened = open_scene(w,NAME)
    ensure(opened == service.dual_scene,'原生场景编号不符')
    _,path,_ = service.scenes._row(opened)
    ensure(groups(ET.parse(path)) == ROUTES,'磁盘主车与路线登记不符')
    folder = path.parent
    def snapshot():
        return {f.name:digest_file(f) for f in sorted(folder.iterdir())
                if f.suffix == '.sim' or f.name.endswith('_traffic.xml')}
    initial = snapshot()
    observed = w.js("""(()=>{
       const p=window.t100Native.editor.wrapper.simuScene.sceneParser
       return {groups:window.t100Product.vehicles(),scene:p.sceneID,
         raw:p.sceneData.sim.planner.egolist.map(x=>[x.group,x.name,String(x.routeID)]),
         models:p.planners.map(x=>[x.id,x.name,String(x.routeId),!!x.model?.visible])}
    })()""")
    append(w.work,EVIDENCE,dict(stage='native',scene_id=opened,scenes=initial,parsed=observed))
    ensure(observed['groups'] == [FIRST,SECOND] and
           sorted(observed['raw']) == [[key,'T100',route] for key,route in ROUTES.items()] and
           sorted(observed['models']) == [[1,'T100','0',True],[2,'T100','1',True]], '原生主车模型或来源不符')
    picture(w,'dual-native',**observed)
    original_scheme = service.modules.selected()
    library(w)
    packages = package_hashes(service)
    defaults = service.module_config(dict(action='list'))

    ego_form(w)
    details(w,FIRST)
    native_button(w,'保存')
    first = saved(service,FIRST,'first-selected',.5)
    parameters(w,FIRST,.5,.6)
    select(w,EGO,SECOND)
    w.wait(STATUS+'?.textContent.includes("请先保存")')
    check_form(w,FIRST)
    ensure(saved(service,FIRST,'pending',.5) == first and
           not service.scene_config(dict(scene_id=opened,ego=SECOND))['revision'],'未保存的修改越过本车边界')
    picture(w,'dual-unsaved-rejected',ego=FIRST)
    native_button(w,'保存')
    a = saved(service,FIRST,'first-saved',.6)
    changed(first,a,.6)

    select(w,EGO,SECOND)
    details(w,SECOND)
    second = saved(service,SECOND,'second-defaults',.5)
    ensure(second['config']['versions'] == first['config']['versions'],'新增主车继承了另一辆车的参数')
    parameters(w,SECOND,.5,.7)
    ensure(saved(service,SECOND,'second-preview',.5) == second,'确定提前落盘')
    native_button(w,'保存')
    b = saved(service,SECOND,'second-saved',.7)
    changed(second,b,.7)
    ensure(saved(service,FIRST,'first-unchanged',.6) == a,'另一辆车被覆盖')
    picture(w,'dual-second-saved',ego=SECOND)
    close_dialog(w)

    def unchanged():
        ensure(initial == snapshot() and not service.sessions and service.modules.selected() == original_scheme,
               '原生场景、调度或操作通道发生变化')
    def storage():
        with closing(sqlite3.connect(service.egos.path.as_uri()+'?mode=ro',uri=True)) as db:
            return db.execute('SELECT k,rev,value FROM configs ORDER BY k').fetchall()
    def reopen():
        before = storage()
        def checked():
            unchanged()
            ensure(before == storage(),'重开前发现额外场景或主车写入')
        checked()
        other = open_scene(w,'路口转弯',saved_profile=checked)
        ensure(other != opened and open_scene(w,NAME,saved_profile=checked) == opened,'未重开原双车场景')
        checked()
        ego_form(w)

    reopen()
    for ego,value in ((FIRST,.6),(SECOND,.7)):
        if ego == SECOND:
            select(w,EGO,ego)
        check_form(w,ego)
        parameters(w,ego,value)
    close_dialog(w)
    unchanged()
    isolate_planning(service)
    preflight(w,service,True)
    w.call('Emulation.setDeviceMetricsOverride',width=1366,height=800,deviceScaleFactor=1,mobile=False)
    ego_form(w)
    for ego,value,prior in ((FIRST,.6,a),(SECOND,.7,b)):
        if ego == SECOND:
            select(w,EGO,ego)
        state = check_form(w,ego,missing=True)
        current = saved(service,ego,'planning-missing',value,missing=True)
        ensure(dict(current,blockers={}) == prior,'缺包改变了已保存的版本或参数')
        picture(w,'dual-blocked-'+ego,ego=ego,form=state)
        if ego == FIRST:
            recover(w,service,ego,prior,install=False)
    parameters(w,SECOND,.7,.8)
    native_button(w,'保存')
    edited = saved(service,SECOND,'edit-while-missing',.8,missing=True)
    changed(dict(b,blockers=edited['blockers']),edited,.8)
    recover(w,service,SECOND,edited,install=True)
    ensure(package_hashes(service) == packages and service.module_config(dict(action='list')) == defaults,
           '重导后安装身份、版本库或默认配置已变化')
    close_dialog(w)
    preflight(w,service,False)

    reopen()
    check_form(w,FIRST)
    parameters(w,FIRST,.6)
    select(w,EGO,SECOND)
    check_form(w,SECOND)
    parameters(w,SECOND,.8)
    after = saved(service,SECOND,'second-recovered',.8)
    ensure(after == dict(edited,blockers={}) and saved(service,FIRST,'first-recovered',.6) == a,
           '原包恢复后配置或修订改变')
    native_button(w,'恢复默认')
    ensure(saved(service,SECOND,'restore-preview',.8) == after,'恢复默认提前落盘')
    native_button(w,'保存')
    restored = saved(service,SECOND,'second-restored',.5)
    changed(after,restored,.5)
    ensure(restored['config'] == second['config'],'第二辆车未恢复原默认配置')
    parameters(w,SECOND,.5)
    select(w,EGO,FIRST)
    parameters(w,FIRST,.6)
    check_form(w,FIRST)
    ensure({row[0] for row in storage()} == {scene_key(opened,ego) for ego in ROUTES}
           and saved(service,FIRST,'first-final',.6) == a and
           service.module_config(dict(action='list')) == defaults,'恢复越过了主车或默认配置边界')
    picture(w,'dual-final',ego=FIRST)
    close_dialog(w)
    unchanged()
    copied = ordinary_copy(w,service,opened,a,snapshot,storage)
    private(service)
    ensure(service.modules.selected()==original_scheme and service.module_config(dict(action='list'))==defaults,
           '普通另存改变了默认版本或调度')
    return dict(scene_id=opened,ordinary_copy_id=copied,groups=observed['groups'],source_packages=packages,
                scope='私有编辑与原包复核，未运行算法或验证 SDK 载入',command_channel=False,
                defaults_sha256=digest(defaults),evidence_sha256=digest_file(w.work/EVIDENCE))
