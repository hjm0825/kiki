"""Read-only native Q16.6–7 drilldown check on an already sealed product recording."""
import json
from .contract import ensure
from P2.tests.native_review import q, button
from .verify import picture, append, product_painted
from .author import type_value, native_select
from .inspect_trace import exit_player

PRIMARY='#t100-p2-dialog'
BATCH='#product-batch-dialog'
DETAIL='#product-run-report'
INSPECTOR='#t100-decision'


def _number(w, selector):
    return w.js('document.querySelectorAll('+json.dumps(selector)+').length')


def _open(w, row, parent=PRIMARY):
    slot = row['slot']
    if parent==BATCH:
        w.click(q('#product-batch'))
    else:
        w.click(q('#t100-p2-report'))
    w.wait(q(parent)+'?.open')
    type_value(w,parent+' input[type=search]','#'+str(slot))
    if parent==BATCH:
        native_select(w,parent+' select[data-filter="ego"]',row['ego'])
        group=BATCH+' > section > section > details'
        w.click(q(group+' > summary'))
        w.click(q(group+' > details > summary'))
    key='dimensions' if parent==PRIMARY else 'lp'
    target=parent+' [data-'+key+'-run="'+row['run_id']+'"]'
    w.wait('!!'+q(target))
    ensure(_number(w,parent+' [data-'+key+'-run]')==1,'未唯一绑定到原始位置或主车')
    w.click(q(target))
    w.wait(q(DETAIL)+'?.open')


def _check_six(w,row):
    w.wait(q(DETAIL+' [data-page="six"]')+'?.getAttribute("aria-pressed")==="true"')
    ids=w.js('Array.from(document.querySelectorAll("#product-run-report tr[data-metric]"),n=>n.dataset.metric)')
    ensure(sorted(ids)==sorted(row['metrics']), '六维指标集合与原始评估不同')
    selector=DETAIL+' tr[data-metric="clearance"]'
    expected=row['metrics']['clearance']
    ensure(w.js(q(selector+' button')+'?.dataset.at')==str(expected['ms']), '六维净距判定帧与原判不符')
    ensure(w.js(q(selector)+'?.cells[5]?.textContent')==expected['verdict'],'六维净距未沿用原判')
    ensure(w.js(q(selector)+'?.cells[6]?.textContent')=='证据不足','未获整场对照却产生表现变化')
    w.click(q(selector+' summary'))
    raw=json.loads(w.wait(q(selector+' pre')+'?.textContent'))
    ensure(raw['依据']==expected,'六维指标依据原件不符')
    picture(w,'lp-'+str(row['slot'])+'-six')
    w.click(q(DETAIL+' [data-page="lp"]'))


def _check_lp(w,row):
    ident=row['run_id']
    footer=q(DETAIL+' > footer > output')
    status=w.wait('(()=>{const v='+footer+'?.textContent;return v&&!v.startsWith("正在")&&v})()',timeout=120)
    ensure(ident in status and '已核对' in status,'明细未核对本次录制 · '+status)
    ms=row['metrics']['clearance']['ms']
    button=DETAIL+' [data-nearest]'
    target=w.js(q(button)+'.dataset.nearest')
    ensure(w.js(q(button)+'.dataset.at')==str(ms),'整场最小净距未关联到原判帧')
    ensure(w.js(q(DETAIL+' [data-whole-min]')+'.dataset.at')==str(ms),'净距指标与顶栏关联帧不同')
    events=DETAIL+' details[data-event]'
    obligation=row['obligations']
    expected=1 if obligation.get('bypass') and obligation.get('bypass_ms') is not None else 0
    ensure(_number(w,events)==expected,'绕行窗口数量与原评估不符')
    picture(w,'lp-'+str(row['slot'])+'-overview')
    if expected:
        w.click(q(events+' > summary'))
        start=w.js(q(events+' [data-event-start]')+'.dataset.at')
        ensure(start==str(obligation['bypass_ms']),'把规划时刻当成了实驶绕行起点')
        sections=obligation['events'].get('sections') or {}
        seen=w.js('Array.from(document.querySelectorAll("#product-run-report details[data-event] tr[data-obstacle]"),n=>n.dataset.obstacle)')
        ensure(set(sections).issubset(seen),'连续绕行窗口缺少实际过车对象')
        picture(w,'lp-'+str(row['slot'])+'-event')
        w.click(q(events+' > summary'))
    w.click(q(DETAIL+' [data-obstacles="all"] > summary'))
    link=DETAIL+' [data-obstacles="all"] tr[data-obstacle="'+target+'"] button[data-object]'
    ensure(w.js(q(link)+'.dataset.at')==str(ms),'逐对象净距与整场最近帧未互链')
    picture(w,'lp-'+str(row['slot'])+'-objects')
    return target,link


