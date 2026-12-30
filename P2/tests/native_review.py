"""End-to-end mouse checks on the pinned S Electron application, in a private namespace."""
import base64
import json
from pathlib import Path
import time
from urllib.request import urlopen
from urllib.parse import urlsplit, unquote
import websocket

from P2.tools.catalog import require


class Window:
    def __init__(self,work,process):
        target = (work/'desktop/application/resources/app/build/electron/index.html').resolve()
        self.work = work
        end=time.monotonic()+85
        while time.monotonic()<end:
            require(process.poll() is None, 'TAD 桌面已退出，请查 desktop.log')
            try:
                with urlopen('http://127.0.0.1:8791/json/list',timeout=2) as response:
                    tabs=json.load(response)
                tab=next((t for t in tabs if unquote(urlsplit(t['url']).path)==str(target)),None)
                if tab:
                    self.sock=websocket.create_connection(tab['webSocketDebuggerUrl'],timeout=15,suppress_origin=True)
                    break
            except OSError:
                pass
            time.sleep(.2)
        else:
            raise TimeoutError('本次 S 原生应用未就绪')
        self.seq=0
        self.log=[]
        self.call('Runtime.enable')
        self.call('Page.bringToFront')

    def call(self,method,**params):
        self.seq+=1
        self.sock.send(json.dumps(dict(id=self.seq,method=method,params=params)))
        while True:
            msg=json.loads(self.sock.recv())
            if msg.get('id')==self.seq:
                if 'error' in msg:
                    raise ValueError(msg['error'])
                return msg['result']
            if msg.get('method')=='Runtime.exceptionThrown':
                self.log.append(str(msg['params'])[:700])

    def js(self,expression):
        result=self.call('Runtime.evaluate',expression=expression,returnByValue=True,awaitPromise=True)
        if 'exceptionDetails' in result:
            raise ValueError(result['exceptionDetails'].get('exception',{}).get('description'))
        return result['result'].get('value')

    def wait(self,expr,timeout=35):
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            value=self.js(expr)
            if value:
                return value
            time.sleep(.12)
        raise TimeoutError(expr[:350])

    def click(self,expr):
        self.wait("!!("+expr+") && !("+expr+").disabled")
        self.js("("+expr+").scrollIntoView({block:'center',inline:'center'})")
        xy=self.wait("""(()=>{const n=(%s);if(!n)return;
        const b=n.getBoundingClientRect(),x=b.x+b.width/2,y=b.y+b.height/2
        if(b.width>0&&b.height>0&&n.contains(document.elementFromPoint(x,y)))return {x,y}})()"""%expr,12)
        self.call('Input.dispatchMouseEvent',type='mouseMoved',**xy)
        for action in ('mousePressed','mouseReleased'):
            self.call('Input.dispatchMouseEvent',type=action,button='left',clickCount=1,**xy)

    def screenshot(self,name):
        data=base64.b64decode(self.call('Page.captureScreenshot',format='png')['data'])
        (self.work/(name+'.png')).write_bytes(data)


def q(css):
    return 'document.querySelector('+json.dumps(css)+')'


def button(css,name):
    return '[...document.querySelectorAll('+json.dumps(css+' button')+')].find(x=>x.textContent.trim()===('+json.dumps(name)+'))'


def seek(w,t):
    # Same HTML range input and event as the S native transport.
    w.js("(()=>{const n=document.getElementById('t100-replay-time');n.value="+str(t)+
         ";n.dispatchEvent(new Event('input',{bubbles:true}))})()")
    w.wait(q('.native-viewports')+'.dataset.time==='+json.dumps(str(t)))


