"""Operate S scene and map editors on a fresh private copy. Never publish or dispatch."""
import json

from P2.tests.native_review import button, q

from .contract import ensure
from .verify import append, native_scene, picture

ELEMENTS = '#t100-elements'
MAP = '#t100-map-dialog'


def native_select(w, selector, value):
    # Exercise the installed editor's real change handler, including rerender.
    item = q(selector)
    w.wait('!!'+item)
    out = w.js('(()=>{const e='+item+';e.value='+json.dumps(value)+
               ';e.dispatchEvent(new Event("change",{bubbles:true}));return e.value})()')
    ensure(out == value, '选项未载入 · '+str(value))


def type_value(w, selector, value):
    item = q(selector)
    w.click(item)
    for kind in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent',type=kind,key='a',code='KeyA',modifiers=2,windowsVirtualKeyCode=65)
    w.call('Input.insertText',text=value)
    for kind in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent',type=kind,key='Tab',code='Tab',windowsVirtualKeyCode=9)
    w.wait(item+'?.value==='+json.dumps(value))


def point(w, xy):
    for kind in ('mousePressed','mouseReleased'):
        w.call('Input.dispatchMouseEvent',type=kind,button='left',clickCount=1,**xy)


def draw(w, name, kind, path):
    native_select(w, ELEMENTS+' #kind', kind)
    type_value(w, ELEMENTS+' #key', name)
    w.click(q(ELEMENTS+' #draw'))
    w.wait(q(ELEMENTS+' output')+'.textContent.includes("点击地图")')
    for x,y in path:
        xy = w.js('(()=>{const r='+q(ELEMENTS+' svg')+'.getBoundingClientRect();return '+
                  '{x:r.left+r.width*'+str(x)+',y:r.top+r.height*'+str(y)+'}})()')
        point(w, xy)
    if kind == 'trigger':
        w.click(q(ELEMENTS+' #finish'))
    w.wait(q(ELEMENTS+' #list button[data-key="'+name+'"]')+'?.classList.contains("chosen")',5)


def issue(w, expected):
    w.wait(q(ELEMENTS+' output')+'?.textContent.includes('+json.dumps(expected)+')',8)


def scene_draft(w, service, scene):
    w.click(q('#t100-business'))
    issue(w, '关联检查通过')
    draw(w, '入口线', 'trigger', [(.35,.46),(.35,.56)])
    draw(w, '停车点', 'stop', [(.29,.51)])
    draw(w, '放行区', 'traffic', [(.35,.42),(.61,.61)])
    w.click(q(ELEMENTS+' #check'))
    issue(w, '待修复')
    w.wait(q(ELEMENTS+' #issues')+'.textContent.includes("入口对应停车点")')
    w.click(q(ELEMENTS+' #save'))
    issue(w, '已保存草稿，仍需修复')
    picture(w, 'traffic-unresolved', issue=w.js(q(ELEMENTS+' #issues')+'.textContent'))
    w.click(q(ELEMENTS+' #close'))
    w.wait('!'+q(ELEMENTS))
    w.click(q('#t100-business'))
    issue(w, '待修复')
    w.click(q(ELEMENTS+' #issues button'))
    w.wait(q(ELEMENTS+' #title')+'.textContent.includes("放行区")')
    type_value(w, ELEMENTS+' [data-field=zone]', '601')
    type_value(w, ELEMENTS+' [data-field=entries]', '{"入口线":"停车点"}')
    w.click(q(ELEMENTS+' #check'))
    issue(w, '关联检查通过')
    picture(w, 'traffic-linked')
    w.click(q(ELEMENTS+' #list [data-key="停车点"]'))
    w.click(button(ELEMENTS+' #actions','禁用'))
    w.wait(q(ELEMENTS+' #impact')+'.textContent.includes("影响 1 项 · 放行区")')
    picture(w, 'traffic-impact')
    w.click(button(ELEMENTS+' #impact', '取消'))
    w.click(q(ELEMENTS+' #fit'))
    w.click(q(ELEMENTS+' #save'))
    w.wait('!'+q(ELEMENTS),8)
    w.click(q('#t100-business'))
    issue(w, '关联检查通过')
    evidence = service.scene_config(dict(scene_id=scene,action='elements'))
    elements = evidence['draft']['added']
    ensure(set(elements) == {'入口线','停车点','放行区'} and len(elements['放行区']['points']) == 4 and
           elements['放行区']['entries'] == {'入口线':'停车点'} and elements['放行区']['zone'] == 601 and
           evidence['references']['停车点'] == ['放行区'] and not evidence['issues'] and
           elements['停车点'].get('enabled',True) is True, '业务元素关联、草稿修复或取消禁用未保存')
    picture(w, 'traffic-reopened', revision=evidence['revision'],elements=elements,scene=scene)
    w.click(q(ELEMENTS+' #close'))
    w.wait('!'+q(ELEMENTS))


