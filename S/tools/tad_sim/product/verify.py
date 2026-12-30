"""Operate the actual Electron controls on private Xvfb, verify raw observations, retain evidence."""

import hashlib
import json
from pathlib import Path
import time

from P2.tests.native_review import Window, button, q, seek, painted, analysis

from .contract import ensure


def append(work, filename, value):
    with (work/filename).open('a') as out:
        print(json.dumps(value, ensure_ascii=False, allow_nan=False), file=out, flush=True)


def picture(w, name, **properties):
    w.screenshot(name)
    f = w.work/(name+'.png')
    append(w.work, 'screens.jsonl', dict(name=f.name, sha256=hashlib.sha256(f.read_bytes()).hexdigest(),
          width=w.js('window.innerWidth'), height=w.js('window.innerHeight'), **properties))



def placement_check(w):
    chosen='[...document.querySelectorAll("#product-intervention summary")].find(n=>n.textContent==="障碍物投放与移除")'
    w.click(chosen)
    for name,value in [('x','5'),('y','0'),('width','1'),('length','2'),('height','1')]:
        field=q('#product-intervention input[name="'+name+'"]')
        w.click(field)
        w.call('Input.insertText',text=value)
    output=q('#product-intervention details output')
    label=w.wait(output+'?.textContent.includes("中心")&&'+output+'.textContent',6)
    ensure('7.768 m' in label, '手动预览与 T100 车体前缘不符 '+label)
    picture(w,'placement',status='仅预览',observed=label)
    w.click(button('#product-intervention','地图直接放置'))
    w.wait('!!'+q('#product-placement-preview'))
    w.call('Input.dispatchMouseEvent',type='mouseMoved',x=560,y=322)
    w.call('Input.dispatchMouseEvent',type='mouseWheel',x=560,y=322,deltaX=0,deltaY=-1)
    w.wait('Math.abs('+q('#product-intervention input[name="yaw"]')+'.valueAsNumber)>0',5)
    picture(w,'map-preview', status='以原生坐标预览，不提交')
    w.call('Input.dispatchKeyEvent',type='keyDown',key='Escape',code='Escape',windowsVirtualKeyCode=27)
    w.call('Input.dispatchKeyEvent',type='keyUp',key='Escape',code='Escape',windowsVirtualKeyCode=27)
    w.wait('!'+q('#product-placement-preview'),5)
    ensure(w.js('!!'+q('#product-intervention')), '取消投放不应关闭干预面板')

def inspect_controls(w, mode, shot, preview=False):
    w.click(button('#t100-decision', mode))
    w.wait(q('#product-intervention')+'?.open')
    ensure(w.js("[...document.querySelectorAll('#product-intervention [data-operation]')].every(x=>x.disabled)") and
           w.js("document.querySelectorAll('#product-intervention [data-operation]').length") > 0, '只读页面暴露执行入口')
    if shot:
        picture(w, shot, status='只读复核', mode=mode)
    if preview and mode == '运行干预':
        placement_check(w)
    w.click(q('#product-intervention .p2-close'))
    w.wait('!'+q('#product-intervention'))


def product_painted(w, run, t):
    """Compare the actual TAD model and its rendered layers with this recording."""
    w.wait(q('#t100-decision.p2')+'?.dataset.run==='+json.dumps(run.run_id)+' && '+
           q('.native-viewports')+'?.dataset.time==='+json.dumps(str(t)))
    observed = w.js("""(async()=>{
      const root=document.querySelector('#t100-layers')
      const scene=t100Native.player.wrapper.playerScene
      const p=await (await fetch('http://127.0.0.1:8786/api/runs/'+%s+'/frame?native=1&sim_ms='+%d)).json()
      const xyz=(a,b)=>scene.hadmap.ct.lonlat2xyz(a,b,0)
      const error=(m,pos)=>Math.hypot(m.position.x-pos[0],m.position.y-pos[1])
      const ego=scene.egoMap.get('1')?.model
      const boxes=scene.scene.children.filter(m=>m.userData?.recordedObjectId!=null)
      const actors=[...scene.trafficVMap,...scene.trafficPMap,...scene.trafficOMap]
      const objects=p.native.objects.map(o=>{
        const m=boxes.find(b=>String(b.userData.recordedObjectId)===String(o.id))||
          actors.find(([id])=>String(id)===String(o.native_id??o.id))?.[1]?.model
        return {id:o.id,observed:!!m?.visible,error:m?error(m,xyz(o.lon,o.lat)):null}
      })
      const canvas=root.querySelector('canvas')
      const pixels=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data
      let lp=0
      for(let i=0;i<pixels.length;i+=4)if(pixels[i]===56&&pixels[i+1]===237&&pixels[i+2]===193&&pixels[i+3]>0)lp++
      return {run_id:root.dataset.run,t:Number(root.dataset.time),status:p.status,visible:!!ego?.visible,objects,
        error_m:ego?error(ego,xyz(...p.native.ego)):null,lp_pixels:lp,lp:p.native.trajectory.length,
        gp:p.native.gp?.length||0,labels:[...document.querySelectorAll('#t100-decision [data-module] summary')]
          .map(n=>n.textContent),context:p.frame.p2.context,decision:p.frame.p2.decision?.origin}
    })()""" % (json.dumps(run.run_id), t))
    frame = run.at(t)['frame']
    raw = frame['p2']
    ensure(observed['run_id'] == run.run_id and observed['context'] == raw['context'] and
           observed['t'] == frame['sim_ms'] == t and observed['status'] == 'ok', '实际画面与录制帧不一致')
    ensure(observed['visible'] and observed['error_m'] is not None and observed['error_m'] < .02, '实车模型不可见或错位')
    ensure(len(observed['objects']) == len(frame['objects']) and all(o['observed'] and o['error'] is not None
           and o['error'] < .02 for o in observed['objects']), '实际障碍物不可见或错位')
    ensure(observed['lp'] == len(frame['trajectory']) and bool(observed['gp']) == raw['gp']['ok'],
           'GP 路线或 LP 轨迹缺失')
    if abs(frame.get('speed') or 0) > .1 and frame['trajectory'] and ((raw.get('decision') or {}).get('trajectory') or {}).get('behavior') != 'stop':
        ensure(observed['lp_pixels'] > 0, '轨迹未实际绘制')
    return observed