def painted(w,run,t):
    token=run.run_id
    check=json.dumps(token)
    w.wait(q('#t100-layers')+'?.dataset.run==='+check+' && '+
           q('#t100-decision.p2')+'?.dataset.run==='+check+' && '+
           q('#t100-history .identity')+'?.dataset.runId==='+check+' && '+
           q('.native-viewports')+'?.dataset.time==='+json.dumps(str(t)))
    data=w.js("""(async()=>{
      const s=t100Native.player.wrapper.playerScene, m=s.egoMap.get('1')?.model
      const p=await (await fetch('http://127.0.0.1:8786/api/runs/'+%s+'/frame?native=1&sim_ms='+%d)).json()
      const xyz=(a,b)=>s.hadmap.ct.lonlat2xyz(a,b,0)
      const delta=(a,b)=>Math.hypot(a.x-b[0],a.y-b[1])
      const root=document.querySelector('#t100-layers'),d=document.querySelector('#t100-decision')
      const boxes=[...s.scene.children].filter(m=>m.userData?.recordedObjectId!=null)
      const actors=[...s.trafficVMap,...s.trafficPMap,...s.trafficOMap]
      const objects=p.native.objects.map(o=>{
         const b=boxes.find(b=>String(b.userData.recordedObjectId)===String(o.id))
         const a=b||actors.find(([id])=>String(id)===String(o.native_id??o.id))?.[1]?.model
         return {id:o.id,visible:!!a?.visible,error_m:a?delta(a.position,xyz(o.lon,o.lat)):null}
      })
      const c=root.querySelector('canvas'),pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data
      let lpPixels=0
      for(let i=0;i<pixels.length;i+=4)if(pixels[i]===56&&pixels[i+1]===237&&pixels[i+2]===193&&pixels[i+3]>0)lpPixels++
      return {token:root.dataset.run,t:Number(root.dataset.time),visible:!!m?.visible,egos:s.egoMap.size,
        error_m:delta(m.position,xyz(...p.native.ego)),objects,gp:p.native.gp?.length||0,lp:p.native.trajectory.length,lpPixels,
        status:p.status,path:Number(root.dataset.path),origin:d.dataset.origin,native_map:p.native.map,
        decision:d.textContent.slice(0,4600),summary:d.querySelector('section')?.textContent,
        world:root.querySelector('.world-tools output')?.textContent,
        sensor:root.querySelector('#t100-inset output')?.textContent,identity:document.querySelector('.identity').dataset.status}
    })()"""%(check,t))
    frame=run.at(t)['frame']
    p=frame['p2']
    require(data['token']==token and data['t']==t==frame['sim_ms'] and data['identity']==data['status']=='ok',
            '界面运行身份、帧时刻或录制状态不一致')
    require(data['visible'] and data['egos']==1 and data['error_m'] is not None and data['error_m']<.02,
            '原生 T100 不可见或位置误差超限 '+str(data['error_m']))
    require(len(data['objects'])==len(frame['objects']) and all(a['visible'] and a['error_m'] is not None
            and a['error_m']<.02 for a in data['objects']), '原生障碍物缺失或位置误差超限 '+str(data['objects']))
    require(data['path']==t//50+1 and bool(data['gp'])==p['gp']['ok'] and 'GP 缺失' not in data['world'] and
            data['lp']==len(frame['trajectory']) and data['origin']==p['decision'].get('origin',''),
            '轨迹、GP 或决策来源不符 '+str({k:v for k,v in data.items() if k!='decision'}))
    require('P2.0.0-MVP' in data['decision'] and 'C1.0.0' in data['decision'] and
            frame['p2']['control']['reason'] in data['decision'], '版本或实际控制状态不符')
    if frame['trajectory'] and p['decision']['trajectory']['behavior']!='stop':
        require(data['lpPixels']>0, '轨迹已传入但图层未绘制')
    if p['decision'].get('origin')=='independent_guard':
        require('独立保护' in data['decision'] and '缺测' in data['decision'],'保护路径误作 NAV 输出')
    if p['case_id']=='M10' and t==5000:
        require('过期' in data['sensor'],'未显示失效感知')
    return data


