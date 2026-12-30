"""Q17.1–Q17.3 on native, disposable scene copies. No package or run is modified."""
import hashlib
import json

from P2.tests.native_review import button, q

from .author import native_select, type_value
from .contract import ensure
from .verify import append, close_dialog, ego_form, native_scene, open_scene, picture

BASE = 'c1_control/lookahead_base'
ROW = '[data-key="'+BASE+'"]'
VALUE = ROW+' input'
STATUS = q('#t100-ego-config .module-feedback')
PLANNING, CONTROL = '#t100-version-planning','#t100-version-control'


def scan(w, registration):
    w.click(q('#t100-scan-default'))
    entry=q('[data-package="'+registration+'"]')
    w.wait('!!'+entry,70)
    w.click(entry)
    w.wait(q('.module-management .module-feedback')+'?.textContent.includes("已导入 '+registration+'")',45)


def library(w):
    for name,event in [('3','mousedown'),('3.3','mouseup')]:
        control=q('[data-menu-key="'+name+'"]')
        w.wait('!!'+control)
        w.js(control+'.dispatchEvent(new MouseEvent('+json.dumps(event)+',{bubbles:true}))')
    w.wait('!!'+q('.module-management .t100-settings:not([aria-busy]) #t100-tab-control'))
    ensure(not w.js('!!'+q('#t100-apply,#t100-schemes,#t100-save-scheme,#t100-use-scheme')),
           '不得通过组合覆盖各模块')
    for registration,version in [('C1_Control','C1.0.0'),('P1_Planning','P1.0.0')]:
        scan(w,registration)
        item=q('[data-module="'+registration+'"]')
        w.wait(item+'?.innerText.includes("'+version+'")')
        picture(w,'module-'+registration,version=version)
    close_dialog(w)


def read(service,scene):
    return service.scene_config(dict(scene_id=scene,ego='Ego_001'))


def verify_saved(w,service,scene,value):
    x=read(service,scene)
    v=x['config']['versions']
    ensure(not x['blockers'] and x['config']['selected']==dict(planning='P1.0.0',control='C1.0.0')
           and v['C1.0.0']['values'][BASE]==value,'车辆配置未独立保存')
    digest=hashlib.sha256(json.dumps(v['P1.0.0'],sort_keys=True).encode()).hexdigest()
    append(w.work,'configs.jsonl',dict(scene=scene,ego='Ego_001',selection=x['config']['selected'],
        value=value,revision=x['revision'],planning_sha256=digest,control=v['C1.0.0']['identity']['build_sha256']))
    return x


def native_button(w,text):
    # The native toolbar and modal both say 保存. Only hit a visible, unoccluded
    # button inside the active modal; a toolbar Save must never be selected.
    target = ('[...document.querySelectorAll("button")].find(n=>{const b=n.getBoundingClientRect();'
              'return n.textContent.trim()==='+json.dumps(text)+'&&b.width>0&&b.height>0&&'
              'n.contains(document.elementFromPoint(b.left+b.width/2,b.top+b.height/2))&&'
              '!n.closest(".title-bar,.player-controls-panel,.nav-menu")})')
    w.click(target)
    result=w.wait('(()=>{const n='+STATUS+';return n&&!n.closest(".t100-settings").hasAttribute("aria-busy")'
                  '&&n.textContent})()',25)
    ensure(('已保存到' if text=='保存' else '尚未保存') in result, text+'未生效 · '+result)


def parameters(w,value):
    w.click(q('#t100-params-control'))
    w.wait('!!'+q(VALUE))
    header=w.js(q('.t100-parameters h3')+'.textContent')
    ensure('当前场景主车参数' in header and 'Ego_001' in header and 'C1.0.0' in header,'混用了版本默认参数')
    ensure(float(w.js(q(VALUE)+'.value'))==value and float(w.js(q(ROW+' span:nth-child(2)')+
           '.textContent'))==.5,'版本默认值或场景参数显示错误')


def dismiss(w):
    w.click(q('#t100-dismiss'))
    w.wait('!'+q('.t100-parameters'))


