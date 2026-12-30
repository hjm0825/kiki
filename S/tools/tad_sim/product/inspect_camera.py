"""Q16.2 native input with independent canvas and recorded-position checks."""
import json
import math

from P2.tests.native_review import button, q
from .contract import ensure
from .verify import append, picture


DIALOG = '#product-window-dialog'
MODE = DIALOG+' select[aria-label="视角联动"]'
SLIDER = DIALOG+' .p2-window-steps input[type=range]'
PANES = DIALOG+' .p2-window-grid canvas'
ORDER = ('p1', 'p2')


def _key(w, selector, key, code):
    element=q(selector)
    ensure(w.js('(()=>{const e='+element+';e.focus({preventScroll:true});return document.activeElement===e})()'),
           '键盘焦点未落在视角或地图控件')
    for kind in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent',type=kind,key=key,code=key,windowsVirtualKeyCode=code)


def _view(w, mode, data, index=None):
    # The maps can be hidden or clipped even with correct camera metadata.
    info=w.js("""(()=>{
      const box=document.querySelector('#product-window-dialog'), area=box.querySelector('section').getBoundingClientRect()
      const index=box.querySelector('input[type=range]').valueAsNumber
      const maps=[...box.querySelectorAll('.p2-window-grid canvas')].map(c=>{
        const b=c.getBoundingClientRect(), x=b.x+b.width/2,y=b.y+b.height/2, a=c.dataset
        return {side:a.cameraSide,mode:a.cameraMode,frame:Number(a.frameIndex),x,y,w:c.clientWidth,h:c.clientHeight,cssWidth:b.width,cssHeight:b.height,
          pixels:Number(a.pxPerM),cx:Number(a.centerX),cy:Number(a.centerY),
          full:b.top>=area.top-1&&b.bottom<=area.bottom+1&&b.left>=area.left-1&&b.right<=area.right+1&&
            document.elementFromPoint(x,y)===c&&b.width>=80&&b.height>=80}
      })
      return {maps,index,clock:box.querySelector('section > p').textContent,
              label:[...box.querySelectorAll('.p2-window-grid>strong')].map(n=>n.textContent),
              playing:[...box.querySelectorAll('.p2-window-steps button')].some(n=>n.innerText==='暂停')}
    })()""")
    if index is None:
        index=info['index']
    ensure(info['index']==index and len(info['maps'])==len(info['label'])==2,
           '切换视角改变了时刻或地图数量')
    for side, view, label in zip(ORDER,info['maps'],info['label']):
        t=data['samples'][side][index]['ms']
        ensure(view['side']==side and view['mode']==mode and view['frame']==index and view['full']
               and f'{t/1000:.3f} s' in label and data[side+'_result'] in label
               and all(type(view[k]) in (float,int) and math.isfinite(view[k]) for k in ('cx','cy','pixels'))
               and view['pixels']>0, '视角裁切、来源时钟、判定或地图帧不一致 · '+str(view))
    return info


def _projection(w, data, index, info, expected):
    from .inspect_comparison import _PIXELS, check_pixels
    bounds=[]
    for j,(center_x,center_y,scale) in enumerate(expected):
        view=info['maps'][j]
        for k,value in [('cx',center_x),('cy',center_y),('pixels',scale)]:
            ensure(math.isclose(view[k],value,abs_tol=1e-6),'视野投影与独立计算不符 · '+k+' '+str((view[k],value)))
        f=data['samples'][ORDER[j]][index]
        own=dict(x=f['x'],y=f['y'])
        bounds.append(dict(x=center_x,y=center_y,spanX=(view['w']-24)/scale,spanY=(view['h']-36)/scale,
                           cars=[own if n==j else None for n in range(2)]))
    observed=w.js(_PIXELS.replace('__WINDOW_BOUNDS__',json.dumps(bounds,allow_nan=False)))
    check_pixels(observed,False)
    ensure(observed['index']==index,'检查主车像素期间游标意外偏移')
    return [c['centers'][i] for i,c in enumerate(observed['maps'])]


def _wheel(w, view):
    # Use an integer point off center: the wheel anchor must stay fixed in world coordinates.
    x,y=round(view['x'])+13,round(view['y'])-7
    w.call('Input.dispatchMouseEvent',type='mouseWheel',deltaX=0,deltaY=-120,x=x,y=y)
    canvas=q(PANES+'[data-camera-side="'+view['side']+'"]')
    w.wait('Number('+canvas+'.dataset.pxPerM)>'+str(view['pixels']),timeout=6)
    return _client_distance(view,x-view['x'],y-view['y'])