def moving_checks(w, run, selected):
    """Seek an actually moving frame and verify trajectory pixels, cameras and analysis."""
    first, last = (int(run.listing()[k]) for k in ('first_ms','last_ms'))
    t = None
    for part in (0.5,0.25,0.75,0.1,0.9):
        sample = first + int((last-first)*part//50)*50
        frame = run.at(sample).get('frame')
        if frame and frame.get('trajectory') and abs(frame.get('speed') or 0) > .1:
            t = sample
            break
    if t is None:
        append(w.work,'motion.jsonl',dict(run_id=run.run_id,reason='抽查帧没有带轨迹的行驶时刻，未验证行驶图层'))
        return
    prefix='slot-'+str(run.manifest['snapshot']['p2_product']['slot'])+'-'
    seek(w,t)
    observed=product_painted(w,run,t)
    ensure(observed['lp'] and observed['lp_pixels'], '行驶期轨迹像素缺失')
    picture(w,prefix+'moving',run_id=run.run_id, ms=t, observation=observed)
    for label,mode in [('自由视角','free'),('全局路线','route'),('返回主车','follow')]:
        w.click(button('#t100-layers',label))
        w.wait(q('#t100-layers')+'.dataset.camera==='+json.dumps(mode))
        ensure(w.js(q('#t100-layers')+'.dataset.time')==str(t),'相机切换改变了回放时刻')
        if mode=='route':
            picture(w,prefix+'route',run_id=run.run_id,ms=t)
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    try:
        w.wait('innerWidth===1600&&innerHeight===960')
        head='[...document.querySelectorAll("#t100-decision summary")].find(n=>n.textContent.startsWith("模块回执"))'
        w.click(head)
        w.click(q('#t100-decision [data-module=lp] summary'))
        w.wait(q('#t100-decision [data-module=lp] p')+'?.textContent.includes("P2.0.0")')
        picture(w,prefix+'modules',run_id=run.run_id,ms=t)
        w.click(head)
        w.click(button('#t100-decision','时间线与证据'))
        w.wait(q('#t100-analysis canvas')+'?.height>240')
        w.wait(q('#t100-analysis section')+'?.textContent.includes("跨模块追溯")')
        w.click(button('#t100-analysis','展开'))
        setting=q('#t100-analysis details summary')
        w.click(setting)
        picker=q('#t100-analysis details select')
        for metric in ('target','maximum','lp_ms'):
            w.js(picker+'.value='+json.dumps(metric))
            w.click(button('#t100-analysis','添加'))
        w.click(setting)
        hint=w.wait("""[...document.querySelectorAll('#t100-analysis output')].find(n=>
           n.textContent.includes('Jerk')&&n.textContent.includes('目标速度')&&n.textContent.includes('LP 耗时'))?.textContent""")
        picture(w,prefix+'curves',run_id=run.run_id,ms=t,values=hint)
        w.click(button('#t100-analysis','上一帧'))
        w.wait(q('#t100-layers')+'.dataset.time==='+json.dumps(str(t-50)))
        w.click(button('#t100-analysis','下一帧'))
        w.wait(q('#t100-layers')+'.dataset.time==='+json.dumps(str(t)))
        w.click(button('#t100-analysis','还原'))
        w.click(button('#t100-analysis','收起分析'))
        append(w.work,'motion.jsonl',dict(run_id=run.run_id,ms=t,view=observed,curves=hint))
    finally:
        w.call('Emulation.clearDeviceMetricsOverride')
    seek(w,selected)


def report_row(w, row, action, historical=False):
    """Use the visible report search for rows beyond page one and independent failures."""
    if historical:
        w.wait('!!'+action)
        return
    dialog='#t100-p2-dialog'
    w.wait('!!'+q(dialog+' tbody'))
    if not w.js('!!'+action) or row.get('focus_frame') and row.get('passed') is False:
        field=q(dialog+' input[type="search"]')
        w.click(field)
        w.call('Input.insertText',text='#'+str(row['slot']))
        w.wait('!!'+action+' && document.querySelectorAll("#t100-p2-dialog tbody tr").length===1')
    w.wait('!!'+action)
    if row.get('focus_frame') is None:
        return
    location=action+'.closest("tr")'
    panel=location+'.querySelector(".p2-observation")'
    display=w.wait(panel+'?.innerText')
    ensure(int(w.js(panel+'.dataset.focus'))==row['at_ms'] and
           '本拍指令' in display and '实际施加' in display and '地图 X' in display,'缺少定位帧的控制及坐标')
    if row.get('passed') is False:
        picture(w,'finding-'+str(row['slot']),run_id=row['run_id'],ms=row['at_ms'])
    more='[...'+location+'.querySelectorAll("summary")].find(n=>n.textContent==="运行编号与原始指标")'
    w.click(more)
    raw=json.loads(w.wait('('+more+').parentNode.querySelector("pre")?.textContent'))
    for key in ('run_id','slot','case_id','condition_hash','evidence','focus_frame','safety','passed','metrics','findings'):
        ensure(raw[key]==row[key],'报告展开内容不一致 · '+key)
    w.click(more)
    append(w.work,'findings.jsonl',dict(run_id=row['run_id'],slot=row['slot'],focus=row['focus_frame'],
           shown=display,metrics=len(row['metrics']),reason=row['reason'],verdict=row['verdict'],passed=row['passed'],
           safety=row['safety'],archive=row['evidence']['archive']))


def marker_evidence(ident, summary, data, shown):
    ensure(ident==data['run_id']==summary['run_id']==shown['run'] and
           data['frames']==summary['frame_count']==shown['frames'] and
           len(data['trace'])==shown['trace'], '原生回放全程事件索引来源或帧数不符')
    source=list(data['markers'])
    decel=summary.get('deceleration') or {}
    if decel.get('status')=='event':
        source.append(dict(sim_ms=decel['sim_ms'],name='首次减速'))
    groups={}
    for event in source:
        t=event['sim_ms']
        ensure(type(t) in (int,float) and 0<=t<=summary['last_ms'] and t%50==0,
               '事件时刻超出实录范围或未对齐')
        groups.setdefault(t,[]).append(event['name'])
    options=shown['options']
    ensure([x[0] for x in options]==sorted(groups) and
           all(label.endswith(' '+'、'.join(groups[t])) for t,label in options),
           '原生事件菜单时刻或事件名称与录制不一致')
    digest=lambda rows:hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,
                                                  allow_nan=False).encode()).hexdigest()
    return dict(run_id=ident,frames=data['frames'],markers=len(data['markers']),
                trace=len(data['trace']),options=len(options),first_ms=options[0][0] if options else None,
                last_ms=options[-1][0] if options else None,menu_sha256=digest(options),
                trace_sha256=digest(data['trace']),markers_sha256=digest(data['markers']))


