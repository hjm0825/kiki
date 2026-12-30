"""Suspend the live TAD coordinator between two SDK steps, never sleep in a callback."""
from concurrent.futures import ThreadPoolExecutor
import json
import time

from coordinator_commands import play_command
from history import _save
from representative_freeze import CID, HOLD_NS
from .scenarios import STEP


def require(ok, message):
    if not ok:
        raise ValueError(message)


def enabled(case):
    return case['clause']=='Q26.8' and case['condition']['params'].get('freeze_clock') is True


class Participant:
    def __init__(self,session,token,case):
        self.session,self.token=session,token
        self.cid=case['cid']
        self.command=None
        self.complete=False
        self.resume=None
        self.rearmed=False
        self.grant=None
        self.received=[]

    def step(self,ms,frame,command):
        if command:
            require(self.command is None and command['op']=='wait' and command['value']=='仿真暂停'
                    and command['source_ms']==ms and frame['speed']<=.005,'暂停必须发生在同一次实测停稳后')
            self.command=command
            return command
        if self.command and not self.complete:
            path=self.session/'freeze-window.json'
            if path.is_file():
                row=json.loads(path.read_bytes())
                require(row['token']==self.token and row['cid']==self.cid and
                        row['command']==self.command and row['at_ms']+STEP==ms and
                        row['end_ns']-row['begin_ns']>=HOLD_NS and
                        row['issue_ns']<=row['request_ns']<=row['begin_ns']<row['end_ns']<=time.monotonic_ns()
                        and frame['speed']<=.005, '暂停后任务、仿真时刻或停稳状态不匹配')
                frame['coordinator_pause']=row
                self.complete=True
                self.resume=ms
                return dict(self.command,source_ms=ms,freeze=dict(at_ms=row['at_ms'],
                      resumed_ms=ms-STEP,wall_ns=row['end_ns']-row['begin_ns']))
        return {}

    def events(self,ms,frame,receipt,previous):
        # A frozen simulation clock never keeps the real C1 watchdog alive.
        # Revoke before pausing and require two consecutive held exchanges
        # after resumption. The business clock advances by actual SDK ticks.
        if not self.command:
            return []
        pause=ms==self.command['source_ms']
        renew=(self.resume is not None and not self.rearmed and self.received==[ms-2*STEP,ms-STEP])
        if not pause and not renew:
            return []
        grant=(previous or {}).get('permission',{})
        h=(receipt or {}).get('header',{})
        require(frame['speed']==0. and h.get('stamp_ms')==ms-STEP and h.get('source')=='c1'
                and h.get('instance')==self.token and h.get('context')==grant.get('context')
                and receipt.get('grant')==grant.get('grant') and receipt.get('accepted') is True
                and receipt.get('stopped') is True and grant.get('phase')==('running' if pause else 'held')
                and (pause or grant['grant']==self.grant),'协调器暂停或恢复缺少连续停稳和授权来源')
        if renew:self.rearmed=True
        return [dict(at_ms=ms,source='supervisor',command='pause' if pause else 'resume',
                     cause='coordinator_clock',sequence=ms//STEP+1)]

    def observe(self,ms,frame,decision,control):
        if not self.command or self.rearmed:
            return
        p=decision['permission']
        r=control.get('receipt') or {}
        z=control.get('diagnostics') or {}
        first=ms==self.command['source_ms']
        require(frame['speed']==0. and not p['move'] and p['phase'] in ('held','stopping')
                and r.get('accepted') is True and r.get('stopped') is True and r['grant']==p['grant']
                and r['header']['stamp_ms']==ms and control['throttle']==control['steer']==0.
                and control['brake']==1. and z.get('lease_enabled') is False and not z['lease_closed']
                and (first or self.grant==p['grant']), '原生暂停没有实收撤权和全制动')
        if first:
            require(len(decision['event_results'])==1 and decision['event_results'][0]['ok'],
                    '协调器暂停未获 NAV 确认')
            self.grant=p['grant']
            _save(self.session/'freeze-request.json',dict(token=self.token,cid=self.cid,at_ms=ms,
                  issue_ns=time.monotonic_ns(),command=self.command,speed=frame['speed'],grant=self.grant))
        if self.resume is not None:
            require(ms==self.resume+STEP*len(self.received) and p['phase']=='held'
                    and (not self.received or 0.<z['lease_gap_s']<.5),
                    '暂停结束后没有连续两拍有效静止回执')
            self.received.append(ms)


def _snapshot(diagnostics):
    with diagnostics.lock:
        proof=diagnostics.proof['steps']
        require(proof and not diagnostics.error,'原生暂停无协调器回读')
        return dict(at_ms=proof[-1]['sdk_ms'],count=len(proof),
                    received_ns=proof[-1]['received_ns'],packet_sha256=proof[-1]['packet_sha256'])


def run(url, session, manifest, diagnostics, timeout):
    """CMD_RUN completes on pause. Both native command tails must succeed."""
    token=manifest['request_id']
    cid=manifest['condition']['cid']
    require(enabled(manifest['condition']) and cid==CID,'暂停任务与冻结输入不符')
    path=session/'freeze-request.json'
    require(not path.exists() and not (session/'freeze-window.json').exists(),'暂停材料已存在')
    with ThreadPoolExecutor(max_workers=1) as pool:
        original=pool.submit(play_command,url,'resume',{},timeout)
        try:
            while not path.exists():
                if original.done():
                    original.result()
                    return  # Untriggered. Preserve the original recording and report.
                time.sleep(.02)
            request=json.loads(path.read_bytes())
            require(request['token']==token and request['cid']==cid and
                    request['speed']<=.005 and not original.done(),'暂停已跨代或实际仍在运动')
            sent=time.monotonic_ns()
            play_command(url,'pause',{},20)
            original.result(timeout=20)
            time.sleep(.1)
            obs=_snapshot(diagnostics)
            require(obs['at_ms']>=request['at_ms'] and obs['at_ms']==(obs['count']-1)*STEP,
                    '暂停位置缺少真实调度回执')
            begin=time.monotonic_ns()
            time.sleep(HOLD_NS/1e9)
            end=time.monotonic_ns()
            require(end-begin>=HOLD_NS and obs==_snapshot(diagnostics),'原生暂停期间仿真步仍在推进')
            row=dict(request,**obs,request_ns=sent,begin_ns=begin,end_ns=end)
            _save(session/'freeze-window.json',row,durable=True)
            diagnostics.proof['clock_pause']=row
            play_command(url,'resume',{},timeout)
            _save(session/'freeze-return.json',dict(token=token,returned_ns=time.monotonic_ns()),durable=True)
        except BaseException:
            if not original.done():
                play_command(url,'stop',{},10)
            raise


def verify(session,frames,trace,token):
    receipt=json.loads((session/'freeze-window.json').read_bytes())
    returned=json.loads((session/'freeze-return.json').read_bytes())
    issue=json.loads((session/'freeze-request.json').read_bytes())
    require(receipt['token']==returned['token']==issue['token']==token and
            issue['cid']==receipt['cid']==CID and trace['clock_pause']==receipt and
            issue['command']==receipt['command'] and not any(
               f.get('coordinator_pause') for f in frames if f['sim_ms']!=receipt['at_ms']+STEP),
            '暂停窗口令牌或命令不一致')
    pre=receipt['count']-1
    require(0<=pre<len(frames)-1 and frames[pre]['speed']<=.005 and frames[pre+1]['speed']<=.005
            and frames[pre+1]['coordinator_pause']==receipt and trace['steps'][pre]['packet_sha256']==receipt['packet_sha256']
            and trace['steps'][pre]['received_ns']==receipt['received_ns'] and
            receipt['received_ns']<=receipt['begin_ns']<=receipt['end_ns']-HOLD_NS and
            receipt['end_ns']<=frames[pre+1]['resources']['wall_ns']<=returned['returned_ns'] and
            issue['at_ms']<=frames[pre]['sim_ms']==receipt['at_ms']==pre*STEP and
            frames[pre+1]['sim_ms']==receipt['at_ms']+STEP and
            issue['issue_ns']<=receipt['request_ns']<=receipt['begin_ns'],'暂停窗口内帧、回读或时刻矛盾')
    return receipt