def analysis(w,run,t):
    w.click(button('#t100-decision','时间线与证据'))
    w.wait(q('#t100-analysis canvas')+'?.height>240')
    w.wait(q('#t100-analysis section')+'?.textContent.includes("本帧原始证据")')
    expr="[...document.querySelectorAll('#t100-analysis summary')].find(x=>x.textContent==='本帧原始证据')"
    hint=w.wait("""[...document.querySelectorAll('#t100-analysis output')].find(n=>n.textContent.includes('Jerk'))?.textContent""")
    require('实速' in hint and '加速度' in hint and 'Jerk' in hint,'缺少运动曲线')
    if not w.js('('+expr+').parentElement.open'):
        w.click(expr)
    raw='('+expr+").parentElement.querySelector('pre')"
    w.wait("!!("+raw+")?.textContent")
    actual=w.js("(()=>{const f=JSON.parse(("+raw+").textContent);return {t:f.sim_ms,token:f.p2.context.task,"+
                "x:f.x,y:f.y,speed:f.speed,acceleration:f.acceleration,jerk:f.jerk,control:f.p2.control.receipt,"+
                "applied:f.control,brake:f.p2.control.brake,stop:f.p2.control.diagnostics?.stop??null,"+
                "stop_view:f.p2.stop_view??null,pauses:f.p2.decision.pauses??null,"+
                "ld:f.p2.decision.constraints?.reason??null,lp:f.p2.decision.trajectory?.reason??null,"+
                "event_results:f.p2.decision.event_results??null,c1:f.p2.control.reason,"+
                "lease_received:f.p2.control.diagnostics?.lease_received??null,"+
                "lease_enabled:f.p2.control.diagnostics?.lease_enabled??null,"+
                "phase:f.p2.decision.permission.phase,reason:f.p2.decision.permission.reason}})()")
    f=run.at(t)['frame']
    require(actual['token']==run.run_id and actual['t']==t and
            all(actual[k]==f[k] for k in ('x','y','speed','acceleration')) and
            (t==0 or f.get('jerk') is None or actual['jerk']==f['jerk']) and
            actual['control']==f['p2']['control']['receipt'] and actual['applied']==f['control'] and
            actual['brake']==f['p2']['control']['brake'] and
            actual['stop']==(f['p2']['control'].get('diagnostics') or {}).get('stop') and
            actual['stop_view']==f['p2'].get('stop_view') and
            actual['pauses']==f['p2']['decision'].get('pauses') and
            actual['ld']==(f['p2']['decision'].get('constraints') or {}).get('reason') and
            actual['lp']==(f['p2']['decision'].get('trajectory') or {}).get('reason') and
            actual['event_results']==f['p2']['decision'].get('event_results') and
            actual['c1']==f['p2']['control']['reason'] and
            all(actual[k]==(f['p2']['control'].get('diagnostics') or {}).get(k)
                for k in ('lease_received','lease_enabled')) and
            actual['phase']==f['p2']['decision']['permission']['phase'] and
            actual['reason']==f['p2']['decision']['permission']['reason'],'时间线指向的原始帧与录制不一致')
    w.click(button('#t100-analysis','收起分析'))
    return dict(curves=hint,raw=actual)


def protection(w,run,row,work,at):
    """Click the real adjacent-frame control and confirm the raw applied command."""
    markers=(row.get('evidence') or {}).get('markers',[])
    for m in markers:
        if m['label']!='下一拍实际制动':
            continue
        end=m['at_ms']
        start=end-50
        if start!=at:
            seek(w,start)
        before=painted(w,run,start)
        if row['repeat']==1:
            w.screenshot(row['case_id']+'-revoke-'+str(start))
        control="[...document.querySelectorAll('#t100-decision button')].find(b=>b.textContent.startsWith('查看下一拍实际'))"
        w.click(control)
        after=painted(w,run,end)
        first=run.at(start)['frame']
        second=run.at(end)['frame']
        p=first['p2']
        applied=second['control']
        mode=(p['control'].get('diagnostics') or {}).get('stop') or {}
        require(applied['source_ms']==start and applied['brake']==p['control']['brake']
                and applied['throttle']==0 and applied['brake']>0,'制动命令与下一拍实测不符')
        if mode.get('mode')=='controlled':
            require('受控停车' in before['decision'] and '仅供停车' in before['decision']
                    and '本拍实际制动' in after['decision'] and '制动量一致' in after['decision'],
                    '界面未呈现受控停车、独立停车见证或下一拍施加的制动')
        observed=analysis(w,run,end)
        if row['repeat']==1:
            w.screenshot(row['case_id']+'-applied-'+str(end))
        proof=dict(run_id=run.run_id,case_id=row['case_id'],repeat=row['repeat'],at_ms=end,
                   before=before,view=after,analysis=observed)
        with (work/'braking.jsonl').open('a') as file:
            print(json.dumps(proof,ensure_ascii=False,allow_nan=False),file=file,flush=True)
        print('BRAKE',row['case_id'],row['repeat'],start,end,flush=True)
        at=end