def _client_distance(view,dx,dy):
    # clientWidth/clientHeight are integral, CSS bounds may have a fractional pixel.
    return dx*view['w']/view['cssWidth'],dy*view['h']/view['cssHeight']


def _anchor(position,offset):
    x,y,s=position
    ax,ay=offset
    # Project the pointer onto the recorded plane before zoom, then invert at new scale.
    wx,wy=x+ax/s,y-ay/s
    return (wx-ax/(s*1.25),wy+ay/(s*1.25),s*1.25)


def _drag(w, view, dx, dy):
    x,y=round(view['x']),round(view['y'])
    w.call('Input.dispatchMouseEvent',type='mouseMoved',x=x,y=y)
    w.call('Input.dispatchMouseEvent',type='mousePressed',x=x,y=y,button='left',buttons=1,clickCount=1)
    w.call('Input.dispatchMouseEvent',type='mouseMoved',x=x+dx,y=y+dy,button='left',buttons=1)
    w.call('Input.dispatchMouseEvent',type='mouseReleased',x=x+dx,y=y+dy,button='left',buttons=0,clickCount=1)


def _landmark(w, data, info):
    # Match points of the same actual obstacle in both canvases, independent of
    # the vehicle checks. The translucent grey fill has a distinct RGB triplet.
    points=[]
    for o in data['obstacles']:
        for u,v in ((0,0),(0,.35),(.35,0),(-.35,0),(0,-.35)):
            a,b=u*o['length'],v*o['width']
            points.append([o['x']+a*math.cos(o['yaw'])-b*math.sin(o['yaw']),
                           o['y']+a*math.sin(o['yaw'])+b*math.cos(o['yaw'])])
    ensure(points,'同区域联动检查缺少真实障碍物')
    coords=[]
    for px,py in points:
        coords.append([[a['w']/2+(px-a['cx'])*a['pixels'],a['h']/2-(py-a['cy'])*a['pixels']] for a in info['maps']])
    landmark=w.js("""(xy=>{
      const images=[...document.querySelectorAll('#product-window-dialog .p2-window-grid canvas')].map(c=>
        ({c,image:c.getContext('2d').getImageData(0,0,c.width,c.height).data}))
      function painted([x,y],j){
        const {c,image}=images[j],cx=Math.round(x*c.width/c.clientWidth),cy=Math.round(y*c.height/c.clientHeight)
        for(let i=cx-4;i<=cx+4;i++)for(let r=cy-4;r<=cy+4;r++){
          if(i<0||r<0||i>=c.width||r>=c.height)continue
          const t=4*(r*c.width+i)
          if(Math.abs(image[t]-171)<7&&Math.abs(image[t+1]-186)<7&&Math.abs(image[t+2]-205)<7&&image[t+3]>65)
            return true
        }
        return false
      }
      return xy.find(pair=>pair.every(painted))||null
    })("""+json.dumps(coords,allow_nan=False)+')')
    ensure(landmark and math.dist(*landmark)<1,'两窗同一障碍物投影或实际像素不符')
    return landmark