def _seek(w,row,target,link,run):
    w.click(q(link))
    w.wait('!'+q(DETAIL)+'?.open')
    w.wait('!!'+q(INSPECTOR+' [data-lp-inspector="'+row['run_id']+'"]'),timeout=120)
    ms=row['metrics']['clearance']['ms']
    w.wait(q(INSPECTOR+' .p2-frame-proof')+'?.dataset.time==='+json.dumps(str(ms)),timeout=120)
    painted=product_painted(w,run,ms)
    frame=run.at(ms)['frame']
    ensure(frame['clearance']==row['metrics']['clearance']['value'] and
           any(str(o['id'])==target for o in frame['objects']), '最近对象或净距与原生帧不符')
    text=w.js(q(INSPECTOR+' .p2-lp-link span')+'.textContent')
    ensure(target in text, '回放侧栏未核对最近对象')
    w.click(q(INSPECTOR+' .p2-lp-link button'))
    w.wait(q('#t100-layers')+'?.dataset.highlight==='+json.dumps(target))
    picture(w,'lp-'+str(row['slot'])+'-nearest',highlight=target)
    append(w.work,'lp-ui.jsonl',dict(slot=row['slot'],run_id=row['run_id'],object_id=target,ms=ms,
                                      original=row['metrics']['clearance'],side_panel=text,view=painted))
    w.click(q(INSPECTOR+' [data-lp-inspector]'))
    w.wait(q(DETAIL)+'?.open')
    w.wait('!!'+q(DETAIL+' [data-nearest]'),timeout=120)
    ensure(w.js(q(DETAIL+' [data-nearest]')+'.dataset.nearest')==target,'侧栏反查录制与最初对象不符')
    w.click(q(DETAIL+' [data-page="six"]'))
    w.click(q(DETAIL+' > footer [data-at]'))
    w.wait(q(INSPECTOR+' .p2-frame-proof')+'?.dataset.time==='+json.dumps(str(row['at_ms'])),timeout=120)
    verdict=product_painted(w,run,row['at_ms'])
    picture(w,'lp-'+str(row['slot'])+'-verdict',view=verdict)
    exit_player(w)


def run(w,service,positions):
    ensure(not service.historical and hasattr(service.catalog,'replay_index') and
           not service.sessions and not service.actions.supported and positions,
           '局部规划点验需要只读正式批次及已封存实录')
    rows=service.get('/api/p2/report',{})['runs']
    done=[]
    for n in positions:
        row,=[r for r in rows if r['slot']==n and r.get('complete') and r.get('obligations')]
        record=service.catalog.get(row['run_id'])
        row=dict(row,ego=record.manifest['snapshot']['p2_product']['ego'])
        ensure(row['metrics']['clearance'].get('value') is not None, '本位置无可复核的最近对象')
        _open(w,row)
        _check_six(w,row)
        target,link=_check_lp(w,row)
        w.click(q(DETAIL+' .p2-close'))
        w.click(button(PRIMARY,'关闭'))
        w.wait('!'+q(PRIMARY)+' && !'+q(DETAIL))
        _open(w,row,BATCH)
        w.wait('!!'+q(DETAIL+' [data-nearest]'),timeout=120)
        ensure(w.js(q(DETAIL+' [data-nearest]')+'.dataset.nearest')==target,'两个入口的最近对象不一致')
        first=row['obligations'].get('bypass_ms')
        if row['obligations'].get('bypass') and first is not None:
            w.click(q(DETAIL+' details[data-event] > summary'))
            w.click(q(DETAIL+' button[data-event-start]'))
            w.wait('!'+q(DETAIL)+'?.open')
            view=product_painted(w,record,first)
            picture(w,'lp-'+str(n)+'-begin',view=view)
            w.click(q(INSPECTOR+' [data-lp-inspector]'))
            w.wait('!!'+q(DETAIL+' [data-nearest]'),timeout=120)
        w.click(q(DETAIL+' [data-obstacles="all"] > summary'))
        _seek(w,row,target,link,record)
        done.append(dict(slot=n,run_id=row['run_id'],ego=row['ego'],object_id=target,
                         ms=row['metrics']['clearance']['ms'],verdict_ms=row['at_ms']))
        print('LP_REPORT_OK',n,target,flush=True)
    ensure(not service.sessions and not service.actions.supported, '只读核验中出现派发')
    return dict(slots=positions,results=done,openings=len(done))