# Supplemental desktop samples for the fixed T100 MVP profile. These positions
# are review points, not inferred task or safety outcomes. Query the recorder
# and the rendered decision independently, including the stop receipt.
DECISIONS = {
    'M04': {
        38100: ('LD　沿用静障占用轮廓 #1073741825', '正在回归原路线 #1073741825（沿用静障占用轮廓）'),
        46150: ('LD　本帧未检出目标', '正在回归原路线 #1073741825（沿用静障占用轮廓）'),
        47850: ('LP　跟踪 · 沿路线行驶',),
    },
    'M05': {
        14900: ('道路阻塞 #1073741825 · 请求停车', '停稳　未停稳'),
        15900: ('道路阻塞 #1073741825 · 请求停车', '停稳　已确认'),
    },
    'M08': {
        5000: ('暂停来源　用户暂停',),
        10000: ('暂停来源　无', 'NAV　恢复条件已复核', '停稳　已确认'),
    },
    'M09': {
        5500: ('暂停来源　用户暂停、上游暂停',),
        9000: ('暂停来源　上游暂停', '用户 · 收到解除暂停请求 · 已受理', '停稳　已确认'),
        12000: ('暂停来源　无', 'NAV　恢复条件已复核', '停稳　已确认'),
        12050: ('暂停来源　无', '停稳　未停稳'),
    },
}


def decision_points(item):
    if item.get('deadline_evidence') and item['verdict'].startswith('功能符合'):
        return DECISIONS.get(item['case_id'], {})
    return {}


def decision_frames(w, run, row, work):
    points = decision_points(row)
    token = run.run_id
    reason = 'c1_lease_expired_or_withheld'
    denied = row['at_ms']
    # Older recordings have no adjacent-brake marker at a control rejection.
    # Use only the actual C1 rejection and its separately recorded next frame.
    if row['verdict'].startswith('失败') and denied < run.manifest['last_ms']:
        c = run.at(denied)['frame']['p2']['control']
        if c.get('reason') == reason and c['receipt']['accepted'] is False:
            points = {denied: ('C1 拒绝执行','运动租约已过期或未获放行','指令未受理'),
                      denied+50: ('独立保护','本拍实际制动','前拍指令未确认采纳')}
    for t, labels in points.items():
        if t == denied+50 and denied in points and row['verdict'].startswith('失败'):
            w.click("[...document.querySelectorAll('#t100-decision button')].find(b=>b.textContent.startsWith('查看下一拍实际'))")
        else:
            seek(w,t)
        view = painted(w,run,t)
        require(all(label in view['summary'] for label in labels),
                '决策摘要未呈现实录状态 '+str((row['case_id'],t,labels)))
        f = run.at(t)['frame']
        c = f['p2']['control']
        if c['reason'] == reason and not c['receipt']['accepted']:
            diag = c['diagnostics']
            if diag['lease_received'] is True and diag['lease_enabled'] is False:
                require('租约　已实收 · 未启用' in view['decision'], '实收租约被误作已启用')
            require('实收间隔　缺测' in view['decision'] or diag.get('lease_gap_s') is not None,
                    '缺少租约间隔时应显示缺测')
        if row['verdict'].startswith('失败') and t == denied+50:
            prior = run.at(denied)['frame']['p2']['control']
            actual = f['control']
            require(view['origin'] == 'independent_guard' and
                    '由独立保护层处理' in view['summary'] and
                    actual['source_ms'] == denied and actual['brake'] == prior['brake'] > 0 and
                    actual['throttle'] == 0 and actual['accepted'] is False,
                    '拒绝执行的下一拍须有独立保护、实际制动及对应来源')
        if row['repeat'] == 1 or row['verdict'].startswith('失败'):
            w.screenshot(row['case_id']+'-decision-'+str(t))
        inspected = analysis(w,run,t)
        proof = dict(run_id=token,case_id=row['case_id'],repeat=row['repeat'],at_ms=t,
                     view=view,analysis=inspected)
        with (work/'decisions.jsonl').open('a') as output:
            print(json.dumps(proof, ensure_ascii=False, allow_nan=False),file=output,flush=True)
        print('DECISION',row['case_id'],row['repeat'],t,flush=True)


