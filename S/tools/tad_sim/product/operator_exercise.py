"""Single native engineering exercise with an independently audited action.
No request is retried. No production position or acceptance slot is dispatched.
"""
import json

from P2.tests.native_review import button, q
from .contract import ensure, token
from .exercise import FOLLOW, OUTPUT, PANEL, click_current, recorded_reply
from .verify import append, picture, select_slot
from .world_exercise import key

DRILLS={3733:('reroute_accept',1),3734:('reroute_reject',1),
        3919:('confirm',2),3925:('confirm',3),3976:('reset',4)}


def check_original(run,case,body,reply):
    """Join the visible acknowledgement with its actual SDK inputs and C1 readback."""
    from p2_product.operator_input import response
    from p2_product.rebind_audit import verify
    ms=reply['source_ms']
    before=run.at(ms-50)['frame']
    f=run.at(ms)['frame']
    p=f['p2']
    d=p['decision']
    c=p['control']
    old=before['p2']
    permit=d['permission']
    receipt=c['receipt']
    ack=receipt['header']
    ensure(ms==f['sim_ms']==f['sdk_ms']==f['world']['ms']==ack['stamp_ms'] and
           run.run_id==body['run_id']==f['world']['token']==ack['instance']==p['context']['task'] and
           permit['context']==ack['context']==p['context'] and
           receipt['grant']==permit['grant'] and receipt['accepted'] is True and
           p['product']['ui_request']==body and p['product']['ui_receipts'].count(reply)==1 and
           0<=ms-body['at_ms']<=500 and not f['failed'] and not f['collision'] and
           response(body,ms,d,c,True)==('applied',reply['reason']),
           '屏幕、操作通道、执行回执或同周期 C1 证据不一致')
    action=body['action']
    # Reconstruct the exact visible frame and every intervening SDK tick.
    # The first clearable tick can arrive after a stale or disabled image.
    at=body['at_ms']
    ensure(at%50==0 and at<ms,'点击必须来自已完成的前一拍或更早的有效帧')
    observed=run.at(at)['frame']['resources']['wall_ns']
    finished=f['resources']['wall_ns']
    clocks=f.get('operator_clock') or {}
    sent=json.loads((run.path.parents[1]/'interactive/in'/body['request_id']).read_bytes())
    ensure(sent['request']==body and clocks.get('request_id')==body['request_id']
           and clocks.get('at_ms')==at and clocks.get('sdk_ms')==ms
           and clocks.get('submitted_ns')==sent['submitted_ns'] and observed==clocks.get('frame_ns')
           and observed<=sent['submitted_ns']<=clocks['received_ns']<=clocks['checked_ns']<=finished
           and clocks['checked_ns']-observed<=500_000_000,
           '点击画面、提交、接收及资格复核的独立单调时钟不完整或超过 500 ms')
    ensure(finished-observed<=500_000_000,
           '从点击画面来源到本拍结果记录超过 500 ms · %.3f ms'%((finished-observed)/1e6))
    for t in range(at,ms,50):
        packet=run.at(t)
        v=packet['frame']
        pv=v['p2']
        ensure(not packet.get('gaps') and packet.get('status')=='ok'
               and packet['sample_ms']==t==v['sim_ms']==v['sdk_ms']==v['world']['ms']
               and v['world']['token']==run.run_id and pv['context']==old['context']
               and action in pv['product']['operator_actions']
               and observed<=v['resources']['wall_ns']<=clocks['checked_ns'],
               '处置画面在操作前存在缺帧、时钟异常或上下文变化')
        if action.startswith('reroute_'):
            visible=pv['product']['reroute']
            ensure(visible['source_ms']==t and visible['state']=='pending'
                   and visible['pending']==old['decision']['product']['reroute']['pending']
                   and visible['pending']==pv['decision']['product']['reroute']['pending']
                   and visible['expires_ms']>ms,'处置画面未持有当前待批票据')
        else:
            shown=pv['product']['fault']
            ensure(shown['source_ms']==t and shown['clearable'] is True
                   and shown['id']==body['payload']['fault_id']
                   and shown['level']==(3 if action=='confirm' else 4)
                   and pv['control']['receipt']['accepted'] and pv['control']['receipt']['stopped']
                   and pv['decision']['permission']['phase']=='held',
                   '处置画面没有对应的故障解除资格或 C1 停稳实收')
    if action.startswith('reroute_'):
        prior=old['decision']['product']['reroute']['pending']
        event=p['input']['scene']['reroute']
        ensure(event['actor']=='S.operator' and event['ticket']==prior and
               event['id'].endswith('/operator/'+body['request_id']) and
               prior['digest']==body['payload']['candidate_id'] and
               prior['context']['route']==body['payload']['revision'] and prior['expires_ns']>ms*1000000,
               '授权未指向上一拍尚有效的原始候选')
        if action=='reroute_accept':
            ensure(verify(before,f,old['context'],case)==p['context'] and
                   receipt['stopped'] and not permit['move'], '原路线至新路线交接不完整')
        else:
            ensure(old['context']==p['context'] and 'route_transition' not in f and
                   not d['product']['reroute']['pending'], '拒绝后候选或原路线状态异常')
    else:
        fault=old['product']['fault']
        event=p['input']['scene']['operation_request']
        ensure(fault['clearable'] is True and fault['level']==(3 if action=='confirm' else 4) and
               fault['id']==body['payload']['fault_id']==event['session'] and
               event['id']==body['request_id'] and event['header']['source']=='operator' and
               old['context']==p['context'] and old['control']['receipt']['stopped'] and
               old['decision']['permission']['phase']=='held' and
               old['decision']['permission']['grant']+1==permit['grant'] and
               d['trajectory']['grant']==permit['grant'] and d['validation']['ok'],
               '未证实相同故障、旧授权撤销、新授权及重新校验的轨迹')
        if action=='reset':
            b=f['simulated_button']
            down=run.at(b['pressed_ms'])['frame']
            up=run.at(b['released_ms'])['frame']
            ensure(down['simulated_button']['pressed'] is True and
                   b['pressed_ms']<b['released_ms']<ms and b['pressed'] is False and
                   down['simulated_button']['session']==up['simulated_button']['session']==b['session']==event['session'] and
                   up['p2']['decision']['product']['interlocks'][0]['cleared'] is True and
                   not up['p2']['decision']['permission']['move'] and
                   not up['p2']['decision'].get('trajectory') and up['p2']['control']['receipt']['stopped'],
                   '没有独立的按下、松开并保持停车证据')
        else:
            outage=d['product']['outage']
            ensure(outage['locked'] and outage['released'] and ms-outage['restored_ms']>=500 and
                   outage['restored_ms']-outage['since_ms']==5000 and outage['frames']==100,
                   '五秒中断及恢复观察窗不完整')
    return dict(source_ms=ms,phase=permit['phase'],grant=permit['grant'],route=p['context']['route'],
                operator_clock=clocks,finish_ns=finished,
                speed=f['speed'],c1_grant=receipt['grant'],move=permit['move'])


