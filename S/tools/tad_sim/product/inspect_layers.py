"""Verify the product's T100 perception inset and native event navigation."""
import json

from P2.tests.native_review import button, q

from .author import native_select
from .contract import ensure
from .inspect_trace import exit_player
from .verify import append, picture, product_painted


def show(w, css):
    w.click(q(css+' summary'))
    w.wait(q(css)+'.open')


def at(w, run, t):
    w.wait(q('#t100-layers')+'?.dataset.time==='+json.dumps(str(t)))
    return product_painted(w,run,t)


def tracks(w,service):
    """Trace a real, registered blockage and the original GP source, without navigation authority."""
    from .inspect_trace import lanes
    from P2.tests.native_review import seek
    ensure(not service.sessions and not service.actions.supported and not service.historical,'请仅打开专项原件')
    for item,listing in service.catalog.rows(use_assessment=False):
        if not listing or not item.get('complete'):
            continue
        recording=service.catalog.get(item['run_id'])
        end=int(listing['last_ms'])
        route=recording.at(end)['frame']['p2']['product'].get('reroute') or {}
        if route.get('active') and not route.get('pending'):
            break
    else:
        raise ValueError('缺少记录有真实阻塞且无候选的运行')
    ident=recording.run_id
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    play=q('#t100-project-recordings button[data-run-id="'+ident+'"]')
    initial=int(w.js(play+'.dataset.at'))
    w.click(play)
    at(w,recording,initial)
    if initial!=end:
        seek(w,end)
    at(w,recording,end)
    w.click(button('#t100-decision','改路授权'))
    panel=q('#product-intervention')
    link=q('#product-intervention [data-detected]')
    registered=int(w.wait(link+'?.dataset.detected',10))
    ensure('无待授权候选' in w.js(panel+'.innerText') and
           w.js('[...document.querySelectorAll("#product-intervention [data-operation]")].filter(x=>x.disabled).length')==2,
           '没有候选时错误地开放了改路授权')
    event=next(x for x in route['active'] if x['detected_ns']==registered*1000000)
    picture(w,'blockage-source',run_id=ident,ms=end,entry=event)
    w.click(link)
    w.wait('!'+panel,8)
    view=at(w,recording,registered)
    original=recording.at(registered)['frame']['p2']['product']
    ensure(event in original['reroute']['active'],'没有取得对应的原始登记帧')
    lane=lanes(w,recording,item,registered,'registered')
    ensure(lane[3]['source'] is not None,'没有带来源的 GP 记录')
    origin=int(lane[3]['source'])
    ensure(origin<registered,'GP 来源未早于阻塞登记，不计跨时定位')
    w.click(button('#t100-decision','时间线与证据'))
    fixed='#t100-analysis .p2-fixed-lanes'
    show(w,fixed)
    w.click(q(fixed+' [data-index="3"] button[data-source="'+str(origin)+'"]'))
    first=at(w,recording,origin)
    w.wait(q(fixed)+'.dataset.ms==="'+str(origin)+'" && '+q(fixed)+'.querySelectorAll("[data-index]").length===7')
    ensure(recording.at(origin)['frame']['p2']['product']['gp']['output']['digest']==original['gp']['output']['digest'],
           'GP 路线摘要不一致')
    picture(w,'gp-source',run_id=ident,ms=origin)
    w.click(q(fixed+' summary'))
    settings='#t100-analysis > div > details:first-of-type'
    show(w,settings)
    canvas=q('#t100-analysis canvas')
    height=w.js(canvas+'.height')
    toggle=q(settings+' label input')
    w.click(toggle)
    ensure(w.js(canvas+'.height')==height-19,'隐藏事件轨没有改变显示')
    w.click(toggle)
    native_select(w,settings+' select','brake')
    w.click(button(settings,'添加'))
    ensure(w.js(canvas+'.height')==height+64,'制动曲线缺失')
    last=q(settings+' > div:last-of-type > div:last-child')
    w.click(last+'.querySelectorAll("button")[2]')
    ensure('制动' in w.js(canvas+'.nextElementSibling.textContent'),'制动曲线未独立放大')
    picture(w,'brake-channel',run_id=ident,ms=origin)
    w.click(last+'.querySelectorAll("button")[3]')
    ensure(w.js(canvas+'.height')==height,'未恢复原有时间轨与曲线')
    w.click(q(settings+' summary'))
    w.click(button('#t100-analysis','收起分析'))
    append(w.work,'routing.jsonl',dict(run_id=ident,slot=item['slot'],end_ms=end,blockage=event,registered=registered,
            gp_ms=origin,digest=original['gp']['output']['digest'],registration_view=view,gp_view=first,
            lane_visibility=True,brake_added_solo_removed=True,commands=0))
    exit_player(w)
    ensure(not service.sessions,'时间轨检查产生了调度')