def playback(w,catalog,row,work):
    token=row['run_id']
    run=catalog.get(token)
    key=row['case_id']+'-'+str(row['repeat'])
    pair={}
    for entry in ('report','playlist'):
        if entry=='report':
            w.click(q('#t100-p2-report'))
            target=q('#t100-p2-dialog button[data-p2-run="'+token+'"]')
            w.wait("!!"+target)
            shown=w.js("""(()=>{const b=%s,cell=b.closest('tr').cells[1]
              return {verdict:cell.firstChild.textContent,recording:cell.querySelector('[data-recording]')?.dataset.recording,
                run_id:b.dataset.p2Run,enabled:!b.disabled,reason:b.closest('tr').cells[2].title}})()""" % target)
            require(shown['verdict']==row['verdict'] and shown['recording']=='complete' and
                    shown['enabled'] is True and shown['run_id']==token and shown['reason']==row['reason'],
                    '报告在屏幕上的结论、原因、运行或可回放状态与当前证据不一致')
            at=int(w.js(target+'.dataset.at'))
            timing=w.js(target+".closest('tr').querySelector('[data-deadline]')?.textContent")
            d=row.get('deadline_evidence')
            if d:
                require(timing and '独立时限回执' in timing and '原生逐周期超时字段' in timing,
                        '报告缺少分列的调度时限证据')
                if d.get('native_flags')=='absent':
                    require('未提供' in timing,'界面误报原生逐周期标志')
                if d.get('verified'):
                    require('已核验 '+str(run.manifest['frame_count'])+' 拍' in timing,
                            '时限回执未绑定实录帧数')
                else:
                    require('已核验' not in timing,'界面误报独立时限回执')
            require(at==row['at_ms'],'报告未正确定位判定时刻')
            if key=='M01-1':
                w.screenshot('report')
        else:
            target=q('#t100-project-recordings button[data-run-id="'+token+'"]')
            at=0
        w.click(target)
        located=painted(w,run,at)
        if entry=='playlist' and row['at_ms']!=0:
            seek(w,row['at_ms'])
            checked=painted(w,run,row['at_ms'])
        else:
            checked=located
        if row['repeat']==1 and entry=='report':
            w.screenshot(key+'-recording')
        inspected=analysis(w,run,row['at_ms'])
        pair[entry]=dict(opened_ms=at,view=checked,analysis=inspected)
        if entry=='report':
            pair[entry]['deadline']=timing
            pair[entry]['shown']=shown
            protection(w,run,row,work,at)
            if catalog.freeze['repetitions']==3:
                decision_frames(w,run,row,work)
        w.click(button('#t100-history','退出回放'))
        w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision'))
    require(pair['report']['analysis']['raw']==pair['playlist']['analysis']['raw'],'两个入口定位的记录不一致')
    receipt=dict(run_id=token,case_id=row['case_id'],repeat=row['repeat'],at_ms=row['at_ms'],
                 verdict=shown['verdict'],entries=pair)
    with (work/'playback.jsonl').open('a') as file:
        print(json.dumps(receipt,ensure_ascii=False,allow_nan=False),file=file,flush=True)
    print('BOTH',key,token,row['at_ms'],flush=True)
    markers=(row.get('evidence') or {}).get('markers',[])
    focus=next((p['at_ms'] for p in markers if p['label']=='场景判定'),None)
    if focus is not None and focus!=row['at_ms']:
        # The peak may follow the scenario trigger. Exercise both paths on
        # every affected recording, including repeats and failed attempts.
        w.click(q('#t100-p2-report'))
        target=q('#t100-p2-dialog button[data-p2-run="'+token+'"]')
        w.wait('!!'+target)
        marker=target+".closest('tr').querySelector("+json.dumps('button[data-p2-at="'+str(focus)+'"]')+')'
        w.wait('!!'+marker)
        w.click(marker+".closest('details').querySelector('summary')")
        w.click(marker)
        view=painted(w,run,focus)
        if row['repeat']==1:
            w.screenshot(key+'-focus')
        observed=analysis(w,run,focus)
        proof=dict(run_id=token,case_id=row['case_id'],repeat=row['repeat'],at_ms=focus,
                   view=view,analysis=observed)
        with (work/'focus.jsonl').open('a') as file:
            print(json.dumps(proof,ensure_ascii=False,allow_nan=False),file=file,flush=True)
        w.click(button('#t100-history','退出回放'))
        w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision'))
        print('FOCUS',key,focus,flush=True)
    # In addition to the two required entrances, verify a real indicator link
    # on the first repeat of each affected case, retaining disabled/missing data.
    if row['repeat']==1:
        for metric,m in (row.get('metrics') or {}).items():
            if m.get('verdict')!='失败' or m.get('ms') is None:
                continue
            at=int(m['ms'])
            w.click(q('#t100-p2-report'))
            target=q('#t100-p2-dialog button[data-p2-run="'+token+'"]')
            w.wait('!!'+target)
            detail=target+".closest('tr').querySelector('.p2-metrics').closest('details')"
            w.click(detail+".querySelector('summary')")
            # Build the selector entirely from the frozen metric identifier.
            btn=detail+'.querySelector('+json.dumps('button[data-metric="'+metric+'"]')+')'
            w.wait('!!'+btn)
            w.js('('+btn+").scrollIntoView({block:'center'})")
            w.screenshot(key+'-'+metric)
            w.click(btn)
            view=painted(w,run,at)
            inspected=analysis(w,run,at)
            evidence=dict(run_id=token,case_id=row['case_id'],repeat=row['repeat'],
                          metric=metric,ms=at,value=m['value'],view=view,analysis=inspected)
            with (work/'metric-clicks.jsonl').open('a') as file:
                print(json.dumps(evidence,ensure_ascii=False,allow_nan=False),file=file,flush=True)
            w.click(button('#t100-history','退出回放'))
            w.wait('!'+q('#t100-history')+' && !'+q('#t100-decision'))
            print('METRIC',key,metric,at,flush=True)


