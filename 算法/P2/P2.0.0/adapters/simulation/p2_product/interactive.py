"""Simulation-only, run-bound one-shot requests. No vehicle or middleware connection."""
import json
import os
from pathlib import Path
import re
import tempfile
import time

from .operator_input import HUMAN, check_action, response as operator_response

ACTIONS=('pause','resume','cancel',*HUMAN)


def _id(key):
    if not isinstance(key,str) or not re.fullmatch('[0-9a-f]{32}',key):
        raise ValueError('请求号或运行号无效')
    return key


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>8192:
        raise ValueError('请求或回执格式异常')
    return json.loads(path.read_bytes())


def _write(target,row,replace=False):
    data=json.dumps(row,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    with tempfile.NamedTemporaryFile(dir=target.parent,prefix='.writing-') as tmp:
        tmp.write(data)
        tmp.flush()
        if replace:
            # Keep the draft file while linking. A rename of the open
            # NamedTemporaryFile itself would break its managed cleanup.
            link=tmp.name+'.ready'
            os.link(tmp.name,link)
            try:
                os.replace(link,target)
            except OSError:
                Path(link).unlink(missing_ok=True)
                raise
        else:
            os.link(tmp.name,target)


def _folder(state):
    state=Path(state)
    q=state/'interactive'
    if (state.is_symlink() or q.is_symlink() or not q.is_dir() or
            not state.name.startswith('p2-product-probe-') or
            any((q/k).is_symlink() or not (q/k).is_dir() for k in ('in','out'))):
        raise ValueError('只允许本次独立交互工程运行')
    return q


def _validate(request,token):
    if (not isinstance(request,dict) or
        set(request)!={'action','request_id','run_id','ego','at_ms','payload'} or
        request['action'] not in ACTIONS or not check_action(request['action'],request['payload']) or
        request['ego']!='Ego_001' or _id(request['run_id'])!=_id(token) or
        type(request['at_ms']) is not int or request['at_ms']<0 or request['at_ms']%50):
        raise ValueError('操作、主车、时刻或运行不匹配')
    return _id(request['request_id'])


def _response(body,ms,status,reason):
    return dict(request_id=body['request_id'],action=body['action'],run_id=body['run_id'],
                status=status,source_ms=ms,reason=reason)


def authorized(state,token):
    q=_folder(state)
    freeze=Path(state)/'freeze.json'
    if freeze.is_symlink():
        raise ValueError('交互批次清单异常')
    plan=json.loads(freeze.read_bytes())
    if (plan.get('acceptance') is not False or plan.get('interactive') is not True or
            plan['versions']['planning']['frozen'] is not False or len(plan['cases'])!=1):
        raise ValueError('回放、正式或非单场景批次禁止调度')
    active=_read(Path(state)/'active.json')
    if _id(token)!=_id(active.get('token')):
        raise ValueError('操作不属于当前实例')
    return q


def submit(state,body):
    q=authorized(state,body.get('run_id'))
    key=_validate(body,body.get('run_id'))
    try:
        _write(q/'in'/key,dict(request=body,submitted_ns=time.monotonic_ns()))
    except FileExistsError as exc:
        raise ValueError('相同请求只可派发一次，请核对回执') from exc
    return _response(body,body['at_ms'],'pending','等待当前实例读取，尚无执行回执')


def receipt(state,request_id):
    q=_folder(state)
    file=q/'out'/_id(request_id)
    if not file.exists():
        return None
    reply=_read(file)
    request=_read(q/'in'/request_id)['request']
    if (not all(reply.get(k)==request.get(k) for k in ('action','request_id','run_id')) or
            reply.get('status') not in ('accepted','applied','rejected') or
            type(reply.get('source_ms')) is not int or not reply.get('reason')):
        raise ValueError('命令和回执身份不匹配')
    return reply


class Commands:
    """Single owner within the SDK. A request never reprises on a later tick."""
    def __init__(self,state,token):
        self.folder=_folder(state)
        self.token=_id(token)
        self.seen=set()
        self.pending={}
        self.events=[]
        self.current=None
        self.arrival=None

    def answer(self,body,ms,status,reason):
        row=_response(body,ms,status,reason)
        self.events.append(row)
        self.pending.pop(body['request_id'],None)
        _write(self.folder/'out'/body['request_id'],row,replace=status!='accepted')

    def take(self,ms):
        self.current=None
        self.arrival=None
        if not ms:
            return []
        ready=[]
        for path in (self.folder/'in').iterdir():
            if path.name.startswith('.') or path.name in self.seen:
                continue
            self.seen.add(path.name)
            try:
                row=_read(path)
                req=row['request']
                if _validate(req,self.token)!=path.name or type(row['submitted_ns']) is not int:
                    raise ValueError('请求号与文件不匹配')
                received=time.monotonic_ns()
                if (not 0<=ms-req['at_ms']<=500 or
                        not 0<=received-row['submitted_ns']<=500_000_000):
                    self.answer(req,ms,'rejected','命令时刻不属于当前 500 ms 窗口')
                    continue
                ready.append((req['action']!='cancel',row['submitted_ns'],path.name,received,req))
            except (OSError,KeyError,TypeError,ValueError) as exc:
                self.events.append(dict(status='invalid',source_ms=ms,reason=str(exc)))
        if not ready:
            return []
        ready.sort()
        for *_,req in ready[1:]:
            self.answer(req,ms,'rejected','本周期已有请求，取消优先，未执行后续请求')
        self.current=ready[0][-1]
        if self.current['action'] in HUMAN:
            self.arrival=dict(request_id=self.current['request_id'],submitted_ns=ready[0][1],
                              received_ns=ready[0][3])
            return []
        return [dict(at_ms=ms,source='operator',command=self.current['action'],
                     cause='cancel' if self.current['action']=='cancel' else 'ui')]

    def observe(self,ms,decision,control,inhibit):
        permission=decision['permission']
        phase=permission['phase']
        receipt=control.get('receipt') or {}
        confirmed=(not inhibit and receipt.get('accepted') is True and
                   receipt.get('grant')==permission['grant'] and
                   receipt.get('header',{}).get('context')==permission['context'] and
                   receipt.get('header',{}).get('stamp_ms')==ms)
        if self.current and self.current['action'] in HUMAN:
            status,reason=operator_response(self.current,ms,decision,control,confirmed)
            self.answer(self.current,ms,status,reason)
        elif self.current:
            acks=decision.get('event_results') or []
            ok=bool(len(acks)==1 and acks[0].get('ok') is True and confirmed)
            reason=(acks[0].get('reason') if len(acks)==1 else None)
            if not ok:
                self.answer(self.current,ms,'rejected',inhibit or reason or '未取得 NAV 与 C1 同周期确认')
            elif self.current['action']=='resume':
                self.answer(self.current,ms,'applied',
                            '本次暂停已解除，C1 已收到新授权' if permission['move'] else '本次暂停已解除，其他停因仍在')
            else:
                self.answer(self.current,ms,'accepted','已撤销运动许可，等待实测停稳')
                self.pending[self.current['request_id']]=self.current
        for body in list(self.pending.values()):
            final='held' if body['action']=='pause' else 'cancelled'
            if (confirmed and phase==final and not permission['move'] and
                    receipt.get('stopped') is True and control['throttle']==0 and control['brake']>0):
                self.answer(body,ms,'applied','导航与 C1 已确认停稳，任务已'+('暂停' if final=='held' else '取消'))
            elif phase in ('cancelled','fault','rejected','arrived') or inhibit:
                self.answer(body,ms,'rejected',inhibit or '授权已变化，未确认请求的停稳终态')
        emitted,self.events=self.events,[]
        return emitted