def verify_index(w,service,run,row,entry):
    # Wait for an actual rendered selector. A visible vehicle alone does not prove a ready index.
    ident=run.run_id
    menu=q('#t100-history #t100-marker')
    w.wait(menu+'?.dataset.indexRun==='+json.dumps(ident),timeout=90)
    shown=w.js("""(()=>{const node=%s
        return {run:node.dataset.indexRun,frames:Number(node.dataset.indexFrames),
          trace:Number(node.dataset.traceCount),
          options:[...node.options].slice(1).map(o=>[Number(o.value),o.textContent])}})()"""%menu)
    summary,data=service.catalog.replay_index(ident)
    proof=marker_evidence(ident,summary,data,shown)
    append(w.work,'markers.jsonl',dict(proof,slot=row['slot'],entry=entry,menu=shown['options']))
    return proof


def inspect_record(w, service, row, first):
    ident = row['run_id']
    run = service.catalog.get(ident)
    check = painted if service.historical else product_painted
    entries = {}
    for entry in ('report', 'playlist'):
        if entry == 'report':
            w.click(q('#t100-p2-report'))
            action=q('#t100-p2-dialog button[data-p2-run="'+ident+'"]')
            report_row(w,row,action,service.historical)
            if first:
                picture(w, 'report', source=service.catalog.state.name)
            at=int(w.js(action+'.dataset.at'))
            ensure(w.js(action+'.disabled') is False and
                   w.js(action+".closest('tr').cells[1].querySelector('small').dataset.recording") == 'complete',
                   '完整录制没有可用入口')
            if row.get('at_ms') is not None:
                ensure(at == row['at_ms'], '报告定位与实际判定时刻不符')
        else:
            action=q('#t100-project-recordings button[data-run-id="'+ident+'"]')
            if not service.historical:
                ensure(int(w.js(action+'.dataset.at'))==at,'播放列表首次打开时刻与报告不符')
            if row.get('focus_frame'):
                ensure(w.js(action+'.dataset.verdict')=='报告'+row['verdict'],'播放列表遗漏正式判定')
        w.click(action)
        first_ms = run.listing()['first_ms']
        ensure(type(first_ms) in (int, float) and first_ms == int(first_ms), '录制起始时刻无效')
        first_ms = int(first_ms)
        direct=entry=='report' or not service.historical
        data = check(w, run, at if direct else first_ms)
        if not direct and at != first_ms:
            seek(w, at)
            data = check(w, run, at)
        if entry == 'report' and first:
            surfaces=w.js("Number(document.querySelector('#t100-layers [data-surfaces]')?.dataset.surfaces)")
            ensure(surfaces is not None and surfaces>0,'原生道路边界补充层未绘制')
            picture(w, 'recording', run_id=ident, ms=at, surfaces=surfaces)
            for i, mode in enumerate(('运行干预', '改路授权', '异常处置')):
                inspect_controls(w, mode, 'readonly-'+str(i+1), service.historical)
        if first and entry == 'report':
            w.click(button('#t100-decision','时间线与证据'))
            w.wait(q('#t100-analysis canvas')+'?.height>240')
            w.wait(q('#t100-analysis section')+'?.textContent.includes("本帧原始证据")')
            w.click(button('#t100-analysis', '展开'))
            w.wait(q('#t100-analysis')+'.classList.contains("wide")')
            picture(w,'analysis',run_id=ident,ms=at)
            w.click(button('#t100-analysis', '还原'))
            w.click(button('#t100-analysis','收起分析'))
        observed = analysis(w,run,at)
        entries[entry] = dict(at_ms=at, initial_ms=at if direct else first_ms, view=data, analysis=observed)
        if row.get('focus_frame'):
            from .inspect_trace import lanes
            panel=q('#t100-decision .p2-frame-proof')
            shown=w.wait(panel+'?.innerText')
            ensure(row['verdict'] in shown and '本拍指令' in shown and '实际施加' in shown and
                   int(w.js(panel+'.dataset.time'))==at,'原生回放没有显示对应帧及报告')
            entries[entry]['focus_text']=shown
            entries[entry]['lanes']=lanes(w,run,row,at,entry)
            if entry=='report' and row['safety']['observed'] and at+50<=run.listing()['last_ms']:
                seek(w,at+50)
                adjacent=check(w,run,at+50)
                frame=run.at(at+50)['frame']
                picture(w,'following-'+str(row['slot']),run_id=ident,ms=at+50)
                append(w.work,'following.jsonl',dict(run_id=ident,slot=row['slot'],ms=at+50,
                       display=adjacent,applied=frame['control'],speed=frame['speed'],shown=w.js(panel+'.innerText')))
                seek(w,at)
                check(w,run,at)
        elif not service.historical and row.get('engineering') is True and row.get('recomputed') is True:
            # Engineering probes have no formal focus_frame. The seven
            # original module/source witnesses still need a native check.
            from .inspect_trace import lanes
            entries[entry]['lanes']=lanes(w,run,row,at,entry)
        if hasattr(service.catalog,'replay_index'):
            entries[entry]['index']=verify_index(w,service,run,row,entry)
        if entry=='report' and not first and not service.historical:
            picture(w,'slot-'+str(row['slot'])+'-result',run_id=ident,ms=at)
        if entry=='playlist' and not service.historical and (first or row.get('slot')==250):
            moving_checks(w,run,at)
        w.click(button('#t100-history','退出回放'))
        w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision'))
    ensure(entries['report']['analysis']['raw'] == entries['playlist']['analysis']['raw'], '报告与播放列表原始帧不一致')
    if hasattr(service.catalog,'replay_index'):
        ensure(entries['report']['index']==entries['playlist']['index'],'两入口的全程事件菜单不同')
    if any('lanes' in view for view in entries.values()):
        ensure(entries['report'].get('lanes') == entries['playlist'].get('lanes') and
               len(entries['report'].get('lanes', ())) == 7, '报告与播放列表的七轨来源不符')
    if row.get('focus_frame'):
        ensure(all(entries['report'][key]==entries['playlist'][key] for key in ('focus_text','lanes')),
               '双入口的七轨来源或控制证据不一致')
    append(w.work, 'playback.jsonl', dict(run_id=ident, case_id=row['case_id'], repeat=row['repeat'],
           historical=service.historical, entries=entries))
    print('BOTH',ident,at,flush=True)


