"""Q17.3 after a real, user-initiated P1 reimport. Never dispatch a dual-ego run."""
import json

from P2.tests.native_review import q
from ego_config import encode
from module_binding import digest

from .author import type_value
from .contract import ensure, token
from .dual_scene import NAME, FIRST, SECOND, package_hashes
from .frozen_receipt import NODES, VERSIONS, confirm, read
from .inspect_dual_modules import check_form, preflight, READY
from .inspect_modules import BASE, STATUS, dismiss
from .verify import append, close_dialog, ego_form, open_scene, picture

P1_KEY = 'route_planner_node/route_planner.d_line'
FIELDS = {'planning':P1_KEY,'control':BASE}
BUTTON = '#product-check-frozen'
BOX = '#product-frozen-load'


def show(w, role):
    selector = '.t100-parameters [data-key="'+FIELDS[role]+'"] input'
    w.click(q('#t100-params-'+role))
    w.wait('!!'+q(selector))
    heading = w.js(q('.t100-parameters h3')+'.textContent')
    ensure(all(s in heading for s in ('当前场景主车参数',NAME,FIRST,VERSIONS[role])),
           '没有打开原车的场景参数')
    return selector,float(w.js(q(selector)+'.value'))


def edit(w, service, scene):
    result = {}
    for role in FIELDS:
        selector, before = show(w,role)
        after = before+.25 if role=='planning' else .60
        ensure(role=='planning' or before==.5,'原版控制基础前视距离已改变')
        type_value(w,selector,str(after))
        w.click(q('#t100-accept'))
        w.wait('!'+q('.t100-parameters')+' && !!'+READY+' && '+STATUS+'?.textContent==="尚未保存"')
        ensure(w.js(q(BUTTON)+'?.disabled'),'仍有未保存参数，不应允许独立加载')
        result[role] = after
    return dict(values=result,packages=package_hashes(service),
                capture=service.scenes.capture(scene,preview=True).digest)


def fixed(first, expected):
    cfg = first['config']
    ensure(cfg['selected']==VERSIONS and not first['blockers'] and
           all(cfg['versions'][v]['values'][FIELDS[k]]==expected['values'][k]
               for k,v in VERSIONS.items()),'原车自定义参数没有保存')


def missing(w,service):
    preflight(w,service,True)
    ego_form(w)
    form = check_form(w,FIRST,missing=True)
    ensure(w.js(q(BUTTON)+'?.disabled') and not (service.state/'original-load').exists(),
           '缺包期间允许了加载或存在旧回执')
    picture(w,'reload-missing-blocked',form=form)


def complete(w,service,scene,new,first,again,copied,expected,scheme):
    def unchanged():
        current = service.scene_config(dict(scene_id=scene,ego=FIRST))
        ensure(current['revision']==first['revision'] and encode(current['config'])==encode(first['config'])
               and not current['blockers'] and service.modules.selected()==scheme
               and service.scenes.capture(scene,preview=True).digest==expected['capture']
               and not service.sessions and not service.active_token, '重开或加载更改原场景、保存修订或调度')
        for source,ego,original in ((scene,SECOND,again),(new,FIRST,copied),(new,SECOND,copy2)):
            ensure(encode(service.scene_config(dict(scene_id=source,ego=ego)))==encode(original),
                   '重开或加载串改其他车或副本')

    copy2 = service.scene_config(dict(scene_id=new,ego=SECOND))
    ensure(copy2['config']==again['config'] and package_hashes(service)==expected['packages'],
           '副本第二主车或重导原包身份改变')
    unchanged()
    ensure(open_scene(w,'路口转弯',saved_profile=unchanged)!=scene and
           open_scene(w,NAME,saved_profile=unchanged)==scene,'重导后未重新进入原双主车场景')
    unchanged()
    preflight(w,service,False)
    ego_form(w)
    form = check_form(w,FIRST)
    ensure(not w.js(q(BUTTON)+'.disabled'), '原包恢复后不能独立加载')
    for role in FIELDS:
        selector,value = show(w,role)
        ensure(value==expected['values'][role],'重开后丢失原车参数 · '+role)
        w.js(q(selector)+'.scrollIntoView({block:"center"})')
        picture(w,'reload-reopened-'+role,value=value,key=FIELDS[role],revision=first['revision'])
        dismiss(w)
    picture(w,'reload-reopened-pair',form=form)
    ensure(not (service.state/'original-load').exists(),'显式确认前已存在实收回执')
    w.click(q(BUTTON))
    w.wait('!!'+q(BOX+'[open]'))
    ensure(not (service.state/'original-load').exists(),'未经确认提前执行原包')
    picture(w,'reload-before-confirm')
    w.click(q('#product-confirm-frozen'))
    state = w.wait(q(BOX)+'?.dataset.originalLoad',130)
    message = w.js(q(BOX+' output')+'.textContent')
    picture(w,'reload-after-confirm',state=state,message=message)
    ensure(state=='verified' and not message and w.js(q('#product-confirm-frozen')+'.disabled'),
           '未确认参数实收 · '+message)
    w.click(q(BOX+' summary'))
    shown = json.loads(w.js(q(BOX+' details pre')+'.textContent'))
    ensure(token(shown['token']) and token(shown['request_id']), '原包实收标识无效')
    base = service.state/'original-load'
    run = base/shown['token']
    ensure(list(base.iterdir())==[run] and not (run/'failed.json').exists() and
           service.reload_requests=={shown['request_id']},'加载次数或回执不唯一')
    request = read(run/'request.json')
    confirmed = confirm(run,request)
    ref = confirmed['reference']
    ensure(shown==confirmed and encode(confirmed)==encode(read(run/'confirmed.json'))
           and ref['scene_id']==scene and ref['scene_name']==NAME and ref['ego']==FIRST
           and ref['revision']==first['revision'] and ref['capture_sha256']==expected['capture']
           and ref['config_sha256']==digest(first['config']) and
           encode(request['config'])==encode(first['config']) and confirmed['nodes']==sorted(NODES)
           and len(confirmed['issues'])==1 and confirmed['issues'][0]['target']=='scene'
           and 'T100 · Ego_001' in confirmed['issues'][0]['error'],
           '界面、原场景、六节点参数服务或发车阻断不符')
    for role,version in VERSIONS.items():
        ensure(encode(confirmed['roles'][role]['values'])==encode(first['config']['versions'][version]['values'])
               and request['binding'][role]['overrides']=={FIELDS[role]:expected['values'][role]},
               '实际回执未应用原车保存的覆盖值 · '+version)
    picture(w,'reload-parameters',token=run.name,readback_sha256=confirmed['readback_sha256'])
    dismiss(w)
    close_dialog(w)
    unchanged()
    summary = dict(scope=confirmed['scope'],token=run.name,scene_id=scene,ego=FIRST,
                   readback_sha256=confirmed['readback_sha256'],config_sha256=ref['config_sha256'],
                   revision=ref['revision'],processes=confirmed['processes'],closed=confirmed['closed'],
                   counts={r:v['count'] for r,v in confirmed['roles'].items()},nodes=confirmed['nodes'],
                   tad_reset=False,dispatch=False,dual_scene_blocked=True)
    append(w.work,'engineering-modules.jsonl',dict(stage='original-readback',**summary))
    return summary
