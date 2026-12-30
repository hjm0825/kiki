"""Operate only existing native recordings. Never starts a simulation or issues a command."""
import json

from P2.tests.native_review import analysis, button, q, seek

from .contract import ensure
from .verify import append, picture, product_painted


def gate(w, row, *, open_record=True):
    """Check the actual report, its rendered metric groups, and unmodified evidence."""
    ident = row['run_id']
    w.click(q('#t100-p2-report'))
    open_row = q('#t100-p2-dialog button[data-p2-run="'+ident+'"]')
    from .verify import report_row
    report_row(w,row,open_row)
    line = open_row+'.closest("tr")'
    ensure(w.js(q('#t100-p2-dialog')+'.textContent.includes("工程实录复算，不计正式验收")') and
           w.js(open_row+'.disabled') is False and int(w.js(open_row+'.dataset.at')) == row['at_ms'],
           '工程报告未标示来源、未开放播放或定位时刻有误')
    metric = line+'.querySelector("details[data-metric-count]")'
    w.click(metric+'.querySelector("summary")')
    count = w.wait('('+metric+').querySelectorAll(".p2-metrics b").length')
    ensure(count == len(row['metrics']) == 49, '指标与分段诊断未完整渲染')
    state = w.js(line+'.querySelector("[data-safety]")?.dataset.safety')
    expected = 'violation' if row['safety']['observed'] else 'known' if row['safety']['known'] else 'unknown'
    ensure(state == expected and row.get('passed') is False, '工程复算误计安全状态或正式验收')
    picture(w,'metrics-'+str(row['slot']),run_id=ident,count=count,safety=state)
    w.click(metric+'.querySelector("summary")')
    raw = ('[...'+line+'.querySelectorAll("summary")].find(x=>x.textContent==="运行编号与原始指标")')
    w.click(raw)
    contents = w.wait('('+raw+').parentNode.querySelector("pre")?.textContent')
    data = json.loads(contents)
    for name in ['metrics','safety','evidence','obligations','run_id','findings','deadline_evidence','passed']:
        ensure(data[name] == row[name], '原件与界面不一致 · '+name)
    w.click(raw)
    append(w.work,'bound.jsonl',dict(run_id=ident,slot=row['slot'],metrics=count,safety=state,
           archive=data['evidence']['archive'],review=data['evidence'].get('review'),focus=row['at_ms'],verdict=row['verdict'],
           reason=row['reason'],findings=row['findings']))
    if open_record:
        w.click(open_row)
    else:
        w.click(button('#t100-p2-dialog','关闭'))
        w.wait('!'+q('#t100-p2-dialog'))


def exit_player(w):
    w.click(button('#t100-history','退出回放'))
    w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision'))