def goal(w):
    w.click(q('#t100-nav-goal'))
    hint=q('.t100-goal-panel > p')
    w.wait(hint+'?.textContent.includes("改选")',12)
    # Pick physical pixels on the native perspective, using its lane hit test.
    # First choose a different valid lane. Then click off the lane to verify retention.
    find="""(wanted=>{
      const scene=window.t100Native.editor.wrapper.simuScene,view=scene.wrapper
      const rect=view.getBoundingClientRect(),editor=view.closest('.editor')||view
      for(const [x,y] of [[445,451],[339,515],[414,531],[390,581],[508,221],[522,359],[675,530],[450,509],[369,381]]){
        for(let d=-4;d<=4;d++){
          const el=document.elementFromPoint(x,y+d)
          if(!el||!editor.contains(el)||el.closest('.t100-goal-panel'))continue
          const pt=scene.getPointerPosInLane(x-rect.left,y+d-rect.top)
          if(!!pt===wanted)return {x,y:y+d}
        }
      }
      return null
    })"""
    valid,invalid=w.js(find+'(true)'),w.js(find+'(false)')
    ensure(valid and invalid,'没有找到可点验的有效、无效地图位置')
    original=w.js(hint+'.textContent')
    point(w,valid)
    after=w.wait(hint+'.textContent!=='+json.dumps(original)+'&&'+hint+'.textContent',5)
    ensure('改选' in after and '保留' not in after,'无法命中所选车道')
    picture(w,'goal-lane',position=after,mouse=valid)
    point(w,invalid)
    value=w.wait(hint+'.textContent.includes("保留目标")&&'+hint+'.textContent',5)
    ensure(after.split(' · ')[0] in value,'无效点清除了原目标')
    picture(w,'goal-retained',position=value,mouse=invalid)
    w.click(q('#t100-cancel-goal'))
    w.wait('!'+q('.t100-goal-panel'))


def yard(w,service):
    w.click(q('#t100-map-edit'))
    w.click(q(MAP+' #yard'))
    w.click(q(MAP+' #generate'))
    header=q(MAP+' #version')
    w.wait(q(MAP+':not([aria-busy])')+'&&'+header+'.textContent.includes(" 段")',35)
    ident=w.js(q(MAP+' #copies')+'.value')
    model=service.map_config(dict(map_id=ident,revision=1,action='read'))
    w.click(q('#product-preview'))
    w.wait(q(MAP)+'?.dataset.preview==="true"')
    count=w.js('document.querySelectorAll("#board polygon[data-edge]").length')
    buildings=w.js('document.querySelectorAll("#board [data-building]").length')
    zones=model['yard']['zones']
    ensure(count==len(model['roads']) and buildings==len(model['simulation']['buildings']) and
           w.js(q('#product-zones')+'.options.length')==len(zones)+1,'地图预览与实际道路、建筑或区域配置不符')
    picture(w,'yard-overview',map=ident,roads=count,buildings=buildings,issues=model['issues'])
    for z in zones:
        native_select(w, '#product-zones',z['id'])
        w.wait(q(MAP+' #roads')+'.value==='+json.dumps(z['road']))
        data=w.js(q(MAP+' #board')+'.getAttribute("viewBox")')
        x,y,dx,dy=map(float,data.split())
        a,b,c,d=z['bounds']
        ensure(abs(x+dx/2-(a+c)/2)<.001 and abs(y+dy/2+(b+d)/2)<.001,'区域中心定位偏差')
        append(w.work,'regions.jsonl',dict(map=ident,zone=z,view_box=data))
        if z['name']=='交叉路口区':
            picture(w,'yard-intersections',map=ident,zone=z)
    w.click(q('#product-preview'))
    w.click(q(MAP+' #elements'))
    issue(w, '关联检查通过')
    draw(w,'限速试验区','speed',[(.25,.26),(.53,.43)])
    w.click(q(ELEMENTS+' #check'))
    issue(w,'待修复')
    type_value(w,ELEMENTS+' [data-field=speed]','1.2')
    type_value(w,ELEMENTS+' [data-field=road]','channel')
    w.click(q(ELEMENTS+' #check'))
    issue(w,'关联检查通过')
    picture(w,'yard-limit')
    w.click(q(ELEMENTS+' #save'))
    w.wait('!'+q(ELEMENTS)+' && '+header+'.textContent.startsWith("v2 ")',15)
    w.click(q(MAP+' #elements'))
    issue(w,'关联检查通过')
    w.wait(q(ELEMENTS+' [data-field=speed]')+'?.value==="1.2"')
    new=service.map_config(dict(map_id=ident,revision=2,action='read'))
    limit=new['simulation']['elements']['限速试验区']
    ensure(limit['road']=='channel' and limit['speed']==1.2 and not new.get('bundle_id') and
           not model['simulation'].get('elements',{}).get('限速试验区'), '草稿版本、限速记录或发布状态不符')
    picture(w,'yard-limit-reopened',map=ident,revision=2,limit=limit)
    w.click(q(ELEMENTS+' #close'))
    w.wait('!'+q(ELEMENTS))
    w.click(q(MAP+' #close'))


def run(w, service):
    ensure(not service.actions.supported and not service.sessions,'编辑核验不允许操作车辆')
    scene=native_scene(w)
    for name, action in [('goal',lambda:goal(w)),('scene',lambda:scene_draft(w,service,scene)),
                         ('yard',lambda:yard(w,service))]:
        action()
        print('AUTHOR',name,flush=True)
        append(w.work,'author.jsonl',dict(step=name,scene=scene,dispatched=len(service.sessions)))
    ensure(not service.sessions, '编辑核验期间不应派发运行')
