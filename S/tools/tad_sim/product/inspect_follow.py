"""Click the engineering follow report and playlist. No execution or configuration channel."""
import json

from P2.tests.native_review import q
from .contract import ensure
from .inspect_trace import exit_player
from .verify import append, picture, product_painted, report_row

BOX = '#product-follow-review'


def _surface(w, row, record):
    ident = row['run_id']
    w.wait(q(BOX)+'?.open')
    footer = q(BOX+' footer output')
    status = w.wait('(()=>{const s='+footer+'?.textContent;return s&&!s.startsWith("正在")&&s})()',timeout=60)
    ensure(w.js(q(BOX)+'.dataset.followVerified') == ident, '跟车原件未核实 · '+status)
    shown = w.js("""(root=>{
      const body=root.querySelector('section'), canvas=body.querySelector('canvas')
      const pixels=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data
      const counts=[0,0,0]
      for(let i=0;i<pixels.length;i+=4) {
        if(pixels[i]===67 && pixels[i+1]===223 && pixels[i+2]===198)counts[0]++
        if(pixels[i]===128 && pixels[i+1]===182 && pixels[i+2]===255)counts[1]++
        if(pixels[i]===255 && pixels[i+1]===196 && pixels[i+2]===132)counts[2]++
      }
      return {pixels:counts,frame:root.dataset.followVerified,
        cursor:Number(body.querySelector('[data-follow-cursor]').dataset.followCursor),
        fit:body.scrollWidth<=body.clientWidth+1&&root.scrollWidth<=root.clientWidth+1,
        links:[...body.querySelectorAll('[data-follow-at]')].map(b=>Number(b.dataset.followAt)),
        table:[...body.querySelectorAll('[data-follow-segment]')].map(r=>[...r.cells].map(c=>c.textContent)),
        title:body.querySelector('.p2-follow-status').textContent,
        tail:body.querySelector('.p2-follow-tail').textContent}
    })("""+q(BOX)+')')
    window = row['obligations']['events']['timed_follow']
    changes = window['changes']
    ensure(shown['fit'] and all(n>40 for n in shown['pixels']) and shown['frame']==ident and
           shown['title']==row['verdict']+row['reason'] and len(shown['table'])==len(changes)
           and shown['cursor']==changes[0]['ms'], '跟车表格、原判、曲线像素或初始时刻不符 · '+str(shown))
    def time(ms):
        return '未证实' if ms is None else f'{ms/1000:.3f} s'
    for values, change in zip(shown['table'],changes):
        times = [change[k] for k in ('ms','response_ms','applied_ms')]
        delays = '缺证' if change['lag_ms'] is None else f"{change['decision_lag_ms']} / {change['lag_ms']} ms"
        ensure(values==[f"{change['from_mps']:.1f} → {change['to_mps']:.1f}",
                        *map(time,times),delays,f"{change['min_gap_m']:.3f} m"],
               '逐段目标、指令、实测响应或区间最小净距不符')
    # Real click, followed by an independent frame read for the selected cursor.
    canvas = q(BOX+' canvas')
    w.click(canvas)
    current = int(w.wait('(()=>{const v=Number('+q(BOX+' [data-follow-cursor]')+
                         '.dataset.followCursor);return v!=='+str(shown['cursor'])+'&&v})()'))
    ensure(current%50==0 and 0<=current<=90000,'光标没有定位到实录帧')
    f = record.at(current)['frame']
    text = w.js(q(BOX+' .p2-follow-readout')+'.innerText')
    ensure(all(v in text for v in (time(current), f"前车 {f['objects'][0]['speed']:.3f} m/s",
           f"主车 {f['speed']:.3f} m/s",f"净距 {f['clearance']:.3f} m",
           f"主车加速度 {f['acceleration']:.4f} m/s²")), '选帧读数不同于原始帧 · '+text)
    shown.update(clicked_ms=current,clicked_readout=text)
    return shown