def drive(w,service,slot):
    catalog=service.catalog
    action,choice=DRILLS[slot]
    ensure(not catalog.preflight and not catalog.bindings and not catalog.process and
           {'check','start',action}<=set(service.actions.supported),'需使用全新的工程桌面')
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    w.click(q('#product-config'))
    w.wait(q('#product-mission select[name=choice]')+'?.options.length===1343')
    field=q('#product-mission select[name=intervention]')
    w.click(q('#product-mission input[name=condition]'))
    key(w,'Tab',9)
    key(w,'Tab',9)
    w.wait('document.activeElement==='+field,4)
    for _ in range(choice):
        key(w,'ArrowDown',40)
    w.wait(field+'.selectedIndex==='+str(choice),4)
    msg=select_slot(w,slot)
    ensure(catalog.checked and catalog.checked[2]['slot']==slot and
           action in catalog.checked[2]['operator_actions'] and '不计正式位置' in msg and not catalog.process,
           '检查不属于当前人工处置演练 · '+msg)
    picture(w,'operator-config',slot=slot,action=action)
    print('OPERATOR_CHECK',slot,action,flush=True)
    w.click(button('#product-mission','确认导航'))
    w.wait('!!'+FOLLOW+' && !'+q('#product-mission')+' && !!'+q('#t100-decision.p2'),130)
    ident=catalog.current_id
    ensure(token(ident) and list(catalog.bindings)==[ident] and
           catalog.bindings[ident].freeze['interactive'] and not catalog.bindings[ident].freeze['acceptance'],
           '没有确认独立工程录制')
    append(w.work,'operator.jsonl',dict(run_id=ident,state=str(catalog.state),slot=slot,action=action))
    print('OPERATOR_LIVE',ident,catalog.state,flush=True)
    visible=q('.native-viewports')+'.dataset.time'
    w.wait(q('#t100-decision')+'?.dataset.run==='+json.dumps(ident)+'&&Number('+visible+')>=3000',30)
    control=q(PANEL+' [data-operation="'+action+'"]')
    if action.startswith('reroute_'):
        # Read the current native packet to find a real ticket, never inject a ticket or click an absent action.
        while True:
            stamp=int(w.js(visible))
            ensure(stamp<110000,'没有收到有效的改路候选')
            latest=service.live_product(for_action=True)
            packet=latest.get('packet') or {}
            current=(((packet.get('frame') or {}).get('p2') or {}).get('product') or {}).get('reroute') or {}
            if current.get('state')=='pending':
                ensure(latest['run']['run_id']==ident,'改路申请不属于本次运行')
                w.wait('Number('+visible+')>='+str(packet['sample_ms']),4)
                break
            w.wait('Number('+visible+')>='+str(stamp+300),6)
        w.click(button('#t100-decision','改路授权'))
        w.wait(q(PANEL)+'?.dataset.candidate',4)
        details=json.loads(w.js(q(PANEL)+'.dataset.candidate'))
    else:
        w.wait(q(PANEL)+'?.dataset.fault',110)
        details=json.loads(w.js(q(PANEL)+'.dataset.fault'))
        other='confirm' if action=='reset' else 'reset'
        ensure(w.js(q(PANEL+' [data-operation="'+other+'"]')+'.disabled'),'不同等级的操作未禁用')
        picture(w,'operator-locked',fault=details)
    w.wait('!!'+control+' && !'+control+'.disabled',20)
    ensure(not catalog.pending,'本机操作之前出现额外的自动指令')
    picture(w,'operator-ready',action=action,subject=details)
    click_current(w, control)
    final=w.wait("""(()=>{const n=%s,d=n?.dataset
      if(d?.action===%s&&['applied','rejected','unknown'].includes(d.status))
        return {...d,text:n.textContent}})()"""%(OUTPUT,json.dumps(action)),23)
    append(w.work,'operator.jsonl',dict(display=final))
    print('OPERATOR_REPLY',final,flush=True)
    ensure(final['run']==ident and token(final['request']) and final['status']=='applied',
           '操作没有取得有效回执 · '+str(final))
    reply=recorded_reply(service,ident,final['request'])
    body=catalog.pending[final['request']][1]
    ensure(reply['status']==final['status'] and reply['action']==action and
           reply['run_id']==ident and reply['request_id']==final['request'] and
           reply['reason'] in final['text'] and int(final['source'])==reply['source_ms'] and
           int(final['at'])==body['at_ms'],'屏幕与操作回执不符')
    append(w.work,'operator.jsonl',dict(request=body,reply=reply))
    picture(w,'operator-reply',reply=reply)
    w.click(q(PANEL+' .p2-close'))
    w.wait('Number('+visible+')>='+str(reply['source_ms']+1800),15)
    picture(w,'operator-after',run=ident,source_ms=int(w.js(visible)))
    catalog.monitor.join(260)
    ensure(not catalog.monitor.is_alive() and catalog.process.returncode==0 and
           len(catalog.pending)==1 and len(catalog.bindings)==1,'归档未结束或产生意外指令')
    run=catalog.get(ident)
    ensure(run.status=='complete' and run.audit()['status']=='verified','工程录制归档不完整')
    bound=check_original(run,catalog.bindings[ident].cases[slot],body,reply)
    ensure(not run.outcome['collision'] and run.outcome['measured_stop'] and
           (run.outcome['status']=='observed_stop' if action=='reroute_reject' else run.outcome['arrived']),
           '实际处置后未取得预期停车或到达证据 · '+str(run.outcome))
    append(w.work,'operator.jsonl',dict(original=bound,outcome=run.outcome))
    print('OPERATOR_ARCHIVE',ident,bound,run.outcome,flush=True)