def run(w, service):
    ensure(not service.historical and not service.sessions and not service.actions.supported,'只读图层核验禁止发车')
    def occurrence():
        for item,listing in service.catalog.rows(use_assessment=False):
            if not listing or not item.get('complete'):
                continue
            run=service.catalog.get(item['run_id'])
            if run.outcome.get('status')!='failed':
                continue
            marks=service.get('/api/v2/runs/'+run.run_id,dict(markers=['1']))
            for entry in marks['trace']:
                if entry.get('kind')=='fault' and entry['fault']['level']==4:
                    return run,entry['ms']
        raise ValueError('未发现真实四级故障，不代填测试时刻')
    recording,ms=occurrence()
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    ident=recording.run_id
    w.click(q('#t100-project-recordings button[data-run-id="'+ident+'"]'))
    w.wait('!!'+q('#t100-marker option[value="'+str(ms)+'"]'))
    native_select(w,'#t100-marker',str(ms))
    first=at(w,recording,ms)
    ensure('等级 4' in w.js(q('.p2-route-banner')+'.innerText'),'未标出四级故障')
    for width,height in [(1600,960),(1200,720)]:
        w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
        w.wait('innerWidth==='+str(width)+' && innerHeight==='+str(height))
        w.js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))')
        result=w.js("""(()=>{
          const bounds=sel=>document.querySelector(sel).getBoundingClientRect()
          const view=bounds('#t100-views'),fault=bounds('.p2-route-banner')
          return {width:innerWidth,height:innerHeight,bottom:view.bottom,top:fault.top,
            clickable:[...document.querySelectorAll('#t100-views button,.p2-route-banner button:not([hidden])')]
              .map(btn=>{const b=btn.getBoundingClientRect();return btn.contains(document.elementFromPoint(
                b.x+b.width/2,b.y+b.height/2))})}
        })()""")
        append(w.work,'inset.jsonl',dict(ms=ms,run_id=ident,layout=result))
        ensure(result['bottom'] < result['top'] and all(result['clickable']),'异常提示与相机工具栏重叠')
        picture(w,'alert-'+str(width),run_id=ident,ms=ms,layout=result)
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    w.wait('innerWidth===1600 && innerHeight===960')
    w.click(button('.p2-route-banner','查看异常'))
    w.wait(q('#product-intervention')+'?.dataset.level==="4"')
    w.click(q('#product-intervention .p2-close'))
    w.wait('!'+q('#product-intervention'))
    w.click(button('#t100-history','上一事件'))
    prior=w.wait('(()=>{const n='+q('#t100-layers')+';return Number(n.dataset.time)<'+str(ms)+'&&{t:Number(n.dataset.time)}})()')
    at(w,recording,prior['t'])
    w.click(button('#t100-history','下一事件'))
    at(w,recording,ms)
    show(w,'.world-tools details')
    world=q('[data-layer="main-gp"]')
    mini=q('[data-layer="mini-gp"]')
    ensure(w.js(world+'.checked&&'+mini+'.checked'),'初始状态未显示两侧 GP')
    w.click(world)
    ensure(w.js('!'+world+'.checked&&'+mini+'.checked'),'主图误改变感知小窗')
    picture(w,'main-layers',run_id=ident,ms=ms)
    w.click(q('.world-tools details summary'))
    show(w,'#t100-inset details')
    for key in ('grid','sparse','cloud','prediction'):
        e=q('[data-layer="mini-'+key+'"]')
        ensure(w.js(e+'.disabled&&!'+e+'.checked'),'无实录的图层被标作可用')
    picture(w,'inset-layers',run_id=ident,ms=ms)
    w.click(q('#t100-inset details summary'))
    w.click(button('#t100-inset','车头朝上'))
    w.wait('!!('+button('#t100-inset','与主图同向')+')')
    canvas=q('#t100-inset canvas')
    middle=w.js('(()=>{const b='+canvas+'.getBoundingClientRect();return {x:b.left+b.width/2,y:b.top+b.height/2}})()')
    w.call('Input.dispatchMouseEvent',type='mouseWheel',deltaX=0,deltaY=-120,**middle)
    for k in (1,2):
        for kind in ('mousePressed','mouseReleased'):
            w.call('Input.dispatchMouseEvent',type=kind,button='left',clickCount=k,**middle)
    w.wait(q('#t100-inset')+'.classList.contains("large")')
    picture(w,'inset-enlarged',run_id=ident,ms=ms)
    w.click(button('#t100-inset','收起'))
    w.wait(q('#t100-inset')+'.classList.contains("folded")')
    w.click(button('#t100-inset','展开'))
    w.wait('!'+q('#t100-inset')+'.classList.contains("folded")')
    same=at(w,recording,ms)
    ensure(first['context']==same['context'],'感知操作改变了帧绑定')
    exit_player(w)
    w.click(q('#t100-project-recordings button[data-run-id="'+ident+'"]'))
    w.wait('!!'+world)
    ensure(w.js('!'+world+'.checked&&'+mini+'.checked'),'主图/小窗图层设置未独立恢复')
    append(w.work,'inset.jsonl',dict(run_id=ident,ms=ms,previous_ms=prior['t'],persisted=True))
    exit_player(w)
    ensure(not service.sessions,'图层操作产生了运行实例')
