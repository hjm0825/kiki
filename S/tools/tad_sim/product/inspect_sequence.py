"""Two read-only entry points into the actual sequence, plus original seven-track playback."""
from P2.tests.native_review import q
from .contract import ensure
from .inspect_trace import exit_player
from .verify import append, inspect_record, picture, product_painted, report_row

BOX='#product-sequence-review'


def _surface(w,row,record):
    ident=row['run_id']
    w.wait(q(BOX)+'?.open')
    footer=q(BOX+' footer output')
    status=w.wait('(()=>{const s='+footer+'?.textContent;return s&&!s.startsWith("正在")&&s})()',timeout=60)
    ensure(w.js(q(BOX)+'.dataset.sequenceVerified')==ident,'原件核验失败 · '+status)
    header=w.js("""(root=>{
        const body=root.querySelector('section'), c=body.querySelector('canvas')
        const pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data
        const count=[0,0,0]
        for(let i=0;i<pixels.length;i+=4){
          if(pixels[i]===128&&pixels[i+1]===182&&pixels[i+2]===255)count[0]++
          if(pixels[i]===255&&pixels[i+1]===196&&pixels[i+2]===132)count[1]++
          if(pixels[i]===213&&pixels[i+1]===156&&pixels[i+2]===255)count[2]++
        }
        return {pixels:count,fit:[root,body,...body.querySelectorAll('.sequence-chart,.sequence-readout,.sequence-part')]
            .every(x=>x.scrollWidth<=x.clientWidth+1),
          links:[...body.querySelectorAll('[data-sequence-at]')].map(b=>[b.dataset.sequenceKey,Number(b.dataset.sequenceAt)]),
          cursor:Number(root.querySelector('[data-sequence-cursor]').dataset.sequenceCursor),
          verdict:body.querySelector('.sequence-status strong').textContent,
          parts:[...body.querySelectorAll('.sequence-part')].map(x=>x.innerText),
          sources:body.querySelector('.sequence-help').textContent}
        })("""+q(BOX)+')')
    proof=row['obligations']['events']['timed_follow']
    expected=proof['lead_segments'][1]['start_ms'] if proof['kind']=='curve' else proof['cycles'][0]['brake_ms']
    ensure(header['fit'] and header['verdict']==row['verdict'] and all(n>10 for n in header['pixels'])
           and ident in header['sources'] and row['evidence']['archive']['route.json'] in header['sources']
           and header['cursor']==expected,'跟车曲线、原判、版面或来源异常 · '+str(header)[:500])
    if proof['kind']=='curve':
        ensure(len(header['parts'])==1 and '主车 · 弯中' in header['parts'][0] and
               all([x,t] in header['links'] for x,t in [('前车入弯',20000),('前车出弯',43600),
                    ('主车入弯',proof['ego_segments'][1]['start_ms']),('主车出弯',proof['ego_segments'][2]['start_ms'])]),
               '弯前、弯中、出弯后入口不完整')
    else:
        ensure(len(header['parts'])==len(proof['cycles']),'停车周期遗漏或跨轮')
        for i,c in enumerate(proof['cycles']):
            for label,key in [('前车减速','brake_ms'),('前车零速','stop_ms'),('主车零速','ego_zero_ms'),
                              ('业务停稳','ego_stop_ms'),('C1 停稳','c1_stop_ms'),('前车起步','restart_ms'),
                              ('主车起步','ego_restart_ms')]:
                if c[key] is not None:
                    ensure([label,c[key]] in header['links'],'原始事件入口遗漏 · '+label)
            if c['restart_delay_ms'] is not None:
                ensure('主车首次移动延迟 '+str(c['restart_delay_ms'])+' ms' in header['parts'][i],'起步延迟不匹配')
    w.click(q(BOX+' canvas'))
    current=int(w.wait('(()=>{const v=Number('+q(BOX+' [data-sequence-cursor]')+
                       '.dataset.sequenceCursor);return v!=='+str(expected)+'&&v})()'))
    ensure(current%50==0 and 0<current<record.manifest['last_ms'],'曲线选择不在实录上')
    frame=record.at(current)['frame']
    ensure(frame['sim_ms']==current,'曲线选择没有对应原始帧')
    selected=w.js("""(d=>[...d.querySelectorAll('b')].map(x=>x.innerText))("""+
                  q(BOX+' [data-sequence-ms="'+str(current)+'"]')+')')
    control=frame['p2']['control']
    pair=('{:.6f} / {:.6f}'.format(frame['objects'][0]['speed'],frame['speed']))
    ensure(len(selected)==15 and selected[0]==pair and selected[9]==f"{control['target_speed']:.6f} m/s"
           and selected[12]==f"{frame['control']['source_ms']/1000:.3f} s",'选帧的实速、控制目标或施加来源不符')
    header.update(selected=selected,clicked_ms=current)
    return header