def exercise(w,data):
    from .inspect_comparison import bounds_for
    # Read through the user's slider; never set a camera or player state directly.
    w.click(q(SLIDER))
    index=w.js(q(SLIDER)+'.valueAsNumber')
    ensure(0<index<data['window']['samples']-1,'无法选定中间帧')
    # Center-scrolling the slider may hide the cameras. Restore the section, not the clock.
    w.js(q(DIALOG+' > section')+'.scrollTop=0')
    initial=_view(w,'follow',data,index)
    step=initial['maps']
    w0=min(v['w'] for v in step)
    h0=min(v['h'] for v in step)
    scale=min((w0-24)/20,(h0-36)/10)
    follow=[(data['samples'][k][index]['x'],data['samples'][k][index]['y'],scale) for k in ORDER]
    checks={'follow':_projection(w,data,index,initial,follow)}
    _wheel(w,step[0])
    zoomed=_view(w,'follow',data,index)
    checks['synchronous_zoom']=_projection(w,data,index,zoomed,[(x,y,s*1.25) for x,y,s in follow])
    picture(w,'camera-follow-'+str(data['slot']))
    _key(w,PANES,'Home',36)
    _key(w,MODE,'ArrowDown',40)
    linked=_view(w,'linked',data,index)
    rect=bounds_for(data,index,False,False,layer='actual')[0]
    scale=min((w0-24)/rect['spanX'],(h0-36)/rect['spanY'])
    world=(rect['x'],rect['y'],scale)
    checks['linked']=_projection(w,data,index,linked,[world]*2)
    checks['landmark_before']=_landmark(w,data,linked)
    dx,dy=12,5
    _drag(w,linked['maps'][0],dx,dy)
    shared=_view(w,'linked',data,index)
    dx,dy=_client_distance(linked['maps'][0],dx,dy)
    moved=(world[0]-dx/scale,world[1]+dy/scale,scale)
    checks['drag']=_projection(w,data,index,shared,[moved]*2)
    checks['landmark_after']=_landmark(w,data,shared)
    ensure(all(math.dist([a+dx,b+dy],v)<1 for (a,b),v in zip(checks['landmark_before'],checks['landmark_after'])),
           '拖移未同步到同一地标')
    picture(w,'camera-linked-'+str(data['slot']))
    cursor=_wheel(w,shared['maps'][1])
    zoom=_view(w,'linked',data,index)
    checks['linked_zoom']=_projection(w,data,index,zoom,[_anchor(moved,cursor)]*2)
    _key(w,PANES,'Home',36)
    _key(w,MODE,'ArrowDown',40)
    free=_view(w,'independent',data,index)
    rects=bounds_for(data,index,False,False)
    separate=[(r['x'],r['y'],min((w0-24)/r['spanX'],(h0-36)/r['spanY'])) for r in rects]
    checks['independent']=_projection(w,data,index,free,separate)
    cursor=_wheel(w,free['maps'][1])
    right=PANES+'[data-camera-side="p2"]'
    _key(w,right,'ArrowRight',39)
    changed=_view(w,'independent',data,index)
    x,y,s=_anchor(separate[1],cursor)
    checks['right_only']=_projection(w,data,index,changed,[separate[0],(x+24/s,y,s)])
    ensure(free['maps'][0]==changed['maps'][0] and not changed['playing'],'独立视角误改左窗或开始播放')
    picture(w,'camera-independent-'+str(data['slot']))
    _key(w,right,'Home',36)
    _key(w,MODE,'Home',36)
    reset=_view(w,'follow',data,index)
    checks['restored']=_projection(w,data,index,reset,follow)
    w.click(button(DIALOG,'播放'))
    w.wait(q(SLIDER)+'.valueAsNumber>'+str(index))
    # Capture before/after the actual select change in the same renderer turn so
    # naturally advancing playback cannot be mistaken for a camera-induced seek.
    w.js("""(()=>{
      const mode=document.querySelector('#product-window-dialog select[aria-label="视角联动"]')
      const read=()=>[document.querySelector('#product-window-dialog input[type=range]').valueAsNumber,
        document.querySelector('#product-window-dialog .p2-window-steps button').textContent]
      let before
      mode.addEventListener('change',()=>{before=read()},{once:true,capture:true})
      mode.addEventListener('change',()=>{mode.dataset.changeAudit=JSON.stringify([before,read()])},{once:true})
    })()""")
    _key(w,MODE,'ArrowDown',40)
    playing=_view(w,'linked',data)
    transition=json.loads(w.wait(q(MODE)+'.dataset.changeAudit'))
    ensure(playing['playing'] and playing['index']>index and transition[0]==transition[1]
           and transition[0][1]=='暂停','播放中切换视角改变进度或暂停状态')
    w.click(button(DIALOG,'暂停'))
    _key(w,MODE,'Home',36)
    _key(w,SLIDER,'Home',36)
    restored=_view(w,'follow',data,0)
    ensure(all(v['clock']==initial['clock'] for v in (linked,free,changed,playing,restored))
           and not restored['playing'],'视角切换改变了事件对齐或恢复状态')
    info=dict(run_id=data['run_id'],slot=data['slot'],index=index,mode_change=transition,
              views=dict(initial=initial,zoomed=zoomed,shared=shared,independent=changed,playing=playing),
              checks=checks)
    append(w.work,'camera-checks.jsonl',info)
    return dict(index=index,checks=checks,mode_change=transition)
