"""Q16.4 exercise real controls, read clock text and the existing canvas buffers only."""
from P2.tests.native_review import q, button
from .contract import ensure
from .verify import append, picture
from .inspect_camera import DIALOG, SLIDER, _key
from .inspect_comparison import CURVE, SIDES, UNITS, fixed, signed, stamp, frame

ALL = DIALOG+' .p2-window-plots'
CLOCK = DIALOG+' .p2-window-clock'
ADD = DIALOG+' select[aria-label="添加同窗曲线"]'
DEFAULT = ('speed','acceleration','jerk')
_READ = """(()=>{
 const d=document.querySelector('#product-window-dialog'),clock=d.querySelector('.p2-window-clock')
 const ruler=d.querySelector('.p2-window-steps input'),s=ruler.valueAsNumber,i=Number(clock.dataset.index)
 const read=c=>{
   if(c.hidden)return null
   const w=c.clientWidth,h=c.clientHeight,W=c.width,H=c.height
   if(w<=88||h<60||W<50||H<50)return false
   const b=c.getContext('2d').getImageData(0,0,W,H).data
   const pos=k=>(68+(w-88)*k/Number(ruler.max))*W/w
   const scan=(x,c)=>{
     let n=0
     for(let y=3;y<H-3;y++)for(let col=Math.floor(x)-2;col<=Math.ceil(x)+2;col++){
       const off=4*(W*y+col)
       if(b[off+3]>64&&c.every((a,j)=>Math.abs(b[off+j]-a)<7)){n++;break}
     }
     return n
   }
   return {w,h,W,H,kind:c.dataset.plot,s:Number(c.dataset.frameIndex),i:Number(c.dataset.readIndex),
           selected:scan(pos(s),[209,225,250]),hover:scan(pos(i),[67,223,198])}
 }
 return {s,i,kind:clock.dataset.kind,label:clock.textContent,field:d.querySelector('[aria-label="同窗实测曲线"]').value,
    clockVisible:[clock,ruler].every(e=>{
      const r=e.getBoundingClientRect(),area=d.querySelector('section').getBoundingClientRect()
      return r.top>=area.top-1&&r.bottom<=area.bottom+1&&r.width>0&&r.height>0&&
        document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===e
    }),
    fits:d.querySelector('section').scrollWidth<=d.querySelector('section').clientWidth+1,
    clocks:[...d.querySelectorAll('.p2-window-grid canvas')].map(c=>Number(c.dataset.frameIndex)),
    rows:[...d.querySelectorAll('.p2-window-plots article:not([hidden])')].map(a=>({
       key:a.dataset.curveField,zoom:a.dataset.zoomed,active:a.dataset.active,
       readings:Object.fromEntries([...a.querySelectorAll('[data-value]')].map(e=>
         [e.dataset.value,[e.textContent,e.dataset.missing,e.title]])),
       charts:[...a.querySelectorAll('canvas')].map(read)
    }))}
})()"""


def _selector(key, action=None, plot=None):
    node=ALL+' [data-curve-field="'+key+'"]'
    if plot:
        return node+' [data-plot="'+plot+'"]'
    return node+' [data-curve-action="'+action+'"]' if action else node