def _jump(proof,entry):
    report=entry=='report'
    if proof['kind']=='curve':
        return proof['ego_segments'][1]['start_ms'] if report else proof['lead_segments'][2]['start_ms']
    cycle=proof['cycles'][0] if report else proof['cycles'][-1]
    if cycle['restart_ms'] is not None:
        return cycle['restart_ms'] if report else cycle['ego_restart_ms']
    return cycle['ego_zero_ms'] if report else cycle['c1_stop_ms']


def run(w,service,positions=None):
    ensure(not positions and not service.historical and not service.sessions and not service.actions.supported
           and getattr(service.catalog,'diagnostics',False),'逐帧点验只读取已结束的工程实录')
    rows=service.get('/api/p2/report',{})['runs']
    selected=[r for r in rows if (r.get('obligations',{}).get('events',{}).get('timed_follow') or {}).get('kind')
              in ('curve','stop')]
    ensure(selected and len({r['run_id'] for r in selected})==len(selected),'没有完整跟车实录')
    checks=[]
    for row in selected:
        ident,n=row['run_id'],row['slot']
        proof=row['obligations']['events']['timed_follow']
        record=service.catalog.get(ident)
        links=None
        for entry,width,height in [('report',1600,960),('playlist',1200,720)]:
            w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
            host='#t100-p2-dialog' if entry=='report' else '#t100-project-recordings'
            action=q(host+' button[data-sequence-run="'+ident+'"]')
            if entry=='report':
                w.click(q('#t100-p2-report'))
                report_row(w,row,action)
            w.wait('!!'+action)
            w.click(action)
            shown=_surface(w,row,record)
            label=f'sequence-{n}-{entry}'
            picture(w,label+'-chart',run_id=ident,ms=shown['clicked_ms'])
            ensure(links is None or links==shown['links'],'两入口时序不同')
            links=shown['links']
            target=_jump(proof,entry)
            ensure(type(target) is int,'未取得该周期的实测事件，禁止代填时刻')
            button=q(BOX+' button[data-sequence-at="'+str(target)+'"]')
            w.js(button+'.scrollIntoView({block:"center"})')
            ensure(w.js("""(b=>{const r=b.getBoundingClientRect();return b.contains(
                     document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})("""+button+')'),
                   '跟车关键时刻按钮被遮挡')
            picture(w,label+'-events',run_id=ident,ms=target)
            w.click(button)
            w.wait('!'+q(BOX),timeout=60)
            view=product_painted(w,record,target)
            ensure(view['run_id']==ident and view['t']==target,'跳转后实录身份或时刻不符')
            picture(w,label+'-frame',view=view)
            append(w.work,'sequence-review.jsonl',dict(entry=entry,width=width,height=height,slot=n,
                   run_id=ident,at_ms=target,view=view,shown=shown))
            exit_player(w)
            checks.append(dict(entry=entry,slot=n,run_id=ident,ms=target))
            print('SEQUENCE_REVIEW_OK',n,entry,target,flush=True)
        w.call('Emulation.clearDeviceMetricsOverride')
    # The standard checks must also pass at the original verdict focus,
    # independently of the extra event links above.
    for index,row in enumerate(selected):
        inspect_record(w,service,row,index==0)
    ensure(not service.sessions and not service.actions.supported,'只读点验期间出现派发操作')
    return dict(slots=[r['slot'] for r in selected],results=checks,openings=len(checks)+2*len(selected))