def inspect_plan(w,service):
    """Page through the real frozen inventory, never manufacture recordings for it."""
    from .author import native_select, type_value
    dialog='#product-plan-dialog'
    w.click(q('#product-plan'))
    w.wait(q(dialog)+'?.open')
    position=dialog+' tbody tr[data-slot]'
    query='Array.from(document.querySelectorAll("'+position+'"),n=>Number(n.dataset.slot))'
    for size in (25,50,100):
        native_select(w,dialog+' select[aria-label="每页记录数"]',str(size))
        ensure(w.js(query)==list(range(1,size+1)), '原计划首屏位置次序不符')
        w.click(button(dialog,'下一页'))
        ensure(w.js(query)==list(range(size+1,2*size+1)), '原计划翻页位置次序不符')
        w.click(button(dialog,'末页'))
        last=w.js(query)
        ensure(last==list(range(4025//size*size+1,4027)) and w.js(button(dialog,'下一页')+'.disabled'),
               '原计划末页有缺失或重复')
        append(w.work,'pages.jsonl',dict(size=size,last=last,source='Q28',total=4026))
    picture(w,'plan-last',positions=last)
    rows=service.get('/api/p2/report',{})['runs']
    chosen=next((r for r in rows if r.get('complete') and not r.get('condition_issue')
                 and r.get('layer')!='新增' and not r.get('supplement') and not r.get('scope_issue')
                 and r.get('safety',{}).get('observed') is True),None)
    if chosen:
        slot=chosen['slot']
        type_value(w,dialog+' input[type=search]','#'+str(slot))
        ensure(w.js(query)==[slot], '精确筛选没有复位到单个原始位置')
        item=q(position+' button')
        ensure(w.js(item+'.dataset.runId')==chosen['run_id'] and
               int(w.js(item+'.dataset.at'))==chosen['at_ms'],'计划筛选后关联到错误的实录或时刻')
        picture(w,'plan-safety',slot=slot,run_id=chosen['run_id'],ms=chosen['at_ms'])
    w.click(q(dialog+' .p2-close'))
    w.wait('!'+q(dialog))


def inspect_rejections(w, service, rows):
    """Directly open one real refusal, preferring a response later than the report focus."""
    from .author import native_select, type_value
    choices=[(r,e) for r in rows if r.get('complete') for e in r.get('rejections',())]
    if not choices:
        return
    dialog='#product-batch-dialog'
    w.click(q('#product-batch'))
    w.wait(q(dialog)+'?.open')
    native_select(w,dialog+' select','被拒绝')
    shown=w.js(q(dialog+' footer output')+'.textContent')
    slots=sorted({r['slot'] for r,_ in choices})
    expected=sum(bool(r.get('rejections')) or r.get('verdict') in ('被拒绝','拒绝','rejected') for r in rows)
    ensure(shown.startswith(str(expected)+' / '),'拒绝筛选数量与原始回执不一致')
    append(w.work,'filters.jsonl',dict(filter='被拒绝',value=shown,slots=slots))
    row,receipt=next(((r,e) for r,e in choices if r.get('at_ms')!=e['source_ms']),choices[0])
    ident=row['run_id']
    type_value(w,dialog+' input[type=search]',ident)
    w.click(q(dialog+' details summary'))
    w.wait('!!'+q(dialog+' details details summary'))
    w.click(q(dialog+' details details summary'))
    target='[...document.querySelectorAll("#product-batch-dialog button[data-refusal]")].find(n=>n.dataset.refusal==='+json.dumps(receipt['receipt'])+')'
    w.wait('!!'+target)
    ensure(int(w.js(target+'.dataset.at'))==receipt['source_ms'] and
           receipt['reason'] in w.js(target+'.parentElement.innerText'),'拒绝原因或响应时刻不符')
    picture(w,'refused-'+str(row['slot']),run_id=ident,ms=receipt['source_ms'])
    w.click(target)
    run=service.catalog.get(ident)
    observed=product_painted(w,run,receipt['source_ms'])
    if hasattr(service.catalog,'replay_index'):
        verify_index(w,service,run,row,'refusal')
    picture(w,'refusal-frame-'+str(row['slot']),run_id=ident,ms=receipt['source_ms'])
    append(w.work,'refusal-frame.jsonl',dict(receipt=receipt,view=observed,focus_ms=row['at_ms']))
    w.click(button('#t100-history','退出回放'))
    w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision'))


def inspect_gaps(w,service):
    """Check partial evidence in the real dialogs without opening any recording."""
    from .author import native_select, type_value
    ensure(not service.historical and not service.actions.supported and not service.sessions,
           '仅核对真实只读目录')
    rows=service.get('/api/p2/report',{})['runs']
    index=service.get('/api/runs',{})['runs']
    complete=[r for r in rows if r['complete']]
    interrupted=[r for r in rows if r.get('interruption')]
    unrun=[r for r in rows if r['verdict']=='未执行']
    missing=[r for r in rows if r['verdict']=='缺证']
    ensure(complete and interrupted and unrun and any(r['complete'] for r in missing),
           '需要完整但缺证、已派发中断和未执行均真实存在的批次')
    ensure({r['run_id'] for r in complete}=={r['run_id'] for r in index} and len(index)==len(complete),
           '播放列表与完整原件集合不符')
    playlist=w.js('Array.from(document.querySelectorAll("#t100-project-recordings button[data-run-id]"),n=>[n.dataset.runId,n.disabled,n.dataset.verdict])')
    ensure(len(playlist)==len(complete) and {k for k,disabled,label in playlist if not disabled}==
           {r['run_id'] for r in complete},'缺失或未派发位置进入了播放列表')
    for row in missing:
        if row['complete']:
            ensure([row['run_id'],False,'报告缺证'] in playlist,'完整缺证未保留原判')
    append(w.work,'playlist-index.jsonl',dict(listed=playlist))
    w.click(q('#t100-p2-report'))
    report='#t100-p2-dialog'
    w.wait('!!'+q(report+' tbody tr'))
    for r in rows:
        slot=r['slot']
        target=q(report+' tr[data-slot="'+str(slot)+'"]')
        if not w.js('!!'+target):
            type_value(w,report+' input[type=search]','#'+str(slot))
        button_state=w.js(target+'.cells[3].querySelector("button").disabled')
        display=w.js(target+'.innerText')
        ensure(button_state is not r['complete'] and r['verdict'] in display, '逐次原判或回放禁用状态不符')
        if r.get('interruption'):
            ensure('缺少 SDK 录制清单' in display and '录制中断' in display,'缺失中断原因')
        if r in unrun:
            ensure('尚未派发' in display and not r['run_id'],'未执行状态来源缺失')
        append(w.work,'gaps.jsonl',dict(slot=slot,run_id=r['run_id'],complete=r['complete'],
            verdict=r['verdict'],disabled=button_state,visible=display,proof=r.get('interruption')))
    native_select(w,report+' select[aria-label="筛选回放状态"]','无可用回放')
    ensure(w.js('document.querySelectorAll("#t100-p2-dialog tbody tr").length')==len(rows)-len(complete),
           '报告无可用回放筛选数量不符')
    picture(w,'report-no-replay')
    w.click(button(report,'关闭'))
    w.wait('!'+q(report))
    dialog='#product-batch-dialog'
    w.click(q('#product-batch'))
    w.wait(q(dialog)+'?.open')
    for label,records in [('缺证',missing),('中断',interrupted),('未执行',unrun),
                           ('无完整实录',[r for r in rows if not r['complete']]),('全部',rows)]:
        native_select(w,dialog+' select',label)
        count=w.js(q(dialog+' footer output')+'.textContent')
        playable=sum(r['complete'] for r in records)
        ensure(count==f'{len(records)} / {len(rows)} 条 · 可回放 {playable} 条','分组实录数量不符 · '+label)
        selectors=dialog+' > section > section > details'
        for i in range(w.js('document.querySelectorAll("'+selectors+'").length')):
            section='document.querySelectorAll("'+selectors+'")['+str(i)+']'
            w.click(section+'.querySelector("summary")')
            w.wait('!!'+section+'.querySelector(".p2-item")')
        actual=w.js('Array.from(document.querySelectorAll("#product-batch-dialog .p2-item"),n=>[Number(n.dataset.slot),n.querySelector("button[data-report-run]")?.dataset.reportRun||null])')
        expected=[[r['slot'],r['run_id'] if r['complete'] else None] for r in records]
        ensure(sorted(actual)==sorted(expected),'批次筛选及实际入口与原始位置不符 · '+label)
        append(w.work,'filters.jsonl',dict(filter=label,value=count,slots=actual))
        if label in ('中断','未执行'):
            w.click(q(dialog+' details details summary'))
            if label=='中断':
                w.click(button_or_summary(dialog,'派发与中断依据'))
                proof=json.loads(w.wait(q(dialog+' .p2-item details pre')+'?.textContent'))
                ensure(proof==interrupted[0]['interruption'],'中断来源索引与实际记录不符')
        picture(w,'index-'+label)
    w.click(q(dialog+' .p2-close'))
    ensure(not w.js('!!'+q('#t100-history')) and not service.sessions,'核对入口不应打开回放或启动采样')
    return len(rows)


def button_or_summary(css,label):
    return '[...document.querySelectorAll('+json.dumps(css+' summary')+')].find(n=>n.textContent==='+json.dumps(label)+')'


def inspect_library(w, service):
    w.click(q('#product-config'))
    w.wait(q('#product-mission')+'?.open')
    ensure(w.js(button('#product-mission','确认导航')+'.disabled') and
           w.js(button('#product-mission','发车检查')+'.disabled'), '只读检查或导航按钮未禁用')
    w.wait(q('#product-mission select[name=choice]')+'?.options.length===1343')
    position=q('#product-mission input[name=condition]')
    w.click(position)
    w.call('Input.insertText',text='4026')
    w.wait(q('.p2-description')+'?.innerText.includes("S09-9e065b595c2841c2")')
    ensure(w.js(q('#product-mission select[name=rep]')+'.value') == '3','未绑定计划重复号')
    picture(w,'mission',status='只读配置，不发车',slot=4026)
    w.click(q('#product-mission .p2-close'))
    w.click(q('#product-pairs'))
    w.wait(q('#product-pairs-dialog')+'?.open')
    if service.historical:
        ensure(w.js(q('#product-pairs-dialog')+'.textContent.includes("暂无可核验")'), '历史单条不应推断闭环对比')
    picture(w,'pairs',historical=service.historical)
    w.click(q('#product-pairs-dialog .p2-close'))
    w.click(q('#product-batch'))
    w.wait(q('#product-batch-dialog')+'?.open')
    if w.js('!!'+q('#product-batch-dialog details')):
        w.click(q('#product-batch-dialog details summary'))
        w.click(q('#product-batch-dialog details details summary'))
        w.wait('!!'+q('#product-batch-dialog .p2-item'))
    picture(w,'batch',historical=service.historical)
    if not service.historical:
        inspect_plan(w,service)
        rows=service.get('/api/p2/report',{})['runs']
        safety=[r['slot'] for r in rows if r.get('safety',{}).get('observed') is True]
        if safety:
            from .author import native_select
            native_select(w,'#product-batch-dialog select','安全异常')
            result=w.js(q('#product-batch-dialog footer output')+'.textContent')
            ensure(result.startswith(str(len(safety))+' / '),'安全异常命中数不符')
            append(w.work,'filters.jsonl',dict(filter='安全异常',value=result,slots=safety))
            picture(w,'safety-filter',slots=safety)
    w.click(q('#product-batch-dialog .p2-close'))
    if not service.historical:
        w.wait('!'+q('#product-batch-dialog'))
        inspect_rejections(w,service,rows)



def ui_text(qry, label):
    return ('[...document.querySelectorAll('+json.dumps(qry)+')].find('+
            'e=>e.textContent.trim()==='+json.dumps(label)+'&&e.getBoundingClientRect().width>0)')


def native_scene(w):
    state = "document.querySelector('#app').__vue_app__.config.globalProperties.$store.state.scenario"
    w.click(q('#shortcut-scenario-edit'))
    w.wait('!'+q('#t100-project-recordings'))
    return open_scene(w, '横车穿行')


def open_scene(w, name, *, saved_profile=None):
    state = "document.querySelector('#app').__vue_app__.config.globalProperties.$store.state.scenario"
    w.wait(state+'.scenarioList?.some(s=>s.name==='+json.dumps(name)+')',75)
    if not w.js('!!'+q('.scenario-management')):
        w.click(q('#shortcut-open'))
    row=('Array.from(document.querySelectorAll(".el-table-v2__row")).find(r=>r.textContent.includes('+
         json.dumps(name+'.sim')+'))?.querySelector("button.table-operations")')
    w.click(row)
    if saved_profile is not None:
        # The private TAD sample is marked dirty on initial load even though
        # this check only changes the separately saved local ego settings.
        warning = '当前场景未保存，继续打开会丢失已经编辑的信息'
        ready = state+'.currentScenario?.name==='+json.dumps(name)
        w.wait(ready+'||document.body.innerText.includes('+json.dumps(warning)+')',35)
        if not w.js(ready):
            saved_profile()
            confirm = ui_text('button','确定')
            w.click(confirm)
    w.wait(state+'.currentScenario?.name==='+json.dumps(name),60)
    w.wait('!!'+q('#t100-events')+' && !!'+q('#t100-business'))
    w.wait('![...document.querySelectorAll(".el-loading-mask,.scenario-management")].some(el=>el.offsetWidth)',15)
    w.js('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))')
    return w.js('Number('+state+'.currentScenario.id)')


def close_dialog(w):
    store = "document.querySelector('#app').__vue_app__.config.globalProperties.$store"
    control = "[...document.querySelectorAll('.el-dialog__headerbtn,.dialog-close')].find(n=>n.getBoundingClientRect().width>0)"
    w.click(control)
    w.wait('!'+store+'.state.mission.currentMission')


def ego_form(w):
    w.click(q('#shortcut-planner-config'))
    w.wait(q('.planner-config-center')+'?.innerText.includes("T100")')
    selector=ui_text('.element-title span','算法配置')
    w.wait('!!('+selector+')')
    w.wait('!('+q('.planner-config-center')+').closest(".el-overlay,.sim-dialog,.planner-config-center")'
           '.parentElement.getAnimations({subtree:true}).some(a=>a.playState==="running"&&a.effect?.getTiming().iterations===1)',5)
    if not w.js('!!'+q('#t100-ego-config')):
        w.click(selector)
        try:
            w.wait('!!'+q('#t100-ego-config'),3)
        except TimeoutError:
            w.click(selector)
    w.wait('!!'+q('#t100-ego-config .t100-settings:not([aria-busy]) #t100-version-control'),12)
    w.wait('!!'+q('#product-ego-select'))


def editor_checks(w,service):
    store = "document.querySelector('#app').__vue_app__.config.globalProperties.$store"
    state = store+'.state.scenario'
    def tick(stage, **props):
        print('EDITOR', stage, flush=True)
        picture(w, 'editor-'+stage, **props)
    native_scene(w)
    tick('scene',scene='横车穿行')
    w.click(q('#t100-events'))
    w.wait(q('#t100-event-panel output')+'?.textContent',12)
    tick('events')
    entry=q('#t100-event-panel #name')
    w.click(entry)
    w.call('Input.insertText',text='私有编辑器核验')
    w.click(q('#t100-event-panel #new'))
    w.wait('!!'+q('#t100-event-panel [data-event="私有编辑器核验"]'))
    w.click(q('#t100-event-panel #graph'))
    w.wait('!!'+q('#t100-event-panel g[data-node]'))
    w.click(q('#t100-event-panel #arrange'))
    w.click(q('#t100-event-panel #toggle'))
    w.wait(q('#t100-event-panel #toggle')+'?.textContent==="启用"')
    w.click(q('#t100-event-panel #save'))
    w.wait(q('#t100-event-panel output')+'?.textContent.includes("已保存草稿")')
    tick('event-graph', saved=w.js(q('#t100-event-panel output')+'.textContent'))
    w.click(q('#t100-event-panel #close'))
    w.wait('!'+q('#t100-event-panel'))
    w.click(q('#t100-events'))
    item=q('#t100-event-panel [data-event="私有编辑器核验"]')
    w.wait('!!'+item)
    w.click(item)
    w.wait(q('#t100-event-panel #toggle')+'?.textContent==="启用"')
    tick('event-reopen')
    w.click(q('#t100-event-panel #close'))
    w.wait('!'+q('#t100-event-panel'))
    w.click(q('#t100-business'))
    w.wait(q('#t100-elements:not([aria-busy]) output')+'?.textContent')
    w.click(q('#t100-elements #check'))
    w.wait(q('#t100-elements:not([aria-busy]) output')+'?.textContent')
    tick('elements', status=w.js(q('#t100-elements output')+'.textContent'))
    w.click(q('#t100-elements #close'))
    w.wait('!'+q('#t100-elements'))
    ego_form(w)
    tick('missing',issues=w.js(q('#t100-ego-config')+'.innerText'))
    close_dialog(w)
    for name,event in [('3','mousedown'),('3.3','mouseup')]:
        control=q('[data-menu-key="'+name+'"]')
        w.wait('!!'+control)
        w.js(control+'.dispatchEvent(new MouseEvent('+json.dumps(event)+',{bubbles:true}))')
    w.wait('!!'+q('.module-management .t100-settings:not([aria-busy]) #t100-tab-control'))
    ensure(not w.js('!!'+q('#t100-apply,#t100-schemes,#t100-save-scheme,#t100-use-scheme')), '存在已废止的组合选择')
    w.click(q('#t100-scan-default'))
    w.wait('!!'+q('[data-package="C1_Control"]'),70)
    tick('library')
    # Validate and unpack historical metadata in this private profile. No module is launched.
    w.click(q('[data-package="C1_Control"]'))
    w.wait(q('.module-feedback')+'?.textContent.includes("已导入 C1_Control")',30)
    w.click(button('[data-module="C1_Control"]','版本详情'))
    w.wait(q('.t100-parameters pre')+'?.textContent.includes("c1_control/control.launch.py")')
    tick('version')
    w.click(q('#t100-dismiss'))
    w.click(button('[data-module="C1_Control"]','参数管理'))
    base=q('[data-key="c1_control/lookahead_base"] input')
    w.wait('!!'+base)
    ensure(float(w.js(base+'.value'))==.5,'C1 包默认参数不一致')
    tick('parameters')
    w.click(q('#t100-dismiss'))
    close_dialog(w)
    ego_form(w)
    tick('config',ego=w.js(q('#product-ego-select')+'.value'))
    close_dialog(w)
    w.click(q('#t100-nav-goal'))
    w.wait('!!'+q('#t100-record'))
    w.wait(q('.t100-check')+'?.textContent',15)
    w.wait('!'+q('.t100-check')+'?.textContent.includes("正在核对")')
    ensure(w.js(q('#t100-confirm-goal')+'.disabled'),'缺少配置时不允许发车')
    tick('point', recording=w.js(q('#t100-record')+'.value'), issue=w.js(q('.t100-check')+'.textContent'))
    select=q('#t100-record')
    if not w.js(select+'.disabled'):
        for mode in ('locked','off','auto'):
            w.js(select+'.value='+json.dumps(mode)+';'+select+'.dispatchEvent(new Event("change",{bubbles:true}))')
            ensure(w.js(select+'.value')==mode,'录制策略切换失败')
        w.click(q('.t100-goal-panel details summary'))
        tick('point-details')
    w.click(q('#t100-cancel-goal'))
    w.wait('!'+q('.t100-goal-panel'))
    w.click(q('#t100-map-edit'))
    w.wait('!!'+q('#t100-map-dialog:not([aria-busy]) #yard'))
    w.click(q('#t100-map-dialog #yard'))
    w.wait('!!'+q('#t100-map-dialog:not([aria-busy]) #generate'))
    tick('yard-settings')
    w.click(q('#t100-map-dialog #generate'))
    ready=q('#t100-map-dialog:not([aria-busy])')
    w.wait(ready+'&&'+q('#t100-map-dialog #version')+'.textContent.includes(" 段")',35)
    summary=w.js(q('#t100-map-dialog #version')+'.textContent')
    count=w.js(q('#t100-map-dialog #roads')+'.options.length')
    ensure(count>0 and str(count)+' 段' in summary and '已发布' not in summary,'独立园区草稿未完整生成')
    tick('yard', roads=count, header=summary)
    w.click(q('#t100-map-dialog #close'))
    w.wait('!'+q('#t100-map-dialog'))
    ensure(not service.sessions, '场景编辑验证不应启动任务')


def select_slot(w, slot):
    field = q('#product-mission input[name=condition]')
    w.click(field)
    w.call('Input.dispatchKeyEvent', type='keyDown', key='a', code='KeyA', modifiers=2, windowsVirtualKeyCode=65)
    w.call('Input.dispatchKeyEvent', type='keyUp', key='a', code='KeyA', modifiers=2, windowsVirtualKeyCode=65)
    w.call('Input.insertText', text=str(slot))
    w.wait(q('.p2-description strong')+'?.textContent.includes("位置 '+str(slot)+' · ")')
    ensure(w.js(q('#product-mission select[name=rep]')+'.value') == str(1+(slot-1)%3), '条件及重复号不符')
    check = button('#product-mission','发车检查')
    w.wait('!'+check+'.disabled')
    w.click(check)
    w.wait('!'+check+'.disabled && '+q('#product-mission footer output')+'.dataset.status', 45)
    return w.js(q('#product-mission footer output')+'.textContent')


def preflight_checks(w,service):
    ensure(service.actions.supported == ['check'] and service.catalog.preflight, '检查模式暴露了执行动作')
    w.click(q('#product-config'))
    w.wait(q('#product-mission select[name=choice]')+'?.options.length===1343')
    start = button('#product-mission','确认导航')
    message = select_slot(w, 3040)
    ensure(w.js(start+'.disabled') and '发车检查失败' in message, '叉车真实几何缺失时未拦截 · '+message)
    picture(w,'check-blocked',slot=3040,reply=message)
    message = select_slot(w, 1)
    ensure(w.js(start+'.disabled') and '尚未发车' in message, '未得到本次检查回执 · '+message)
    proof = service.catalog.checked
    ensure(proof and proof[2]['slot'] == 1 and not service.catalog.process
           and not service.catalog.bindings, '检查期间不得派发运行')
    picture(w,'check-verified',slot=1,reply=message,binding=proof[2])
    w.click(q('#product-mission .p2-close'))


def verify(work, service, process, mode, slot=None, index_slots=None):
    ensure(mode in ('drive', 'world', 'operator', 'preflight', 'pedestrian', 'moving-world', 'destination', 'edited-controller') or not service.actions.supported, '只读核验不能开放操作通道')
    w = Window(work, process)
    try:
        w.wait("document.querySelector('#app')?.__vue_app__ && !!document.querySelector('#shortcut-play')")
        w.wait('!!window.t100Product')
        if not w.js('!!'+q('#t100-project-recordings')):
            w.click(q('#shortcut-play'))
        w.wait('!!'+q('#product-config'))
        print('WORKBENCH_READY',flush=True)
        if mode in ('preflight','drive','world','operator','pedestrian','moving-world','destination','edited-controller'):
            if mode == 'preflight':
                preflight_checks(w,service)
            elif mode == 'edited-controller':
                from .inspect_engineering import drive
                drive(w,service,slot)
            elif mode == 'destination':
                from .destination_exercise import drive
                drive(w,service,slot)
            elif mode == 'operator':
                from .operator_exercise import drive
                drive(w,service,slot)
            elif mode in ('pedestrian','moving-world'):
                from .pedestrian_exercise import drive
                drive(w,service,slot,mode)
            elif mode == 'world':
                from .world_exercise import drive
                drive(w,service,slot)
            else:
                from .exercise import drive
                drive(w,service,slot)
            ensure(not w.log, '出现桌面运行时错误 '+str(w.log[:2]))
            append(work,'verification.jsonl',dict(mode=mode, historical=False,
                   actions=service.actions.supported, launched=len(service.catalog.bindings)))
            print('UI_OK',mode,flush=True)
            return
        if mode in ('comparison','lp-report','module-evidence','runtime','perception','motion','speed','follow','sequence','queue','obstruction','restart'):
            if mode=='restart':
                from .inspect_restart import run
            elif mode=='obstruction':
                from .inspect_drive import run
            elif mode=='queue':
                from .inspect_queue import run
            elif mode=='sequence':
                from .inspect_sequence import run
            elif mode=='follow':
                from .inspect_follow import run
            elif mode=='speed':
                from .inspect_speed import run
            elif mode=='motion':
                from .inspect_motion import run
            elif mode=='perception':
                from .inspect_perception import run
            elif mode=='runtime':
                from .inspect_runtime import run
            elif mode=='module-evidence':
                from .inspect_module_evidence import run
            elif mode=='lp-report':
                from .inspect_lp_report import run
            else:
                from .inspect_comparison import run
            observed=run(w,service,index_slots)
            ensure(not w.log,'出现桌面运行时错误 '+str(w.log[:2]))
            append(work,'verification.jsonl',dict(mode=mode,historical=False,command_channel=False,
                   launched=0,**observed))
            print('UI_OK',mode,flush=True)
            return
        if mode=='index':
            ensure(not service.historical and hasattr(service.catalog,'replay_index') and
                   not service.sessions and index_slots, '需有完整归档和判定原件的只读正式批次')
            rows=service.get('/api/p2/report',{})['runs']
            for position in index_slots:
                row,=[r for r in rows if r['slot']==position and r.get('complete') and r.get('focus_frame')]
                inspect_record(w,service,row,False)
            ensure(not w.log,'出现桌面运行时错误 '+str(w.log[:2]))
            append(work,'verification.jsonl',dict(mode=mode,historical=False,observations=len(index_slots),
                   slots=index_slots,openings=2*len(index_slots),command_channel=False))
            print('UI_OK',mode,flush=True)
            return
        if mode=='gaps':
            count=inspect_gaps(w,service)
            ensure(not w.log,'出现桌面运行时错误 '+str(w.log[:2]))
            append(work,'verification.jsonl',dict(mode=mode,historical=False,observations=count,
                   openings=0,command_channel=False))
            print('UI_OK',mode,flush=True)
            return
        if mode in ('dual-modules','release-modules','reloaded-modules'):
            if mode in ('release-modules','reloaded-modules'):
                from .inspect_engineering import run
                observed = run(w,service,reloaded=mode=='reloaded-modules')
            else:
                from .inspect_dual_modules import run
                observed = run(w,service)
            ensure(not w.log,'出现桌面运行时错误 '+str(w.log[:2]))
            append(work,'verification.jsonl',dict(mode=mode,historical=False,actions=[],launched=0,**observed))
            print('UI_OK',mode,flush=True)
            return
        if mode in ('author','modules','layers','tracks'):
            if mode=='author':
                from .author import run
            elif mode=='modules':
                from .inspect_modules import run
            elif mode=='tracks':
                from .inspect_layers import tracks as run
            else:
                from .inspect_layers import run
            run(w,service)
            ensure(not w.log, '出现桌面运行时错误 '+str(w.log[:2]))
            append(work,'verification.jsonl',dict(mode=mode, historical=False, actions=[], launched=0))
            print('UI_OK',mode,flush=True)
            return
        if mode in ('incidents','receipts','evidence'):
            from .inspect_trace import inspect
            amount=inspect(w,service,mode)
            ensure(not w.log,'出现桌面运行时错误 '+str(w.log[:2]))
            append(work,'verification.jsonl',dict(mode=mode,historical=False,observations=amount,
                   openings=amount*dict(incidents=2,receipts=1,evidence=0)[mode],command_channel=False))
            print('UI_OK',mode,flush=True)
            return
        if mode == 'layout':
            from .exercise import layout
            items=service.get('/api/p2/report', {})['runs']
            ensure(not service.historical and len(items)==1 and items[0].get('complete'),
                   '布局点验仅选单个已完成的工程实录')
            layout(w,service,items[0])
            ensure(not w.log, '出现桌面运行时错误 '+str(w.log[:2]))
            append(work,'verification.jsonl',dict(mode=mode, historical=False, observations=1,
                   openings=2, command_channel=False))
            print('UI_OK',mode,flush=True)
            return
        inspect_library(w, service)
        rows=service.get('/api/p2/report', {})['runs']
        available=[r for r in rows if r.get('complete')]
        if mode == 'editor':
            editor_checks(w,service)
        elif mode == 'live':
            ensure(not service.historical, '历史录制没有实时命令通道')
            w.click(q('#t100-p2-live'))
            w.wait('!!'+q('#t100-p2-follow'))
            picture(w,'live')
        else:
            ensure(available, '无实际录制，不能点验播放')
            if mode == 'smoke':
                available = [next((r for r in available if r['case_id']=='M04'), available[0])]
            for i,row in enumerate(available):
                inspect_record(w, service, row, i==0)
        ensure(not w.log, '出现桌面运行时错误 '+str(w.log[:2]))
        append(work,'verification.jsonl',dict(mode=mode, historical=service.historical, observations=len(rows),
            openings=len(available)*2 if mode in ('all','smoke') else 0, command_channel=False))
        print('UI_OK',mode,flush=True)
    except BaseException:
        picture(w,'check-failed')
        print(w.js('document.body.innerText.slice(-1000)'),w.log[-2:],flush=True)
        raise
    finally:
        try:
            if mode in ('operator','moving-world','pedestrian','world','drive','destination','edited-controller'):
                samples=w.js('window.t100P2LiveTimes||[]')
                append(work,'live-renderer.jsonl',dict(clock='performance.now (ms)',samples=samples))
        except Exception as exc:
            print('LIVE_RENDERER_TIMING_UNAVAILABLE',str(exc),flush=True)
        finally:
            w.sock.close()