def _proof(w, row, record, shown):
    summary = q(BOX+' details[data-follow-raw] > summary')
    w.click(summary)
    raw=json.loads(w.wait(q(BOX+' details[data-follow-raw] pre')+'?.textContent'))
    w.click(summary)
    ensure(raw['run_id']==row['run_id']==record.run_id and
           raw['window']==row['obligations']['events']['timed_follow'] and
           raw['proof']['archive']==row['evidence']['archive'] and raw['verdict']==row['verdict'] and
           raw['acceptance'] is raw['passed'] is False and raw['at_ms']==row['at_ms'] and
           raw['audit']['accepted_frames']==1801 and raw['audit']['applied_pairs']==1800,
           '跟车曲线原件与评估或运行号不符')
    expected=[]
    for s,change in zip(raw['segments'],raw['window']['changes'],strict=True):
        expected.append(change['ms'])
        if s['command']:
            expected.extend((change['response_ms'],change['applied_ms']))
    for s in raw['segments']:
        pair=s['strengthening'] or s
        if not pair['command']:
            continue
        cmd=pair['command']['ms']
        obs=pair['observed']['ms']
        now=record.at(cmd)['frame']
        after=record.at(obs)['frame']
        actual=now['p2']['control']
        ensure(cmd+50==obs and pair['delivery']['source_ms']==after['control']['source_ms']==cmd and
               actual['receipt']['accepted'] is after['control']['accepted'] is True and
               actual['receipt']['header']['sequence']==pair['delivery']['request_sequence'] and
               now['speed']==pair['command']['ego_mps'] and after['speed']==pair['observed']['ego_mps'] and
               all(actual[k]==after['control'][k]==pair['delivery'][k] for k in ('throttle','brake')),
               '原始 C1 指令与下一拍未逐段闭合')
        if s['strengthening']:
            ensure(s['command'] is s['observed'] is None and s['onset']['brake']<actual['brake'] and
                   after['acceleration']<now['acceleration']<0, '补充时刻被混作原始匹配响应')
            expected.extend((cmd,obs))
    ensure(shown['links']==expected+[80000,90000], '变速、响应、补充观测或末段链接不符')
    return raw


def run(w, service, positions=None):
    ensure(not positions and not service.historical and not service.sessions and not service.actions.supported
           and getattr(service.catalog,'diagnostics',False), '跟车点验仅读取已关闭的工程录制')
    rows=service.get('/api/p2/report',{})['runs']
    selected=[r for r in rows if r.get('obligations',{}).get('events',{}).get('timed_follow',{}).get('changes')]
    ensure(selected and len({r['run_id'] for r in selected})==len(selected),'缺少完整变速跟车工程录制')
    checks=[]
    for row in selected:
        ident,n=row['run_id'],row['slot']
        record=service.catalog.get(ident)
        first=None
        for entry,width,height in [('report',1600,960),('playlist',1200,720)]:
            w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
            host='#t100-p2-dialog' if entry=='report' else '#t100-project-recordings'
            action=q(host+' button[data-follow-run="'+ident+'"]')
            if entry=='report':
                w.click(q('#t100-p2-report'))
                report_row(w,row,action)
            w.wait('!!'+action)
            w.click(action)
            shown=_surface(w,row,record)
            label=f'follow-{n}-{entry}'
            picture(w,label+'-chart',run_id=ident,ms=shown['clicked_ms'])
            raw=_proof(w,row,record,shown)
            ensure(first is None or raw==first,'两入口未使用同一组原件')
            first=raw
            section=raw['segments'][0 if entry=='report' else -1]
            pair=section['strengthening'] or section
            field='command' if entry=='report' else 'observed'
            target=pair[field]['ms'] if pair[field] else section['onset']['ms']
            button=q(BOX+' button[data-follow-at="'+str(target)+'"]')
            w.js(button+'.scrollIntoView({block:"center"})')
            ensure(w.js("""(b=>{const r=b.getBoundingClientRect();return b.contains(
                   document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})("""+button+')'),
                   '跟车关键帧按钮被遮挡')
            if entry=='playlist':
                picture(w,label+'-detail',run_id=ident,ms=target)
            w.click(button)
            w.wait('!'+q(BOX),timeout=60)
            observed=product_painted(w,record,target)
            ensure(observed['t']==target and observed['run_id']==ident,'定位后运行号或实录时刻错误')
            picture(w,label+'-frame',view=observed)
            append(w.work,'follow-review.jsonl',dict(entry=entry,width=width,height=height,slot=n,
                   run_id=ident,shown=shown,raw=raw,at_ms=target,view=observed))
            exit_player(w)
            checks.append(dict(entry=entry,slot=n,run_id=ident,ms=target))
            print('FOLLOW_REVIEW_OK',n,entry,target,flush=True)
    ensure(not service.sessions and not service.actions.supported,'只读点验期间出现发车操作')
    return dict(slots=[r['slot'] for r in selected],results=checks,openings=len(checks))
