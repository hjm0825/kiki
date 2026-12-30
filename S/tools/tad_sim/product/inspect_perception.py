"""Native, read-only check of S03-12 via both entry points and the real inset canvas."""
import json
import math

from P2.tests.native_review import button, q, seek
from .contract import ensure
from .inspect_trace import exit_player, gate
from .verify import append, picture, product_painted


INSET = '#t100-inset'


def _menu(w, opened):
    details = q(INSET+' details')
    if w.js(details+'.open') != opened:
        w.click(q(INSET+' details summary'))
    w.wait(details+'.open==='+json.dumps(opened))


def _toggle(w, key, checked):
    entry = q('[data-layer="mini-'+key+'"]')
    ensure(not w.js(entry+'.disabled'), '实收图层不可用 · '+key)
    if w.js(entry+'.checked') != checked:
        w.click(entry)
    w.wait(entry+'.checked==='+json.dumps(checked))


def _canvas(w, centres):
    return w.js("""(()=>{
      const c=document.querySelector('#t100-inset canvas'), b=c.getBoundingClientRect()
      const width=c.width,height=c.height,d=c.getContext('2d').getImageData(0,0,width,height).data
      const m=new DOMMatrix(JSON.parse(c.dataset.transform))
      const rgb=(x,y)=>{const i=4*(x+y*width);return d[i]*65536+d[i+1]*256+d[i+2]}
      const marked=%s.map(([x,y])=>{
        const p=m.transformPoint({x,y})
        for(let i=Math.floor(p.x)-2;i<=p.x+2;i++)for(let j=Math.floor(p.y)-2;j<=p.y+2;j++)
          if(i>=0&&i<width&&j>=0&&j<height&&rgb(i,j)===0xff7bc4)return true
        return false
      })
      let cells=0,unknown=0,cloud=0,rings=0,free=0
      for(let i=0;i<d.length;i+=4){
        if(d[i+3]!==255)continue
        const v=d[i]*65536+d[i+1]*256+d[i+2]
        if(v===0xff8b34)cells++
        if(v===0x505050||v===0x898989)unknown++
        if(v===0x202c3c)free++
        if(v===0xeeefff)cloud++
        if(v===0xff7bc4)rings++
      }
      const entries=Object.fromEntries([...document.querySelectorAll('#t100-inset [data-layer]')]
        .map(n=>[n.dataset.layer.slice(5),[n.checked,n.disabled,n.closest('label').innerText.trim()]]))
      const main=[...document.querySelectorAll('[data-layer^="main-"]')].map(n=>[n.dataset.layer,n.checked])
      const text=document.querySelector('#t100-inset output')
      return {...c.dataset,visible:b.width>0&&b.height>0&&b.right<=innerWidth&&b.bottom<=innerHeight,
        width,height,matrix:[m.a,m.b,m.c,m.d,m.e,m.f],marked,cells,unknown,free,cloud,rings,entries,main,
        output:text.textContent,path:document.querySelector('#t100-layers').dataset.path}
    })()""" % json.dumps(centres))


def _orientation(view, frame, yaw, heading):
    angle = (math.pi/2 if heading == 'front' else yaw) - frame['yaw']
    a,b,c,d,e,f = view['matrix']
    scale = float(view['zoom'])*min(view['width'],view['height'])/36
    u,v = math.cos(angle)*scale, -math.sin(angle)*scale
    x,y = frame['x'], frame['y']
    ensure(view['heading'] == heading and view['visible'] and
           max(abs(a-u),abs(b-v),abs(c-v),abs(d+u)) < 1e-4 and
           math.hypot(a*x+c*y+e-view['width']/2,b*x+d*y+f-view['height']/2) < .005,
           '主车后轴未居中或局地地图到 ENU 方向不符')


def _switches(w, centres, entry, record, t):
    _menu(w,True)
    for key in ('sGrid','prediction','cloud'):
        _toggle(w,key,True)
    all_on = _canvas(w,centres)
    for key in ('grid','sparse'):
        ensure(all_on['entries'][key][:2] == [False,True], 'S 原件替代了 P2 输入或模块地图')
    ensure('整图接收未核实' in all_on['entries']['grid'][2] and
           '不支持' in all_on['entries']['sparse'][2] and
           'S 传感栅格原件' in all_on['entries']['sGrid'][2] and
           'S 点云原件' in all_on['entries']['cloud'][2] and
           'P2 实收静态预测' in all_on['entries']['prediction'][2],
           '缺少逐层数据来源说明')
    picture(w,'perception-menu-'+entry,ms=t,run_id=record.run_id)
    evidence = {}
    for key,colour in [('sGrid','free'),('prediction','rings'),('cloud','cloud')]:
        _toggle(w,key,False)
        off = _canvas(w,centres)
        ensure(off[colour] == 0 < all_on[colour] and off['main'] == all_on['main'] and
               off['sensorMs'] == str(t) and off['path'] == all_on['path'] and
               all(off['entries'][k][0] for k in ('cloud','prediction','sGrid') if k != key),
               '关层后像素、时刻或主图联动异常 · '+key)
        if key == 'cloud':
            ensure(off['cells'] > 0 and off['free'] > 0 and off['unknown'] > 0,
                   '缺少占用、空闲或未知像素')
        evidence[key] = dict(on=all_on[colour],off=off[colour],occupied=off['cells'],unknown=off['unknown'])
        _toggle(w,key,True)
    _menu(w,False)
    append(w.work,'perception-switches.jsonl',dict(entry=entry,run_id=record.run_id,ms=t,changes=evidence))


