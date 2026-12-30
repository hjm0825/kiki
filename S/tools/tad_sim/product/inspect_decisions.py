"""Q16.5 original decision fields, unavailable channels and two-clock pixel checks."""
from P2.tests.native_review import q
from .author import native_select
from .contract import ensure
from .inspect_camera import DIALOG, SLIDER, _key
from .inspect_comparison import stamp, frame
from .verify import append, picture

PANEL=DIALOG+' .p2-decision-panel'
MOTION=DIALOG+' [data-window-tab=motion]'
DECISION=DIALOG+' [data-window-tab=decision]'
LANES=('scene','perception','nav','gp','ld','lp','control')
FILTER=DIALOG+' select[aria-label="筛选决策模块"]'
_STATE="""(()=>{
  const host=document.querySelector('#product-window-dialog'), p=host.querySelector('.p2-decision-panel')
  const s=Number(p.dataset.index),a=Number(p.dataset.from),b=Number(p.dataset.to)
  const cursor=c=>{
    const w=c.width,h=c.height
    if(!w||!h)return false
    const data=c.getContext('2d').getImageData(0,0,w,h).data
    const pos=(2+(s-a)*(c.clientWidth-4)/(b-a))*w/c.clientWidth
    let n=0,drawn=0,diffs=0
    for(let i=0;i<data.length;i+=4){
      if(data[i+3]<80)continue
      const red=data[i],green=data[i+1],blue=data[i+2]
      if(Math.abs((i/4%w)-pos)<=2&&Math.min(red,green,blue)>245)n++
      if((blue>150&&red<100&&green>80)||(red>155&&green>80&&blue<100))drawn++
      if(Math.abs(red-221)<6&&Math.abs(green-170)<6&&Math.abs(blue-255)<6)diffs++
    }
    return {n,drawn,diffs,h,w,selected:Number(c.dataset.frameIndex),side:c.dataset.decisionSide,
       from:Number(c.dataset.from),to:Number(c.dataset.to)}
  }
  const rows=[...p.querySelectorAll('[data-decision-lane]:not([hidden])')].map(r=>({
    lane:r.dataset.decisionLane,status:r.dataset.comparison,
    values:[...r.querySelectorAll('.p2-decision-value')].map(v=>[v.dataset.valid,v.textContent]),
    plots:[...r.querySelectorAll('canvas')].map(cursor)
  }))
  const t=host.querySelector('.p2-decision-clock'),lim=t.getBoundingClientRect()
  return {rows,s,a,b,label:t.textContent,
    visible:document.elementFromPoint(lim.x+lim.width/2,lim.y+lim.height/2)===t,
    select:host.querySelector('.p2-window-steps input').valueAsNumber,
    maps:[...host.querySelectorAll('.p2-window-grid canvas')].map(c=>Number(c.dataset.frameIndex)),
    fits:host.querySelector('section').scrollWidth<=host.querySelector('section').clientWidth+1,
    traces:p.querySelectorAll('details[data-decision-stage]').length,
    isolated:!p.hidden&&host.querySelector('[data-window-tab=decision]').getAttribute('aria-selected')==='true'
      &&host.querySelector('.p2-window-plots').clientHeight===0&&host.querySelector('.p2-window-plot-tools').clientHeight===0}
})()"""