def _check(w,data,keys,active,selected,*,delta=False,solo=False,hover=None):
    state=w.js(_READ)
    i=selected if hover is None else hover
    kind='selected' if hover is None else 'hover'
    expected=('选中' if hover is None else '悬停')+' +'+stamp(i*50)
    values=[data['samples'][k][i] for k in SIDES]
    expected+=''.join('　'+k.upper()+' '+stamp(v['ms']) for k,v in zip(SIDES,values))
    ensure(state['fits'] and state['label']==expected and state['kind']==kind and state['s']==selected
           and state['i']==i and state['clocks']==[selected,selected] and state['field']==active
           and [row['key'] for row in state['rows']]==list(keys), '同钟、地图、排序或主图不符 · '+str({k:v for k,v in state.items() if k!='rows'}))
    if hover is not None:
        ensure(state['clockVisible'],'向下查看曲线时共用标尺或原始时钟被遮挡')
    for row in state['rows']:
        key=row['key']
        ensure(row['active']==str(active==key).lower() and row['zoom']==str(solo).lower(), '主图或放大标识错误')
        a,b=[f[key] for f in values]
        diff=b-a if a is not None and b is not None else None
        for name,v in (('p1',a),('p2',b),('delta',diff)):
            text,missing,title=row['readings'][name]
            raw=(signed if name=='delta' else fixed)(v)
            label='差值' if name=='delta' else name.upper()
            target=label+' '+raw+(' '+UNITS[key] if v is not None else '')
            ensure(text==target and missing==str(v is None).lower() and
                   (title==text if v is not None else bool(title)), '同刻实测、单位或差值错误 · '+str((key,name,target,text)))
        charts=row['charts']
        ensure(len(charts)==2 and bool(charts[1])==delta, '差值图显隐不同')
        for j,c in enumerate(charts[:1+int(delta)]):
            ensure(c and c['kind']==('delta' if j else 'pair') and c['s']==selected and c['i']==i
                   and c['selected']>=c['H']//3 and (not solo or c['h']>=162)
                   and (hover is None or c['hover']>=c['H']//7), '曲线未真实绘出共用白线或悬停虚线 · '+str((key,c)))
    return state


def exercise(w,data):
    current=0
    checks={}
    slot=str(data['slot'])
    w.click(button(DIALOG,'默认曲线'))
    checks['defaults']=_check(w,data,DEFAULT,'speed',current)
    w.js(q(CLOCK)+'.scrollIntoView({block:"center"})')
    _key(w,ADD,'End',35)
    plus=(*DEFAULT,'clearance')
    checks['added']=_check(w,data,plus,'clearance',current)
    w.click(q(_selector('clearance','up')))
    order=('speed','acceleration','clearance','jerk')
    checks['moved']=_check(w,data,order,'clearance',current)
    w.click(button(DIALOG,'显示差值曲线'))
    chart=_selector('acceleration',plot='pair')
    # Center this canvas, then choose a point away from the playhead so the
    # persisted selection and dashed preview are independently observable.
    box=w.js("""(c=>{c.scrollIntoView({block:"center"});const b=c.getBoundingClientRect()
      return {x:b.x,y:b.y+b.height/2,w:c.clientWidth}
    })("""+q(chart)+')')
    x=round(box['x']+68+(box['w']-88)*.34)
    w.call('Input.dispatchMouseEvent',type='mouseMoved',x=x,y=round(box['y']))
    w.wait(q(CLOCK)+'.dataset.kind==="hover"')
    cursor=w.js('Number('+q(CLOCK)+'.dataset.index)')
    end=data['window']['samples']-1
    ensure(0<cursor<end and abs(68+cursor*(box['w']-88)/end-(x-box['x']))<=2, '悬停时刻偏离真实指针')
    checks['hover']=_check(w,data,order,'clearance',current,delta=True,hover=cursor)
    picture(w,'curves-hover-'+slot)
    for kind,buttons in (('mousePressed',1),('mouseReleased',0)):
        w.call('Input.dispatchMouseEvent',type=kind,x=x,y=round(box['y']),button='left',buttons=buttons,clickCount=1)
    current=cursor
    checks['clicked']=_check(w,data,order,'acceleration',current,delta=True)
    frame(w,data,'plots-linked',current,'acceleration',delta=True,save=False)
    w.click(q(_selector('jerk','zoom')))
    checks['solo']=_check(w,data,('jerk',),'jerk',current,delta=True,solo=True)
    z=_selector('jerk',plot='delta')
    _key(w,z,'ArrowRight',39)
    current+=1
    checks['key']=_check(w,data,('jerk',),'jerk',current,delta=True,solo=True)
    frame(w,data,'plots-key',current,'jerk',delta=True,save=False)
    w.js(q(_selector('jerk'))+'.scrollIntoView({block:"center"})')
    picture(w,'curves-jerk-'+slot)
    w.click(q(_selector('jerk','zoom')))
    w.click(q(_selector('clearance','remove')))
    checks['removed']=_check(w,data,DEFAULT,'jerk',current,delta=True)
    w.click(button(DIALOG,'隐藏差值曲线'))
    w.click(button(DIALOG,'默认曲线'))
    _key(w,SLIDER,'Home',36)
    checks['restored']=_check(w,data,DEFAULT,'speed',0)
    w.js(q(DIALOG+' .p2-window-chart-area')+'.scrollIntoView({block:"start"})')
    ensure(w.js(_READ)['clockVisible'],'三行图的原始时钟或播放条被遮挡')
    picture(w,'curves-default-'+slot)
    w.js(q(DIALOG+' > section')+'.scrollTop=0')
    append(w.work,'comparison-curves.jsonl',dict(run_id=data['run_id'],p1_id=data['p1_id'],slot=data['slot'],checks=checks))
    return dict(stages=list(checks),cursor=cursor,samples=end+1)