def walk(w, service, row, run, *, operations):
    """Click actual marker links in chronological order; do not assign the rendered cursor."""
    ident = run.run_id
    w.click(button('#t100-decision','运行干预' if operations else '异常处置'))
    panel='#product-intervention'
    trace=panel+' [data-trace-run="'+ident+'"]'
    w.wait('!!'+q(trace+' [data-trace]'))
    result = service.get('/api/v2/runs/'+ident,dict(markers=['1']))
    records = [e for e in result['trace'] if (e['kind']=='operator') is operations]
    ensure(records and w.js('document.querySelectorAll('+json.dumps(trace+' [data-trace]:not([data-trace=request])')+').length')
           ==len(records),'实录事件与可见定位按钮数量不符')
    seen=set()
    for entry in records:
        ms,kind=entry['ms'],entry['kind']
        if operations:
            req=entry.get('request')
            if req and req['request_id'] not in seen:
                seen.add(req['request_id'])
                t=req['at_ms']
                w.click(q(trace+' [data-trace=request][data-ms="'+str(t)+'"]'))
                product_painted(w,run,t)
                ensure(req['run_id']==ident and req['request_id']==entry['reply']['request_id'],
                       '操作定位不是本次请求')
        button_expr=q(trace+' [data-trace="'+kind+'"][data-ms="'+str(ms)+'"]')
        w.click(button_expr)
        observed=product_painted(w,run,ms)
        w.wait(button_expr+'.getAttribute("aria-current")==="true"')
        ensure(w.js('[...document.querySelectorAll("#product-intervention [data-operation]")].every(x=>x.disabled)'),
               '回放错误地开放了车辆命令')
        frame=run.at(ms)['frame']
        p=frame['p2']
        control=p['control']['receipt']
        if operations:
            reply=entry['reply']
            ensure(reply in p['product']['ui_receipts'] and
                   any(e.get('action')=='operator_reply' and e['sim_ms']==ms and e['params']==reply for e in run.events),
                   '操作与实录回执未在同一时刻对应')
            phase=q(panel+' .p2-nav-phase')
            ensure(w.js(phase+'.dataset.phase')==p['decision']['permission']['phase'] and
                   int(w.js(phase+'.dataset.time'))==ms,'导航阶段与定位帧不同')
        else:
            level=(p['product'].get('fault') or {}).get('level',0)
            ensure(int(w.js(q(panel)+'.dataset.level'))==level and int(w.js(q(panel)+'.dataset.time'))==ms,
                   '故障等级未随回放帧更新')
            if kind=='fault':
                ensure(entry['fault']==p['product']['fault'] and
                       entry['fault']['reason'] in w.js(q(panel+' .p2-fault-reason')+'.textContent'),
                       '界面未保留该帧原始故障')
            if kind=='refused':
                ensure(entry['receipt']==control and control['accepted'] is False,'未取得拒绝原始依据')
            if kind=='applied':
                ensure(frame['control']==entry['applied'],'下一拍施加来源丢失')
            if kind in ('incident','reroute','supervision'):
                ensure(entry['event'] in p['product']['events'],'定位帧的专项事件不匹配')
                if kind != 'supervision':
                    ensure(entry['ack']==p['product'][kind]['ack'],'专项处置缺少原始回执')
                article=button_expr+'.closest("article")'
                w.click(article+'.querySelector("summary")')
                shown=json.loads(w.wait(article+'.querySelector("pre")?.textContent'))
                ensure(shown==entry,'面板的原始处置依据不一致')
                if 'freeze' in entry:
                    frozen=entry['freeze']
                    content=w.js(article+'.querySelector(".p2-frozen-clock")?.textContent')
                    ensure(content and str(format(frozen['wall_ns']/1e9,'.6f')) in content and
                           content.count(format(frozen['before_ns']/1e9,'.3f'))==2,'冻结前后或实时间隔丢失')
                w.click(article+'.querySelector("summary")')
        picture(w,'trace-'+str(row['slot'])+'-'+kind+'-'+str(ms),run_id=ident,ms=ms)
        append(w.work,'trace.jsonl',dict(run_id=ident,entry=entry,display=observed,
               control=control,applied=frame['control'],phase=p['decision']['permission']['phase']))
    w.click(q(panel+' .p2-close'))
    w.wait('!'+q(panel))
    print('TIMELINE',row['slot'],len(records),'requests',len(seen),flush=True)


def lanes(w, run, item, ms, arrival):
    """Operate the native seven-track drawer; corroborate source times on the reader."""
    from .channels import analysis as read_page, LANES
    w.click(button('#t100-decision','时间线与证据'))
    fixed = q('#t100-analysis .p2-fixed-lanes')
    w.wait(fixed+'?.dataset.run==='+json.dumps(run.run_id)+' && '+fixed+'.dataset.ms==="'+str(ms)+
           '" && '+fixed+'.querySelectorAll("[data-index]").length===7')
    if not w.js(fixed+'.open'):
        w.click(fixed+'.querySelector("summary")')
    current=w.js("""[...%s.querySelectorAll('[data-index]')].map(n=>({
        label:n.querySelector("small").textContent,state:JSON.parse(n.dataset.state),
        value:n.querySelector("span").textContent,source:n.querySelector("button")?.dataset.source??null}))"""%fixed)
    row=read_page(run,ms,ms)['rows'][0]
    ensure([r['label'] for r in current]==['场景事件','感知输入','NAV 导航','GP 路径','LD 决策','LP 轨迹','C 控制']
           and [r['state'] for r in current]==row['states'],'七轨数据和帧时刻不对应')
    raw=run.at(ms)['frame']['p2']['product']
    for i,lane in enumerate(current):
        source=lane['source']
        if source is not None:
            t=int(source)
            ensure(t==row['sources'][i] and t<=ms and t%50==0,'七轨定位来源错误')
            if i:
                record=raw[LANES[i-1]]
                ensure(record['instance']==run.run_id and record['source_ms']==t and record['state']==lane['state'],
                       '时间轨与模块原始来源不符')
        else:
            ensure(row['sources'][i] is None or row['sources'][i]%50,'同拍来源缺失')
        if lane['state'] is None:
            ensure(lane['value']==('缺测' if i else '无事件记录'),'时间轨缺证被替换')
    slot=item['slot']
    picture(w,f'lanes-{slot}-{arrival}',run_id=run.run_id,ms=ms)
    append(w.work,'lanes.jsonl',dict(run_id=run.run_id,slot=slot,ms=ms,entry=arrival,tracks=current,
            marks=row['marks'],values=row['values'],gaps=row['gaps']))
    w.click(fixed+'.querySelector("summary")')
    w.click(button('#t100-analysis','收起分析'))
    return current


