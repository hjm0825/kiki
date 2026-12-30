"""Project only measured data. An absent module or field remains absent."""
from .scenarios import STEP


def product_frame(ms,frame,decision,packet,control,setup):
    raw=decision.get('product') or {}
    timing=decision.get('elapsed_us') or {}
    task=packet['ego']['header']['context']['task']
    out={'constraints':[],'events':[]}
    if isinstance(setup.get('deployment'),dict):
        from .deployment import installed_identity
        out['installation']=installed_identity(setup['deployment'])
    def module(key,status,source,reason,reported=None,*,stamp=ms,duration=None,version='P2.0.0'):
        if not status or stamp is None:
            return
        row=dict(state=str(status),reason=reason or '',instance=task,source_ms=stamp,version=version)
        if reported is not None:
            row['output']=reported
        if duration is not None:
            row['elapsed_ms']=duration/1000.
        out[key]=row
        if source:
            row['input']=source
    p=decision['permission']
    summary=setup.get('summary')
    t=setup.get('elapsed_us',{})
    if summary:
        module('map','loaded',None,'',dict(map=p['context']['map'],scene=p['context']['scene']),
               stamp=setup['now_ms'],duration=t.get('map'))
        module('gp','planned',p['context']['route'],'',summary,stamp=setup['now_ms'],duration=t.get('gp'))
    elif 'gp' in t:
        module('gp','rejected',None,setup['check']['reason'],stamp=setup['now_ms'],duration=t['gp'])
    if decision.get('mission'):
        module('task',p['phase'],dict(task=task),decision['mission'].get('reason'),decision['mission'])
    if raw.get('navigation'):
        module('navigation',raw['navigation'],dict(commit=raw.get('commit')),p['reason'],p,
               duration=timing.get('nav'))
    if raw.get('operation'):
        module('operation',raw['operation'],None,'')
    obs=packet['observations']
    module('perception','observed' if obs['complete'] else 'missing',obs['header']['sequence'],'',
           dict(objects=len(obs['objects']),valid_until=obs['header']['expires_ms']),stamp=obs['header']['stamp_ms'])
    if ld:=raw.get('ld'):
        module('ld',('invalid' if not ld['valid'] else 'stop' if ld['stop'] else 'evaluated'),
               obs['header']['sequence'],ld['reason'],ld,duration=timing.get('ld'),stamp=ld['source_ns']//1000000)
    if lp:=raw.get('lp'):
        module('lp',lp['intent'] if lp['accepted'] else 'rejected',obs['header']['sequence'],lp['reason'],
               {k:v for k,v in lp.items() if k not in ('timed','scores')},duration=timing.get('lp'),
               stamp=lp['source_ns']//1000000)
    if ack:=control.get('receipt'):
        diagnostics=control.get('diagnostics') or {}
        module('control',control.get('state'),dict(grant=ack['grant'],sequence=ack['header']['sequence']),
               control.get('reason'),ack,stamp=ack['header']['stamp_ms'],
               duration=diagnostics.get('processing_ns',0)/1000 if 'processing_ns' in diagnostics else None,
               version='C1.0.0')
    for e in raw.get('constraints',()):
        first=e['since_ns']//1000000
        out['constraints'].append(dict(**e,source_ms=ms,first_ms=first,state='active',
                                       event_id=f"{e['source']}/{e['id']}/{e['revision']}/{first}"))
    if raw.get('guard'):
        out['protection']=raw['guard']
    for act,ack in zip(packet['events'],decision.get('event_results',())):
        out['events'].append(dict(id=f"{act['header']['source']}:{act['header']['sequence']}",
                    source_ms=ms,reason=ack['reason'],state='accepted' if ack['ok'] else 'rejected'))
    if rr:=raw.get('reroute'):
        ticket=rr.get('pending') or {}
        out['reroute']=dict(rr,state='pending' if ticket else rr['status'],source_ms=ms)
        if ticket:
            out['reroute'].update(candidate_id=ticket['digest'],revision=ticket['context']['route'],
                                  expires_ms=ticket['expires_ns']//1000000)
        if receipt:=rr.get('ack'):
            out['events'].append(dict(id=receipt['id'],source_ms=receipt['source_ms'],
                                      reason=receipt['reason'],state=receipt['status']))
    if frame.get('actuator_delivery'):
        out['actuator']=dict(frame['actuator_delivery'],link=frame['execution_link'])
    if raw.get('interlocks'):
        out['interlocks']=raw['interlocks']
        item=max(raw['interlocks'],key=lambda h:h['level'])
        out['fault']=dict(item,source_ms=ms,clearable=False,state='latched')
    for name in ('incident','localization','outage','operation_reply','takeover'):
        if value:=raw.get(name):
            out[name]=dict(value,source_ms=ms)
    if response:=(raw.get('incident') or {}).get('ack'):
        out['events'].append(dict(id=response['id'],source_ms=response['source_ms'],
                                  reason=response['reason'],state=response['status']))
    if raw.get('blockage'):
        out['blockage']=raw['blockage']
    if p['phase']=='fault' and (out.get('fault') or {}).get('level',0)<3:
        out['fault']=dict(id=f"{task}/{p['grant']}",level=3,source_ms=ms,clearable=False,
                          state='latched',reason=p['reason'])
    return out