def verify(work,catalog,process,mode):
    w=Window(work,process)
    try:
        w.wait("document.querySelector('#app')?.__vue_app__ && !!document.querySelector('#shortcut-play')")
        if not w.js("!!"+q('#t100-project-recordings')):
            w.click(q('#shortcut-play'))
        w.wait('!!'+q('#t100-p2-report'))
        print('S_UI_READY',flush=True)
        if mode=='live':
            w.wait("""(async()=>{const p=await(await fetch('http://127.0.0.1:8786/api/p2/live')).json();
                    return !!p.packet && p.packet.sample_ms>1000})()""")
            w.click(q('#t100-p2-live'))
            w.wait('!!'+q('#t100-p2-follow')+' && !!'+q('#t100-decision.p2')+'?.dataset.run')
            token=w.js(q('#t100-decision.p2')+'.dataset.run')
            run=catalog.get(token)
            clock="Number("+q('#t100-layers')+"?.dataset.time)"
            t0=w.js(clock)
            w.wait(clock+'>'+str(t0))
            w.click(q('#t100-p2-follow'))
            w.wait(q('#t100-p2-follow')+".textContent!=='暂停查看'")
            time.sleep(.3)
            t1=w.js(clock)
            w.screenshot('live')
            w.click(button('#t100-decision','时间线与证据'))
            w.wait(q('#t100-analysis canvas')+'?.height>240')
            w.wait(q('#t100-analysis section')+'?.textContent.includes("本帧原始证据")')
            w.screenshot('live-analysis')
            t2=run.at(None)['sample_ms']
            require(t2>t1>t0 and w.js(clock)==t1,'暂停查看影响了 S 仿真或时间未推进')
            w.click(q('#t100-p2-follow'))
            w.wait(clock+'>'+str(t2))
            t3=w.js(clock)
            require(run.at(t3)['frame']['p2']['context']['task']==token and
                    w.js(q('#t100-decision.p2')+'.dataset.run')==token,'实况串帧')
            result=dict(run_id=token,case_id=run.manifest['condition']['case_id'],
                        initial_ms=t0,paused_view_ms=t1,continued_drive_ms=t2,resumed_view_ms=t3)
            (work/'live.json').write_text(json.dumps(result))
            print('LIVE',result,flush=True)
            return
        rows=[r for r,_ in catalog.rows() if r['complete']]
        require(rows,'缺少可播放的录制')
        for row in rows[:1] if mode=='smoke' else rows:
            playback(w,catalog,row,work)
    except BaseException:
        w.screenshot('check-failed')
        print(w.js("document.body.innerText.slice(-1700)"),w.log[-2:],flush=True)
        raise
    finally:
        w.sock.close()
