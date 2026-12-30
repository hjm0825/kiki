"""Read-only native analysis checks for the archived #4021 actuator interruption."""
import json

from P2.tests.native_review import button, q, seek
from .author import native_select
from .contract import ensure
from .channels import analysis as read_page
from .inspect_trace import exit_player, gate
from .verify import append, picture, product_painted

PANEL = '#t100-analysis'
SETTINGS = PANEL+' > div > details:first-of-type'
CANVAS = q(PANEL+' canvas')
GAPS = PANEL+' .p2-motion-gaps'
LANES = PANEL+' .p2-fixed-lanes'
METRICS = ['speed','acceleration','jerk','target','maximum','applied_age','brake']


def _open(w, selector, show):
    if w.js(q(selector)+'.open') != show:
        w.click(q(selector+' > summary'))
    w.wait(q(selector)+'.open==='+json.dumps(show))


def _order(w):
    return w.js('Array.from(document.querySelectorAll("#t100-analysis > div > details:first-of-type [data-metric]"),n=>n.dataset.metric)')


def _metric(w, field, index):
    row = q(SETTINGS+' [data-metric="'+field+'"]')
    w.click(row+'.querySelectorAll("button")['+str(index)+']')


def _channel(w, entry):
    _open(w,SETTINGS,True)
    if entry == 'report':
        ensure(_order(w) == METRICS[:3],'曲线初始顺序不符')
        initial = w.js(CANVAS+'.height')
        for field in ('target','maximum','brake','applied_age'):
            native_select(w,SETTINGS+' select',field)
            w.click(button(SETTINGS,'添加'))
        ensure(w.js(CANVAS+'.height') == initial+128,'相同单位未合并或不同单位曲线未分行')
        _metric(w,'applied_age',0)
    ensure(_order(w) == METRICS,'排序或跨入口保留的曲线不符')
    _metric(w,'applied_age',2)
    _open(w,SETTINGS,False)
    ensure(w.js(CANVAS+'.height') == 24+7*19+174,'未单独放大施加来源曲线')


def _pixels(w):
    # In solo mode no other series can account for turquoise data pixels.
    return w.js("""(()=>{
      const c=%s, x=c.getContext('2d'), ticks=Number(c.dataset.count)
      const pixel=t=>60+(c.width-65)*(t-Number(c.dataset.start))/Number(c.dataset.step)/(ticks-1)
      function data(t){
        const col=Math.round(pixel(t)), top=17+7*19
        const values=x.getImageData(col-1,top+20,3,149).data
        let line=0
        for(let i=0;i<values.length;i+=4){
          if(values[i+3]>8&&values[i+1]-values[i]>40&&values[i+2]-values[i]>40)line++
        }
        const strip=x.getImageData(col+1,top+172,1,1).data
        return {line,bar:[...strip]}
      }
      return {valid:data(500),missing:data(850)}
    })()""" % CANVAS)


def _point(w, t):
    w.js(CANVAS+".scrollIntoView({block:'center'})")
    return w.wait("""(()=>{
      const c=%s,r=c.getBoundingClientRect(), count=Number(c.dataset.count)
      const i=(%d-Number(c.dataset.start))/Number(c.dataset.step)
      const x=r.left+60+(c.width-65)*i/(count-1),y=r.top+c.height-41
      if(i>=0&&i<count&&document.elementFromPoint(x,y)===c)return {x,y}
    })()""" % (CANVAS,t))


def _snapshot(w,record,t,entry,action,solo=False):
    observed=product_painted(w,record,t)
    f=record.at(t)['frame']
    applied=f['control']
    expected=applied.get('source_ms')
    w.wait(q(GAPS)+'.dataset.ms==="'+str(t)+'" && '+q(LANES)+'.dataset.ms==="'+str(t)+'"')
    view=w.js("""(()=>{
      const root=document.querySelector('#t100-analysis')
      const gaps=root.querySelector('.p2-motion-gaps')
      const hint=root.querySelector('canvas').nextElementSibling
      const source=gaps.querySelector('[data-jump="source"]')
      return {state:gaps.dataset.state,ms:Number(hint.dataset.ms),text:hint.textContent,
        source:source?Number(source.dataset.at):null,
        title:document.querySelector('#t100-inset strong').textContent,
        states:Array.from(root.querySelectorAll('.p2-fixed-lanes [data-index]'),n=>JSON.parse(n.dataset.state)),
        at:document.querySelector('#t100-replay-time').value}
    })()""")
    expected_states=read_page(record,t,t)['rows'][0]['states']
    ensure(view['ms']==t==int(view['at']) and len(view['states'])==7 and
           view['states']==expected_states and
           f'{t/1000:.2f} s' in view['title'],'时间轴、七轨、小窗或分析时刻漂移')
    ensure(view['source']==expected and view['state']==('unbound' if expected is None else 'bound'),
           '施加时刻与来源不符或被邻帧填充')
    if expected is None:
        ensure('施加来源时差 不可用' in view['text'] and '施加来源时刻缺测' in view['text'],
               '来源缺测拍显示了无依据的时差')
    else:
        ensure('施加来源时差 '+format(t-expected,'.3f')+' ms' in view['text'],'来源时差与两拍记录不符')
    if not solo:
        actual=(f['p2'].get('control') or {}).get('target_speed')
        expected_target='不可用' if actual is None else w.js('('+json.dumps(actual)+').toFixed(3)')+' m/s'
        ensure('目标速度 '+expected_target in view['text'] and 'C1 控制目标' in view['text'] and 'S 实际施加' in view['text'] and
               '制动 '+format(applied['brake'],'.3f')+' 比例' in view['text'],'实加值或 C1 目标来源混淆')
    result=dict(run_id=record.run_id,entry=entry,action=action,t=t,source_ms=expected,brake=applied['brake'],
                c1_target=(f['p2'].get('control') or {}).get('target_speed'),view=view,objects=observed['objects'])
    append(w.work,'motion-jumps.jsonl',result)
    return result