def _inspect(w, record, entry, t, expected, first, last, heading, native, switches=False):
    if w.js(q('.native-viewports')+'.dataset.time') != str(t):
        seek(w,t)
    world = product_painted(w,record,t)
    frame = record.at(t)['frame']
    tracks = frame['p2']['input']['scene']['static_centres']['tracks']
    centres = [o['points'][0][1:3] for o in tracks]
    observed = [o['id'] for o in tracks]
    if switches:
        _switches(w, centres, entry, record, t)
    view = _canvas(w,centres)
    _orientation(view,frame,native,heading)
    ensure(view['sensorRun'] == record.run_id and view['sensorMs'] == str(t)
           and int(view['path']) == t//50+1,'实驶轨迹或感知时刻与回放不符')
    for key in ('grid','sparse'):
        ensure(view['entries'][key][:2] == [False,True],'无来源的 P2 栅格图层未禁用')
    if t in expected:
        carrier = record.at(first)['frame'] if t == first-50 else frame
        raw, = [s for s in carrier['observation']['s03_samples'] if s['expected_ms'] == t]
        event = '恢复' if t == last else '漏检' if t >= first else ''
        ensure(len(world['objects']) == 2 and len(observed) == (1 if event == '漏检' else 2)
               and observed == expected[t] == [str(i) for i in raw['ids']] and view['event'] == event,
               '世界真值、单墙漏检或恢复身份错误')
        ensure(view['sensor'] == view['prediction'] == 'ok' and view['sourceSha'] == raw['raw_sha256']
               and int(view['originals']) == raw['xyz_count'] and int(view['centres']) == len(centres)
               and all(view['marked']) and view['free'] > 0 and view['rings'] > 0 and view['cloud'] > 0
               and 'S 原件' in view['output'] and 'P2 静态预测' in view['output'],
               'S 归档原件或 P2 静态预测没有实际绘制')
    else:
        ensure(view['sensor'] == 'missing' and view['sourceSha'] == '' and view['event'] == ''
               and int(view['originals']) == -1 and view['cloud'] == view['free'] == view['cells'] == 0
               and all(view['entries'][k][:2] == [False,True] for k in ('cloud','sGrid'))
               and view['prediction'] == ('ok' if observed else 'empty')
               and int(view['centres']) == len(observed), '未采样时刻沿用了其他帧或丢失独立预测')
    result = dict(entry=entry,ms=t,run_id=record.run_id,ids=observed,truth=len(world['objects']),
                  **{k:view[k] for k in ('heading','sensor','event','prediction','sourceSha','originals',
                                         'centres','marked','free','rings','cloud','unknown','cells','output','path')})
    append(w.work,'perception.jsonl',result)
    return result


def run(w, service, positions=None):
    ensure(not positions and not service.historical and not service.sessions and not service.actions.supported
           and getattr(service.catalog,'diagnostics',False),'感知点验须从只读工程诊断入口进入')
    row, = service.get('/api/p2/report',{})['runs']
    ensure(row['complete'] and row.get('recomputed') and row['engineering'] and row['passed'] is False,
           '需有一条完整工程诊断实录')
    record = service.catalog.get(row['run_id'])
    case = record.manifest['condition']
    evidence = row['obligations']['events']['s03_readback']
    first = evidence['trigger_ms']
    last = first + 50*case['condition']['params']['drop_frames']
    expected = {r['ms']:r['ids'] for r in evidence['prediction_window']}
    ensure(case['condition']['cases'] == ['S03-12'] and first >= 100 and last+50 <= record.manifest['last_ms']
           and sorted(expected) == list(range(first-50,last+50,50)) and len(expected) == evidence['wall_samples'],
           '需有完整的单墙漏检窗口和预测实收原件')
    stamps = [first-50,*range(first,last+50,50),last+50,first-100,first,first-50]
    for entry,width,height in [('report',1600,960),('playlist',1366,800)]:
        w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
        if entry == 'report':
            gate(w,row)
        else:
            w.click(q('#t100-project-recordings button[data-run-id="'+record.run_id+'"]'))
        product_painted(w,record,row['at_ms'])
        for i,t in enumerate(stamps):
            if i in (1,len(stamps)-1):
                w.click(button(INSET,'车头朝上' if i == 1 else '与主图同向'))
            heading = 'front' if i in (0,len(stamps)-1) else 'map'
            yaw = service.replay_map(case['bundle_id']).frame(record.at(t))['ego'][2]
            result = _inspect(w,record,entry,t,expected,first,last,heading,yaw,i == 0)
            if i == 0 or t in (first,last,last+50) and i < len(stamps)-2:
                picture(w,'perception-'+entry+'-'+str(t),ms=t,run_id=record.run_id)
            print('PERCEPTION_FRAME_OK',entry,width,t,result['sensor'],result['prediction'],flush=True)
        exit_player(w)
    ensure(not service.sessions and not service.actions.supported,'只读感知点验不允许派发')
    return dict(slot=row['slot'],run_id=record.run_id,openings=2,observations=2*len(stamps),ticks=stamps)