def _check(w,data,index,expected=LANES):
    r=w.js(_STATE)
    t=[data['samples'][k][index]['ms'] for k in ('p1','p2')]
    label='+'+stamp(index*50)+'　P1 '+stamp(t[0])+'　P2 '+stamp(t[1])
    ensure(r['s']==r['select']==index and r['maps']==[index,index] and r['label']==label and r['isolated']
           and r['fits'] and r['traces']==6 and r['a']<=index<=r['b'] and
           [v['lane'] for v in r['rows']]==list(expected),
           '决策时钟、双侧地图、筛选或可见范围不符 · '+str({k:v for k,v in r.items() if k!='rows'}))
    for row in r['rows']:
        lane=row['lane']
        ensure(len(row['plots'])==len(row['values'])==2, '决策轨道缺少一侧')
        for side,c,(valid,value) in zip(('p1','p2'),row['plots'],row['values']):
            ensure(c and c['side']==side and c['selected']==index and c['from']==r['a'] and c['to']==r['b']
                   and c['n']>=c['h']//2 and c['w']>=100, '决策轨道没有绘出选中帧 · '+str((lane,c)))
            if lane in ('control','scene','nav') or (lane=='perception' and index>0):
                ensure(valid=='false' and value.startswith('数据缺失') and row['status']=='missing','无记录的轨道冒用实收')
            if lane in ('control','scene','nav'):
                ensure(c['drawn']==0,'整条缺失轨道仍绘出实收段')
            if lane=='perception' and index==0:
                ensure(valid=='true' and row['status']=='aligned' and '、'.join(data['window']['objects']) in value,
                       '首次实收的对齐目标不符')
            if valid=='true' and lane in ('ld','lp','gp'):
                ensure(c['drawn']>0,'可用时段没有绘制 · '+str((lane,side,c)))
            if lane in ('ld','lp') and valid=='true':
                raw=data['samples'][side][index][lane]
                ensure(str(raw['state']) in value and str(int(raw['source_ms']))+' ms' in value,
                       '决策原字段或来源时间与同窗不符')
    return r


def _action(w,kind):
    w.click(q(DIALOG+' [data-decision-action="'+kind+'"]'))


def _detail(w,data,stage,index):
    target=PANEL+' details[data-decision-stage="'+stage+'"]'
    if not w.js(q(target)+'.open'):
        w.click(q(target+' > summary'))
    w.wait(q(target+' pre')+'?.textContent')
    result=w.js('[...'+q(target)+'.querySelectorAll("pre")].map(e=>JSON.parse(e.textContent))')
    ensure(len(result)==2,'原始字段缺少一侧')
    for side,raw in zip(('p1','p2'),result):
        f=data['samples'][side][index]
        ensure(raw['run_id']==(data['p1_id'] if side=='p1' else data['run_id']) and raw['sim_ms']==f['ms'],
               '字段证据串入另一运行或观察时刻')
        if stage in ('ld','lp'):
            record=dict(f[stage])
            if isinstance(record.get('reason'),str) and not record['reason'].strip():record['reason']=None
            ensure(raw['record']==record, '原始决策字段错配 · '+str((side,stage,raw['record'],f[stage])))
        elif stage=='control':
            ensure(all(raw[k] is None for k in ('request','applied','receipt')),'控制请求或施加字段伪造')
        elif stage=='response':
            ensure(all(raw[k]==f[k] for k in ('speed','acceleration','jerk','clearance')),'同钟实测响应不同')
    return result


def exercise(w,data):
    checks={}
    slot=str(data['slot'])
    end=data['window']['samples']-1
    w.click(q(DECISION))
    w.wait(q(PANEL)+'.dataset.index==="0"')
    checks['start']=_check(w,data,0)
    ensure(w.js('''[...document.querySelectorAll("#product-window-dialog .p2-decision-row canvas")].every(c=>{
      const r=c.getBoundingClientRect()
      return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===c
    })'''),'切换页签后决策轨道被工具栏遮挡')
    ensure(checks['start']['visible'],'决策时钟被遮挡')
    picture(w,'decision-lanes-'+slot)
    _action(w,'differences')
    checks['first_difference']=_check(w,data,0,tuple(k for k in LANES if k!='perception'))
    line=PANEL+' [data-decision-lane=lp] canvas[data-decision-side=p2]'
    _key(w,line,'ArrowRight',39)
    checks['unknown_visible']=_check(w,data,1)
    _action(w,'differences')
    native_select(w,FILTER,'lp')
    checks['lp_only']=_check(w,data,1,('lp',))
    w.click(q(line))
    cursor=w.js(q(SLIDER)+'.valueAsNumber')
    ensure(abs(cursor-end/2)<6,'决策点击位置与同窗样本不匹配 · '+str((cursor,end)))
    _action(w,'in')
    checks['zoomed']=_check(w,data,cursor,('lp',))
    ensure(checks['zoomed']['b']-checks['zoomed']['a']==end//2,'决策放大范围错误')
    _action(w,'reset')
    native_select(w,FILTER,'all')
    checks['restored']=_check(w,data,cursor)
    ensure(checks['restored']['b']-checks['restored']['a']==end,'决策全窗范围错误')
    raw={s:_detail(w,data,s,cursor) for s in ('scene','perception','ld','lp','control','response')}
    ensure(all(v['first_received_objects'] is None for v in raw['perception']),'首次实收冒充后续感知')
    target=PANEL+' details[data-decision-stage=lp]'
    for side in ('first','last'):
        w.click(q(target+' article:'+side+'-of-type details > summary'))
    w.js(q(target)+'.scrollIntoView({block:"center"})')
    ensure(w.js('[...'+q(target)+'.querySelectorAll("pre")].every(p=>p.tabIndex===0&&p.clientHeight>0'
                '&&p.clientHeight<innerHeight/2&&(p.scrollHeight<=p.clientHeight||getComputedStyle(p).overflowY==="auto"))'),
           '原始轨迹过长，无法在对应两列独立查看')
    picture(w,'decision-fields-'+slot)
    source=None
    for lane in ('lp','ld'):
        for side in ('p2','p1'):
            t=data['samples'][side][cursor][lane].get('source_ms')
            rows=[i for i,r in enumerate(data['samples'][side]) if t==r['ms']]
            control=PANEL+' [data-decision-source="'+side+'-'+lane+'-state"]'
            if rows and rows[0]<cursor and w.js('!'+q(control)+'.disabled'):
                source=dict(lane=lane,side=side,ms=t,index=rows[0])
                w.click(q(control))
                break
        if source:break
    ensure(source,'缺少可跳转的较早来源时刻')
    selected=source['index']
    checks['source']=_check(w,data,selected)
    _detail(w,data,source['lane'],selected)
    w.click(q(MOTION))
    w.js(q(DIALOG+' > section')+'.scrollTop=0')
    frame(w,data,'decision-return',selected,'speed',save=False)
    _key(w,SLIDER,'Home',36)
    append(w.work,'comparison-decisions.jsonl',dict(run_id=data['run_id'],p1_id=data['p1_id'],
           slot=data['slot'],checks=checks,raw=raw,source=source))
    return dict(stages=list(checks),cursor=cursor,source=source,samples=end+1)