def _check(w, record, entry):
    w.click(button('#t100-decision','时间线与证据'))
    w.wait(q(LANES)+'.dataset.ms==="300" && '+CANVAS+'.dataset.start==="0"')
    w.click(button(PANEL,'展开'))
    _channel(w,entry)
    pixels=_pixels(w)
    ensure(pixels['valid']['line']>0 and pixels['missing']['line']==0 and
           pixels['missing']['bar'][:3]==[149,163,178],'曲线未绘制或跨缺测时刻连线')
    point=_point(w,850)
    w.call('Input.dispatchMouseEvent',type='mouseMoved',**point)
    w.wait(CANVAS+'.nextElementSibling.dataset.ms==="850"')
    ensure(w.js(q(LANES)+'.dataset.ms')=='300' and w.js(q('#t100-layers')+'.dataset.time')=='300',
           '悬停改变了选定时刻')
    picture(w,'motion-hover-'+entry,run_id=record.run_id,ms=300,hover=850,pixels=pixels)
    for kind in ('mousePressed','mouseReleased'):
        w.call('Input.dispatchMouseEvent',type=kind,button='left',clickCount=1,**point)
    _snapshot(w,record,850,entry,'curve',solo=True)
    _open(w,SETTINGS,True)
    _metric(w,'applied_age',2)
    _open(w,SETTINGS,False)
    _open(w,GAPS,True)
    option=q(GAPS+' option[value="applied_age@750"]')
    ensure(w.js('!!'+option), '未登记 750 ms 起的连续缺测')
    last=int(w.js(option+'.dataset.last'))
    ensure(last>=1200 and last%50==0, '施加来源缺测区间短于已核实的 25 拍抽查')
    # Check the entire open gap in this window, not just its first few samples.
    start,step,count=w.js('[%s].map(c=>[+c.dataset.start,+c.dataset.step,+c.dataset.count])[0]' % CANVAS)
    end=start+step*(count-1)
    ensure(step==50 and 0<count<=400 and start<=700 and last<=end, '缺测窗口或采样步长异常')
    raw=read_page(record,700,end)['rows']
    ensure(raw[0]['motion']['source_ms']==200 and
           all(r['motion']['state']=='unbound' for r in raw[1:1+(last-700)//50]) and
           (last==end or raw[1+(last-700)//50]['motion']['state']!='unbound'),
           '缺测首末拍与逐拍施加原件不符')
    for t in range(750,1201,50):
        sample=record.at(t)['frame']['control']
        ensure(sample.get('source_ms') is None and sample['brake']==1, '原始制动或来源缺测不符')
    append(w.work,'motion-intervals.jsonl',dict(run_id=record.run_id,entry=entry,first=750,
           last=last,window_end=end,checked_brake_through=1200,previous_ms=700,previous_source_ms=200))
    native_select(w,GAPS+' select','applied_age@750')
    _snapshot(w,record,850,entry,'overlay')
    picture(w,'motion-interval-'+entry,run_id=record.run_id,ms=850)
    for label,at in [('before',700),('first',750)]:
        w.click(q(GAPS+' [data-jump="'+label+'"]'))
        _snapshot(w,record,at,entry,label)
    # Use independent event marks with their original IDs. No cause is inferred from time order.
    for t in (800,850):
        p=record.at(t)['frame']['p2']['product']
        ids=[str(e['id']) for e in p.get('events',[]) if e.get('source_ms')==t and e.get('id') is not None]
        ensure(ids,'缺少同拍原始事件，不能用最近事件替代')
        event=('[...document.querySelectorAll("#t100-analysis [data-event-ms]")].find(n=>'
               'Number(n.dataset.eventMs)==='+str(t)+'&&n.dataset.eventId==='+json.dumps(ids[0])+')')
        w.click(event)
        _snapshot(w,record,t,entry,'event')
    seek(w,300)
    _snapshot(w,record,300,entry,'rewind')
    w.click(q(GAPS+' [data-jump="source"]'))
    _snapshot(w,record,200,entry,'source')
    picture(w,'motion-source-'+entry,run_id=record.run_id,ms=200)
    w.click(button(PANEL,'收起分析'))
    return pixels


def run(w, service, positions=None):
    ensure(not positions and not service.historical and getattr(service.catalog,'diagnostics',False)
           and not service.sessions and not service.actions.supported,'运动点验仅可进入只读工程诊断')
    row, = [r for r in service.get('/api/p2/report',{})['runs'] if r['slot']==4021]
    ensure(row['complete'] and row.get('recomputed') and row['engineering'] and row['passed'] is False,
           '需要 #4021 已结束的工程实录')
    record=service.catalog.get(row['run_id'])
    observed=[]
    for entry,width,height in [('report',1600,960),('playlist',1366,800)]:
        w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
        if entry=='report':
            gate(w,row)
        else:
            w.click(q('#t100-project-recordings button[data-run-id="'+record.run_id+'"]'))
        product_painted(w,record,row['at_ms'])
        if row['at_ms']!=300:
            seek(w,300)
            product_painted(w,record,300)
        observed.append(_check(w,record,entry))
        exit_player(w)
        print('MOTION_WINDOW_OK',entry,record.run_id,flush=True)
    ensure(not service.sessions and not service.actions.supported,'回放点验产生操作通道')
    return dict(slot=4021,run_id=record.run_id,openings=2,pixel_checks=observed,observations=16)