def edit(w):
    parameters(w,.5)
    for term in ['基础前视距离','lookahead_base']:
        type_value(w,'#t100-search',term)
        w.wait('document.querySelectorAll(".param-list .param-row:not([hidden])").length===1 && !'+q(ROW)+'.hidden')
    type_value(w,VALUE,'0.6')
    w.click(q('#t100-changed'))
    w.wait(q(ROW)+'.classList.contains("difference") && !'+q(ROW)+'.hidden')
    picture(w,'parameter-difference')
    type_value(w,VALUE,'2.6')
    w.click(q('#t100-accept'))
    error=w.wait(q('.t100-parameters output')+'?.textContent')
    ensure('lookahead_max' in error and 'lookahead_base' in error,'缺少关联参数校验')
    picture(w,'parameter-conflict',error=error)
    w.click(button(ROW,'恢复'))
    ensure(float(w.js(q(VALUE)+'.value'))==.5 and w.js(q(ROW)+'.hidden'),'单参数恢复或筛选错误')
    w.click(q('#t100-changed'))
    type_value(w,VALUE,'0.75')
    w.click(q('#t100-reset-module'))
    ensure(float(w.js(q(VALUE)+'.value'))==.5,'整模块恢复错误')
    type_value(w,VALUE,'0.7')
    dismiss(w)
    parameters(w,.5)
    type_value(w,VALUE,'0.6')
    w.click(q('#t100-accept'))
    w.wait('!'+q('.t100-parameters'))
    w.wait(STATUS+'?.textContent==="尚未保存"')


def run(w,service):
    ensure(not service.actions.supported and not service.sessions,'私有配置核验禁止任何派发')
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    first=native_scene(w)
    root=w.work/'desktop/userdata/data/scenario/scene'
    def snapshot():
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob('*.sim')}
    pristine=snapshot()
    ensure(root.resolve().is_relative_to(w.work.resolve()) and w.work.name.startswith('p2-workbench-') and
           {'路口转弯.sim','横车穿行.sim'}.issubset(pristine),'只允许核验私有副本')
    def switch(name,scene,saved):
        def checked():
            ensure(pristine==snapshot() and read(service,scene)==saved and not service.sessions,
                   '场景或主车配置存在未核实变动，请保留当前副本')
        checked()
        return open_scene(w,name,saved_profile=checked)
    library(w)
    initial=service.module_config(dict(action='list'))
    ego_form(w)
    ensure(w.js(q('#product-ego-select')+'.value')=='Ego_001','主车身份不符')
    for selector,version in [(PLANNING,'P1.0.0'),(CONTROL,'C1.0.0')]:
        native_select(w,selector,version)
        w.wait('!!'+q('#t100-ego-config .t100-settings:not([aria-busy])')+'&&'+q(selector)+'.value==="'+version+'"')
    native_button(w,'保存')
    baseline=verify_saved(w,service,first,.5)
    picture(w,'module-selected',scene=first)
    print('CONFIG',first,'selected',flush=True)
    edit(w)
    ensure(read(service,first)==baseline,'确定提前覆盖已保存参数')
    native_button(w,'保存')
    changed=verify_saved(w,service,first,.6)
    ensure(changed['config']['versions']['P1.0.0']==baseline['config']['versions']['P1.0.0'],'控制参数改变了规划模块')
    print('CONFIG',first,'saved',flush=True)
    close_dialog(w)
    second=switch('路口转弯',first,changed)
    ensure(first!=second,'场景未切换')
    ego_form(w)
    native_button(w,'恢复默认')
    native_button(w,'保存')
    other=verify_saved(w,service,second,.5)
    close_dialog(w)
    ensure(switch('横车穿行',second,other)==first,'首场景身份已变更')
    ego_form(w)
    parameters(w,.6)
    dismiss(w)
    close_dialog(w)
    ensure(switch('路口转弯',first,changed)==second,'另一场景身份已变更')
    ego_form(w)
    parameters(w,.5)
    picture(w,'module-other',scene=second)
    dismiss(w)
    close_dialog(w)
    ensure(switch('横车穿行',second,other)==first,'原场景未能重开')
    ego_form(w)
    parameters(w,.6)
    picture(w,'module-reopened',scene=first)
    dismiss(w)
    native_button(w,'恢复默认')
    ensure(read(service,first)==changed,'恢复默认未等待保存')
    native_button(w,'保存')
    restored=verify_saved(w,service,first,.5)
    ensure(read(service,second)==other and restored['config']['versions']==baseline['config']['versions']
           and initial==service.module_config(dict(action='list')),'修改或恢复越过了场景/主车/模块边界')
    picture(w,'module-restored',scene=first)
    close_dialog(w)
    ensure(not service.sessions,'核验时启动了任务')
    print('CONFIG',first,'restored',second,'unchanged',flush=True)
