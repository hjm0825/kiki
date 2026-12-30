"""Bound replay-only navigation points collected during the native marker pass."""

from .contract import stamp, token


def event_rows(product, ms, slot):
    """Bind an observation to this tick and to the dispatch position, never to other runs."""
    events = product.get('events')
    if not isinstance(events, list):
        return
    names = {'incident':'专项处置','reroute':'路线处置'}
    for group,name in names.items():
        record = product.get(group)
        if not isinstance(record,dict) or not stamp(record.get('source_ms')) or record['source_ms'] != ms:
            continue
        ack = record.get('ack')
        if not isinstance(ack,dict):
            continue
        code = ack.get('id')
        if (not stamp(slot) or not 1 <= slot <= 4026 or not isinstance(code,str) or
                not code.startswith(f'P{slot}/') or not code.partition('/')[2] or
                not stamp(ack.get('source_ms')) or ack['source_ms'] != ms or
                ack.get('status') not in ('accepted','applied','rejected') or
                not isinstance(ack.get('reason'),str) or not ack['reason'].strip()):
            continue
        same = [e for e in events if isinstance(e,dict) and e.get('id')==code]
        if (len(same)!=1 or not stamp(same[0].get('source_ms')) or same[0]['source_ms']!=ms or
                same[0].get('state')!=ack['status'] or same[0].get('reason')!=ack['reason']):
            continue
        row = dict(ms=ms,kind=group,label=name+' · '+ack['reason'],ack=ack,event=same[0])
        if group=='reroute' and ack.get('op')=='wait' and ack['reason']=='simulation_clock_freeze_verified':
            proof = ack.get('evidence')
            freeze = proof.get('freeze') if isinstance(proof,dict) else None
            if (ack['status']=='applied' and isinstance(freeze,dict) and
                    all(stamp(freeze.get(k)) for k in ('before_ns','after_ns','wall_ns')) and
                    freeze['before_ns']==freeze['after_ns'] and freeze['before_ns'] <= ms*1000000 and
                    freeze['wall_ns']>0):
                row.update(label='仿真时钟冻结记录',freeze=freeze)
            else:
                row.update(label='仿真时钟记录待核')
        if ack['status']!='applied':
            row['label']=name+(' · 已拒绝' if ack['status']=='rejected' else ' · 已受理，待核执行')
        yield row
    for event in events:
        if (isinstance(event,dict) and isinstance(event.get('id'),str) and
                event['id'].startswith('supervisor:') and event['id'][11:].isdigit() and
                stamp(event.get('source_ms')) and event['source_ms']==ms and
                event.get('state') in ('accepted','rejected') and event.get('reason') in ('revoked','resumed')):
            action='撤销' if event['reason']=='revoked' else '恢复'
            label='拒绝'+action if event['state']=='rejected' else '已受理'+action+'请求'
            yield dict(ms=ms,kind='supervision',label='导航权限 · '+label,event=event)


class Trace:
    def __init__(self, ident, slot=None):
        self.slot = slot
        self.ident = ident
        self.rows = []
        self.previous = self.fault = self.rejected = None
        self.requests = {}

    def observe(self, frame):
        """Retain transitions, not whole frames. Never infer reset or live authority."""
        ms, p = frame['sim_ms'], frame.get('p2') or {}
        if not stamp(ms) or ms%50 or (p.get('context') or {}).get('task') != self.ident:
            return
        if self.previous is None or self.previous+50 != ms:
            self.fault = self.rejected = None
            self.requests.clear()
        self.previous = ms
        data = p.get('product') or {}
        fault = data.get('fault') or {}
        valid = (isinstance(fault,dict) and fault.get('id') and type(fault.get('level')) is int
                 and fault['level'] in (1,2,3,4)
                 and stamp(fault.get('source_ms')) and fault['source_ms'] <= ms)
        current = (fault['id'],fault['level'],fault.get('state'),fault.get('reason')) if valid else None
        if current and self.fault != current:
            self.rows.append(dict(ms=ms,kind='fault',label='等级 '+str(fault['level'])+' · '+
                                  str(fault.get('reason') or '原因缺测'),fault=fault))
        self.fault = current
        applied = frame.get('control') or {}
        if self.rejected is not None and self.rejected+50 == ms:
            bound = stamp(applied.get('source_ms')) and applied['source_ms'] == self.rejected
            self.rows.append(dict(ms=ms,kind='applied',label='拒绝后下一拍 · '+
                                  ('施加来源已核对' if bound else '来源待核'),applied=applied))
        receipt = (p.get('control') or {}).get('receipt') or {}
        head = receipt.get('header') or {}
        self.rejected = None
        if (receipt.get('accepted') is False and stamp(head.get('stamp_ms')) and head['stamp_ms'] == ms
                and head.get('context') == p['context'] and head.get('instance') == self.ident):
            self.rows.append(dict(ms=ms,kind='refused',label='C1 拒绝执行',receipt=receipt))
            self.rejected = ms
        self.rows.extend(event_rows(data, ms, self.slot))
        body = data.get('ui_request') or {}
        if (isinstance(body,dict) and token(body.get('request_id')) and body.get('run_id') == self.ident
                and body.get('ego') == p['context'].get('ego') and stamp(body.get('at_ms'))
                and body.get('action') in ('pause','resume','cancel') and body['at_ms'] <= ms
                and body['at_ms'] % 50 == 0):
            self.requests[body['request_id']] = body
        for reply in data.get('ui_receipts') or ():
            if (not isinstance(reply,dict) or reply.get('run_id') != self.ident or
                    not token(reply.get('request_id')) or not stamp(reply.get('source_ms')) or reply['source_ms'] != ms or
                    reply.get('action') not in ('pause','resume','cancel') or
                    reply.get('status') not in ('accepted','applied','rejected')):
                continue
            req = self.requests.get(reply['request_id'])
            if not req or req['action'] != reply['action']:
                req = None
            action = {'pause':'暂停','resume':'恢复','cancel':'取消'}[reply['action']]
            status = {'accepted':'受理','applied':'执行','rejected':'拒绝'}[reply['status']]
            self.rows.append(dict(ms=ms,kind='operator',label=action+' · '+status,request=req,reply=reply))
            if reply['status'] != 'accepted':
                self.requests.pop(reply['request_id'],None)