def inspect(w,service,mode):
    ensure(not service.historical and not service.actions.supported and not service.sessions,'只读录制不应有调度权限')
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    w.wait('innerWidth===1600&&innerHeight===960')
    entries=service.get('/api/p2/report',{})['runs']
    rows = [r for r in entries if r.get('complete')]
    ensure(rows,'没有可检查的原始录制')
    if mode=='evidence':
        for item in rows:
            ensure(item.get('engineering') and item.get('recomputed'),'需要独立工程复算')
            gate(w,item,open_record=False)
        # Do not manufacture a pairing between unrelated recordings.
        w.click(q('#product-pairs'))
        w.wait(q('#product-pairs-dialog')+'?.open')
        runs=service.get('/api/runs',{})['runs']
        if not any(r.get('baseline_id') for r in runs):
            ensure(w.js(q('#product-pairs-dialog')+'.textContent.includes("暂无可核验")') and
                   not w.js('!!'+q('#product-pairs-dialog [data-baseline]')),'无关联批次错误配对')
        picture(w,'pair-check',count=len(rows))
        w.click(q('#product-pairs-dialog .p2-close'))
        w.click(q('#product-batch'))
        w.wait(q('#product-batch-dialog')+'?.open')
        selector=q('#product-batch-dialog select')
        for label in ('安全异常','缺证','未执行','中断','工程实录'):
            w.js('(()=>{const n='+selector+';n.value='+json.dumps(label)+
                 ';n.dispatchEvent(new Event("change",{bubbles:true}))})()')
            shown=w.js(q('#product-batch-dialog footer output')+'.textContent')
            append(w.work,'filters.jsonl',dict(filter=label,value=shown))
            ensure(w.js(selector+'.value')==label and shown,'筛选器缺失')
        ensure(shown.startswith(str(len(rows))+' / '),'工程筛选数量不符')
        ensure('通过' not in w.js(q('.p2-batch-summary')+'.textContent'),'工程批次错误报告通过数量')
        picture(w,'engineering-filter',count=len(rows))
        w.click(q('#product-batch-dialog .p2-close'))
        ensure(not service.sessions,'报告产生了运行')
        return len(rows)
    for item in rows:
        ident=item['run_id']
        run=service.catalog.get(ident)
        playlist=q('#t100-project-recordings button[data-run-id="'+ident+'"]')
        if mode=='receipts':
            w.click(playlist)
            product_painted(w,run,int(w.js(playlist+'.dataset.at')))
            walk(w,service,item,run,operations=True)
            exit_player(w)
            continue
        ensure(item.get('engineering') and item.get('recomputed'),'只读故障核对需 --diagnose')
        gate(w,item)
        start=item['at_ms']
        painted=product_painted(w,run,start)
        original=analysis(w,run,start)
        tracks=lanes(w,run,item,start,'report')
        walk(w,service,item,run,operations=False)
        exit_player(w)
        w.click(playlist)
        ensure(int(w.js(playlist+'.dataset.at'))==start,'播放列表首帧没有命中判定帧')
        repeated=product_painted(w,run,start)
        actual=analysis(w,run,start)
        ensure(lanes(w,run,item,start,'playlist')==tracks,'两个入口的时刻轨道不符')
        ensure(original['raw']==actual['raw'] and painted['context']==repeated['context'],
               '双入口没有在同一运行、时刻复现原始依据')
        picture(w,'slot-'+str(item['slot'])+'-playlist',run_id=ident,ms=start)
        exit_player(w)
        append(w.work,'playback.jsonl',dict(run_id=ident,case_id=item['case_id'],repeat=item['repeat'],
               historical=False,entries=dict(report=dict(at_ms=start,view=painted,analysis=original),
               playlist=dict(at_ms=start,view=repeated,analysis=actual))))
        print('BOTH',ident,start,flush=True)
    ensure(not service.sessions,'回放时创建了新调度')
    return len(rows)
