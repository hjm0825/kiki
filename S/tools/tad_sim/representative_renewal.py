"""同任务续租超时后制动至静止的逐份复核。仅在新隔离副本登记指定补测。"""
from dataclasses import dataclass
import json

from formal import BATCH,digest,require
from release_store import digest_file
from representative import EVIDENCE,ROOT,read
from representative_guard import events,usage


@dataclass(frozen=True)
class ClosedRenewal:
    SOURCE: str
    PREVIOUS: str
    starts: dict | str
    INPUTS: str
    TICKET: str
    LOG: str
    HEAD: str
    POSITION: str
    RESULT: str
    LEASE: str
    SAFETY: str
    REPAIR: str
    slot: int
    retry: int
    frames: int
    grants: int
    before: tuple
    after: tuple
    holds: int
    records: int
    pending: int
    available: int
    previous_ns: int
    active_ns: int

    @property
    def STARTS(self):
        # 长段直接核对已冻结日志中逐车编号和运行号的摘要，不在代码中另抄数十行。
        if isinstance(self.starts,dict):
            return self.starts
        log=events(ROOT/'runs'/self.SOURCE)
        runs=[(v['slot'],v['token']) for v in log if v['event']=='开始']
        require(digest(log)==self.LOG and len(runs)==len(dict(runs)) and
                digest({str(k):v for k,v in runs})==self.starts,'续租停派名单或顺序变化')
        return dict(runs)

    @property
    def TOKEN(self):
        return self.STARTS[self.slot]

    def inputs(self,out):
        from probes.representative_post import receipt
        require(out==ROOT/'runs'/self.SOURCE,'续租关闭来源不符')
        log=events(out)
        ticket=read(out/'prepare')
        require(digest(log)==self.LOG and digest(ticket)==self.TICKET and ticket==read(out/'dispatch')
                and read(out/'watch.json')['ticket']==self.TICKET and ticket['next']==next(iter(self.STARTS))
                and ticket['source']==self.PREVIOUS and ticket['out']==self.SOURCE,'续租停派或票据变化')
        paths=['progress.jsonl','prepare','dispatch','before.json','after.json','watch.json',
               'deployment.json','pause-request.json','pause','S/runs/tad-sim/batches.sqlite',
               f'S/runs/tad-sim/incident-{self.slot}.json','audit.log','post.log','native.log','pressure.log']
        holds=[e for e in log if e['event']=='写盘超限待复核']
        require(len(holds)==self.holds,'续租停派前写盘复核次数不符')
        paths.extend(f"writer-{e['nonce']}.json" for e in holds)
        for n,token in self.STARTS.items():
            paths.extend([f'pressure/{n}-{token}.json',f'native-waits/{n}-{token}.json',
                          f'verified/position-{n}.json',f'verified/replay-{n}.json',f'timing/{n}.ready',
                          f'timing/{n}.json',f'S/runs/tad-sim/runs/{token}/manifest.json'])
            require(receipt(out,EVIDENCE,ticket,n,token)==read(out/f'timing/{n}.ready'),'复核回执不符')
        require(len(paths)==len(set(paths))==15+self.holds+7*len(self.STARTS)
                and all((out/p).resolve(strict=True)==out/p for p in paths)
                and digest({p:digest_file(out/p) for p in paths})==self.INPUTS
                and read(out/'before.json')==read(out/'after.json')==read(out.parent/self.PREVIOUS/'after.json')
                and not read(out/'after.json')['services'],'续租原件、关闭或监测不符')
        return ticket

    def stopped(self,db):
        row,=db.execute("""SELECT s.result,s.kind,s.rep,s.cid,s.side,a.id,a.result attempt
                           FROM slots s JOIN attempts a ON a.slot=s.slot
                           WHERE s.batch=? AND s.slot=?""",(BATCH,self.slot))
        if self.slot==3501:
            dock_slots(db,row['cid'])
        elif self.slot==3518:
            dock_permit_slots(db,row['cid'])
        elif self.slot==4184:
            require(row['kind']=='retest' and row['rep']==3 and row['side']==0 and
                    row['cid']=='6e85f6090380e808e6c1dac1c2dd2d7538db69cc45c16db09fe0c9cb89245600',
                    '4184 切入补测身份变化')
            cut_in_links(db,row['cid'])
        elif self.slot==4171:
            diagnoses=db.execute("""SELECT slot,rep,result IS NULL FROM slots
                WHERE batch=? AND cid=? AND side=0 AND kind='diagnostic' ORDER BY rep""",
                (BATCH,row['cid']))
            require(row['kind']=='diagnostic' and row['rep']==6 and row['side']==0 and
                    row['cid']=='25d6540d9fda988f0482940987662fd069c60c59675f9bd3b1cc87af031ed0b8'
                    and [tuple(x) for x in diagnoses]==[(4165+i,i,i==7) for i in range(1,8)],
                    '4171 跟车诊断身份或七次诊断状态改变')
        else:
            require(row['kind']=='original','续租原始位置类型变化')
        value=json.loads(row['result'])
        require(row['result']==row['attempt'] and row['id']==value['run_id']==self.TOKEN
                and digest(value)==self.RESULT and value['audit']=='verified' and value['locked']
                and value['executed'] and value['frame_count']==self.frames
                and value['platform']==value['algorithm']=='证据不足'
                and value['halt'].rstrip().endswith('运动中拒控或任务错配')
                and not db.execute('SELECT 1 FROM attempts WHERE result IS NULL').fetchone(),'续租原判或台账变动')
        return value

    def verify_review(self,review,proof):
        require(digest(proof)==self.POSITION and proof['renewal_only'] is False and
                digest(dict(review,retry_slot=self.retry))==self.REPAIR and 'retry_slot' not in review and
                review['original_digest']==self.POSITION and digest(review['lease_review'])==self.LEASE,
                '原始拒控、复核或冷却探测凭证变化')
        actual=review['lease_review']['review']
        if self.slot==3501:
            return verify_dock(review,proof)
        if self.slot==3518:
            return verify_dock_permit(review,proof)
        if self.slot==2740:
            return verify_cut_in(review,proof)
        if self.slot==4184:
            return verify_cut_in_retry(review,proof)
        span,=actual['intervals']
        times=list(range(self.before[0]+50,self.after[0],50))
        moving=times[:-1]
        if self.slot==4171:
            verify_diagnostic_gaps(review,span)
            moving=[65600]
        require(actual['frames']==self.frames and actual['rejected_in_motion']==len(moving) and
                actual['terminal_recovered'] is True and actual['grants']==self.grants and
                actual['over_500']==(2 if self.slot==4171 else 1)
                and actual['max_gap_ms']==max(span['wall_intervals_ms'])>500 and
                span['before']==dict(ms=self.before[0],sequence=self.before[1]) and
                span['after']==dict(ms=self.after[0],sequence=self.after[1]) and
                [f['ms'] for f in span['frames']]==times and span['frames'][-1]['speed']==0 and
                [f['ms'] for f in proof['control_rejections']]==moving,
                '续租超时、制动至静止或恢复回执不符')

    def verified(self):
        from probes.formal_delivery import verify_probes
        out=ROOT/'runs'/self.SOURCE
        self.inputs(out)
        n=self.slot
        proof=read(out/f'verified/position-{n}.json')
        require(proof==read(out/f'S/runs/tad-sim/incident-{n}.json'),'续租事故凭证不符')
        files={EVIDENCE/f'lease-review-{n}.json':self.LEASE,EVIDENCE/f'repair-{n}.json':self.REPAIR,
               EVIDENCE/f'safety-{n}.json':self.SAFETY}
        if n==4171:
            files[EVIDENCE/'lease-gaps-4171.json']=DIAGNOSTIC_GAPS
        if n==3501:
            files[EVIDENCE/'lease-gaps-3501.json']=DOCK_GAPS
            files[EVIDENCE/'lease-controls-3501.json']=DOCK_CONTROLS
        if n==3518:
            files[EVIDENCE/'lease-gaps-3518.json']=PERMIT_GAPS
            files[EVIDENCE/'lease-controls-3518.json']=PERMIT_CONTROLS
        if n==2740:
            files[EVIDENCE/'lease-gaps-2740.json']=CUT_IN_GAPS
            files[EVIDENCE/'lease-controls-2740.json']=CUT_IN_CONTROLS
        if n==4184:
            files[EVIDENCE/'lease-gaps-4184.json']=RETRY_GAPS
            files[EVIDENCE/'lease-controls-4184.json']=RETRY_CONTROLS
            files[EVIDENCE/'capacity-recovery-210.json']=RECOVERED_FORECAST
        require(all(p.resolve(strict=True)==p and digest(read(p))==d for p,d in files.items()),
                '续租独立复核变化')
        safety=read(EVIDENCE/f'safety-{n}.json')
        require(safety['token']==self.TOKEN and safety['entry']['result']==self.RESULT
                and safety['frames']==self.frames and safety['intervals']==self.frames-1
                and not safety['violations'] and not safety['unresolved']
                and safety['rejected_in_motion_ms']==[f['ms'] for f in proof['control_rejections']]
                and not safety['algorithm_changed'],'续租安全复核不符')
        basis=read(EVIDENCE/f'repair-{n}.json')
        require(basis.pop('retry_slot')==self.retry,'续租补测编号不符')
        verify_probes(basis,proof)
        return basis

    def account(self,out,ticket,chain,log,*,closing):
        from representative_budget import reconcile_budget
        from probes.representative_run import verify_review_order
        require(out==ROOT/'runs'/self.SOURCE and digest(ticket)==self.TICKET and digest(log)==self.LOG,
                '续租停派输入错配')
        self.verified()
        reconcile_budget(chain,ticket,log,closing=closing)
        verify_review_order(out,ticket,log[:-6],EVIDENCE)
        start,reply,archive,hold,pending,failure=log[-6:]
        require([e['event'] for e in log[-6:]]==
                ['开始','回读','归档对账','拒控留档','异步录制拒控待复核','异常'] and
                start['slot']==reply['slot']==hold['slot']==pending['slot']==self.slot and
                start['token']==reply['token']==self.TOKEN and reply['audit']=='verified' and
                archive['result']['completed']==1 and '运动中拒控或任务错配' in archive['result']['warning'] and
                hold['digest']==self.POSITION and '运动中拒控或任务错配' in failure['error']
                and all(a['ns']<b['ns'] for a,b in zip(log[-6:],log[-5:])), '续租停派顺序')
        previous=usage(log[:-6],ticket['used_ns'])
        active=hold['ns']-start['ns']
        require(previous==self.previous_ns and active==self.active_ns,'续租实际采集时间')
        recovery=dict(source=self.SOURCE,slot=self.slot,original=self.TOKEN,retry=self.retry,
                active_ns=active,incident_ns=hold['ns']-archive['ns'],inputs=self.INPUTS,
                position=self.POSITION,lease=self.LEASE,safety=self.SAFETY,repair=self.REPAIR,terminal_recovered=True)
        if self.slot==4184:
            recovery['forecast_210']=RECOVERED_FORECAST
        return previous+active,recovery

    def project(self,db):
        from campaign import Ledger
        from ego_config import encode
        from representative_motion_recovery import check_destination
        check_destination(db,self.SOURCE)
        self.stopped(db)
        require(db.execute('SELECT max(slot) FROM slots').fetchone()[0]==self.retry-1 and
                not db.execute('SELECT 1 FROM formal_repairs WHERE original=?',(self.slot,)).fetchone(),
                '续租补测已存在或位置变化')
        target=Ledger._repair_formal(db,self.slot,self.TOKEN,encode(self.verified()))
        require(target==self.retry==Ledger._repair_target(db,BATCH),'续租补测未获唯一优先位置')
        if self.slot==3501:
            dock_slots(db,db.execute('SELECT cid FROM slots WHERE slot=3501').fetchone()[0],projected=True)
        if self.slot==3518:
            dock_permit_slots(db,db.execute('SELECT cid FROM slots WHERE slot=3518').fetchone()[0],projected=True)
        if self.slot==4184:
            cut_in_links(db,db.execute('SELECT cid FROM slots WHERE slot=4184').fetchone()[0],projected=True)
        if self.slot==4171:
            self.stopped(db)
            link,=db.execute("""SELECT r.original,s.slot,s.kind,s.rep,s.cid=s0.cid,s.side=s0.side
                FROM retests r JOIN slots s ON s.slot=r.slot JOIN slots s0 ON s0.slot=r.original
                WHERE r.original=4171""")
            require(tuple(link)==(4171,4173,'retest',2,1,1),'跟车诊断关联复测身份变化')


def cut_in_links(db,cid,*,projected=None):
    """2740 与 2741 的补测共享条件和连续重复号，保留两条各自的前驱关系。"""
    rows=db.execute("""SELECT r.original,r.slot,s.rep,s.kind,s.side,
                       json_extract(s.result,'$.platform'),json_extract(s.result,'$.algorithm'),
                       f.original,f.retry,p.cid=s.cid
                       FROM retests r JOIN slots s ON s.slot=r.slot JOIN slots p ON p.slot=r.original
                       LEFT JOIN formal_repairs f ON f.retry=r.slot WHERE s.cid=? ORDER BY r.slot""",(cid,))
    actual=list(map(tuple,rows))
    links=[(2740,4182,1,'证据不足','证据不足'),(4182,4183,2,'通过','未触发'),(2741,4184,3,'证据不足','证据不足')]
    if projected or (projected is None and len(actual)==4):
        links.append((4184,4185,4,None,None))
    require(actual==[(a,b,i,'retest',0,plat,algo,a,b,1) for a,b,i,plat,algo in links],
            '切入补测关联、重复号或原判变化')


RETRY_GAPS='406bafec28a20d0ccb6908231879a7c3103d1d07efd1b2c59411cbd84edf789d'
RETRY_CONTROLS='2321185b0e3ca21e4c315413e7518e340f0310e22c4bbc5d7e82b1431005606b'
RECOVERED_FORECAST='ab561f3abc2d82fb338ddd17daa89e0150a7474574b446f0555c7f3a86eee843'
LAST_DISPATCH='f504e5cfe068c42b87b86384223989932c0c897d8a3bd151db1ec0f5489f10fc'


def verify_forecast_210(ticket,log,receipts):
    """拒控先于例行计数，服务关闭后按实算时间追加第 210 次预测，原日志保持不变。"""
    saved=read(EVIDENCE/'capacity-recovery-210.json')
    require(digest(saved)==RECOVERED_FORECAST and digest(ticket)==CUT_IN_RETRY.TICKET
            and digest(log)==saved['closed_log']==CUT_IN_RETRY.LOG and len(receipts)==5
            and saved['record']==receipts[-1] and saved['head']==CUT_IN_RETRY.HEAD
            and saved['original_head']==receipts[-2]['hash']==LAST_DISPATCH
            and saved['token']==CUT_IN_RETRY.TOKEN and saved['checkpoint']==ticket['checkpoint']
            and saved['terminal_ns']==log[-3]['ns'] and saved['active_ns']==log[-3]['ns']-log[-6]['ns'],
            '第 210 次事后容量预测或原停派依据不符')
    data=receipts[-1]['data']
    require(digest(data)==CUT_IN_RETRY.HEAD and data['previous']==LAST_DISPATCH
            and data['point']=='每十次' and data['source']==CUT_IN_RETRY.SOURCE and data['slot']==4184
            and data['completed']==210 and not data['stop'] and data['wall_ns']>log[-1]['wall']*1e9
            and data['used_ns']==saved['used_ns']==CUT_IN_RETRY.previous_ns+CUT_IN_RETRY.active_ns
            and not any(v['event']=='容量预测' for v in log),'第 210 次预测计数或时间不符')


def verify_cut_in_retry(review,proof):
    gaps=review.get('grant_gaps')
    controls=review.get('applied_controls')
    require(digest(gaps)==RETRY_GAPS and digest(controls)==RETRY_CONTROLS and
            controls['lease']==gaps['lease']==digest(review['lease_review']) and
            controls['token']==proof['original'] and controls['slot']==proof['slot']==4184,
            '4184 逐步控制或授权原件变化')
    actual=review['lease_review']['review']
    span,=actual['intervals']
    idle,active=gaps['gaps']
    act,=controls['intervals']
    drive=act['first_drive']
    require(actual['frames']==controls['frames']==1801 and actual['terminal_recovered'] is True
            and actual['grants']==900 and gaps['enabled']==876 and actual['inactive_skip_ms']==[2300]
            and actual['applied']['accepted']==controls['accepted']==1747
            and len(controls['missing'])==7 and sum(r['positive'] for r in controls['missing'])==2
            and actual['over_500']==2 and actual['max_gap_ms']==1416.0695
            and idle['elapsed_ns']==514908958 and not idle['before']['enabled'] and not idle['after']['enabled']
            and all(x['speed']==0 and not x['accepted'] for x in idle['steps'])
            and active['elapsed_ns']==1416069500 and active['before']==span['grants'][1]
            and active['after']==span['grants'][2] and active['before']['enabled'] and active['after']['enabled'],
            '4184 未使能间隔或使能授权超时变化')
    require(span['before']==dict(ms=46150,sequence=1450) and span['after']==dict(ms=46400,sequence=1478)
            and actual['rejected_in_motion']==2 and [f['ms'] for f in proof['control_rejections']]==[46200,46250]
            and [f['ms'] for f in span['frames']]==[46200,46250,46300,46350]
            and all(f['speed']>.05 and f['wall_only_expired'] for f in span['frames'][:2])
            and all(f['speed']==0 and f['confirming_renewal'] for f in span['frames'][2:])
            and all(s['brake']==1 and s['throttle']==0 for s in act['steps'][1:])
            and 0<act['displacement_m']<.028 and act['steps'][-1]['status']['reason']=='no_task_lease'
            and drive['ms']==46550 and drive['sequence']==1487 and drive['grant']==465
            and drive['status']['reason']=='tracking','4184 制动、静止确认或恢复首驱变化')


CUT_IN_GAPS='895a217521e15703211d9907bb1111886731addf33e41061fd5f6bac7cd8a832'
CUT_IN_CONTROLS='d11078ab1fe178829ff88c2472fcff154a1758b07389d39472530d252c711ff8'


def verify_cut_in(review,proof):
    """2740 两次使能超时，首次拒控末步仍有低速，接受制动后才完全停止。"""
    gaps=review.get('grant_gaps')
    controls=review.get('applied_controls')
    require(digest(gaps)==CUT_IN_GAPS and digest(controls)==CUT_IN_CONTROLS and
            controls['lease']==gaps['lease']==digest(review['lease_review']) and
            controls['token']==proof['original'] and controls['slot']==proof['slot']==2740,
            '2740 逐步控制或授权原件变化')
    report=review['lease_review']['review']
    require(report['over_500']==2 and report['grants']==900 and gaps['enabled']==876
            and report['frames']==controls['frames']==1801 and report['terminal_recovered'] is True
            and report['inactive_skip_ms']==[2300] and report['rejected_in_motion']==3
            and [v['ms'] for v in proof['control_rejections']]==[65100,65150,65200]
            and report['applied']['accepted']==controls['accepted']==1744
            and len(controls['missing'])==30 and sum(r['positive'] for r in controls['missing'])==20,
            '2740 执行、缺少同号跟踪或运动中拒控数量变化')
    expected=[(65050,2106,65300,2125,979028940,65450,2135,654),
              (68400,2231,68600,2265,1713335927,68700,2270,687)]
    paired_recovery(2740,expected,controls,report,gaps)
    moving,parked=controls['intervals']
    require(0<moving['steps'][-2]['speed']<.05 and moving['steps'][-1]['status'] is None
            and parked['displacement_m']==0 and all(r['speed']==0 for r in parked['steps']),
            '2740 停稳帧、缺失状态或静止区间变化')


def paired_recovery(slot,expected,controls,report,gaps):
    require(len(controls['intervals'])==len(report['intervals'])==len(gaps['gaps'])==len(expected),
            f'{slot} 拒控区间数量变化')
    for i,(start,before,end,after,elapsed,drive_ms,seq,grant) in enumerate(expected):
        gap,span,act=gaps['gaps'][i],report['intervals'][i],controls['intervals'][i]
        drive=act['first_drive']
        steps=act['steps']
        require(gap['elapsed_ns']==elapsed and gap['before']==span['grants'][1]
                and gap['after']==span['grants'][2] and gap['before']['enabled'] and gap['after']['enabled']
                and span['before']==dict(ms=start,sequence=before) and span['after']==dict(ms=end,sequence=after)
                and [r['ms'] for r in steps]==list(range(start,end+1,50))
                and [r['ms'] for r in span['frames']]==[r['ms'] for r in steps[1:-1]]
                and all(r['brake']==1 and r['throttle']==0 and r['accepted']==(r['ms']==end) for r in steps[1:])
                and steps[-1]['speed']==0 and steps[-1]['sequence']==after,
                f'{slot} 拒控及恢复制动接收不符')
        if drive_ms is None:
            require(slot==3518 and i==1 and drive is None and seq is grant is None,'3518 末段不应有驱动')
        else:
            require(drive is not None and drive['accepted'] and drive['throttle']>0 and drive['ms']==drive_ms
                    and drive['sequence']==seq and drive['grant']==grant and drive['status']['reason']=='tracking',
                    f'{slot} 恢复首驱执行与同号回执不符')


DOCK_GAPS='0ca7e07ee9b56bc0b329a4dd9809bcd807d3af4949d87b0271a27637c15f79ad'
DOCK_CONTROLS='322872c458d1125c7c060cca32aff57609d181892d761ef327e3aa93cf77970e'


def verify_dock(review,proof):
    """3501 首段全制动至静止，第二段始终静止，两段均在恢复接收制动后才驱动。"""
    gaps=review.get('grant_gaps')
    controls=review.get('applied_controls')
    actual=review['lease_review']['review']
    require(digest(gaps)==DOCK_GAPS and digest(controls)==DOCK_CONTROLS and
            controls['lease']==gaps['lease']==digest(review['lease_review']) and
            controls['token']==proof['original'] and controls['slot']==proof['slot']==3501,
            '3501 逐步控制、授权或原件变化')
    require(actual['frames']==controls['frames']==3647 and actual['terminal_recovered'] is True
            and actual['grants']==1824 and gaps['enabled']==1800 and actual['inactive_skip_ms']==[]
            and actual['applied']['accepted']==controls['accepted']==3592 and not controls['missing']
            and actual['over_500']==2 and actual['max_gap_ms']==6565.870067
            and actual['rejected_in_motion']==1 and [f['ms'] for f in proof['control_rejections']]==[81600],
            '3501 授权、跟踪或运动中拒控不符')
    expected=[(81550,1618,81750,1670,2694690531,81800,1674,818),
              (86650,1720,86850,1851,6565870067,86900,1853,869)]
    paired_recovery(3501,expected,controls,actual,gaps)
    moving,parked=controls['intervals']
    require(0<moving['displacement_m']<.020 and parked['displacement_m']==0
            and moving['steps'][1]['speed']>.05 and 0<moving['steps'][2]['speed']<.05
            and moving['steps'][3]['speed']==0 and all(r['speed']==0 for r in parked['steps'])
            and moving['steps'][-1]['status']['reason']=='stale_state'
            and parked['steps'][-1]['status']['reason']=='no_task_lease'
            and all(s['frames'][0]['wall_only_expired'] and
                    all(f['confirming_renewal'] for f in s['frames'][1:]) for s in actual['intervals']),
            '3501 制动与静止确认不符')


def dock_slots(db,cid,*,projected=None,completed=False):
    rows=list(map(tuple,db.execute("""SELECT slot,rep,kind,side,json_extract(result,'$.platform'),
         json_extract(result,'$.algorithm') FROM slots WHERE batch=? AND cid=? ORDER BY slot""",(BATCH,cid))))
    expected=[(3499+i,i+1,'original',0,'通过','失败') for i in (0,1)]
    expected.append((3501,3,'original',0,'证据不足','证据不足'))
    verdict=('通过','失败') if completed else (None,None)
    expected.extend((4219+i,i,'diagnostic',0,*verdict) for i in range(1,8))
    if projected or (projected is None and len(rows)==11):
        expected.append((4227,1,'retest',0,*verdict))
        link,=db.execute("""SELECT r.original,r.slot,f.original,f.retry FROM retests r
            JOIN formal_repairs f ON f.retry=r.slot WHERE r.slot=4227""")
        require(tuple(link)==(3501,4227,3501,4227),'3501 补测前驱不符')
    require(cid=='e6ac5b31732e646462571726e477140892b6fece138223b0e75ee0c86484dce4' and rows==expected,
            '3501 月台三次原判、七次诊断或独立补测发生变化')


PERMIT_GAPS='051e8fe9bbd943ef77e5fa5023a52c08f95366a3d846cad34492ed16e3388861'
PERMIT_CONTROLS='7274bd0d0b262c0036bd93b3e44b0712e7100db5e8c097d593e0993d69830859'


def verify_dock_permit(review,proof):
    """3518 第二次续租只恢复了制动接收，全程无恢复驱动。"""
    gaps=review.get('grant_gaps')
    controls=review.get('applied_controls')
    actual=review['lease_review']['review']
    require(digest(gaps)==PERMIT_GAPS and digest(controls)==PERMIT_CONTROLS and
            controls['lease']==gaps['lease']==digest(review['lease_review']) and
            controls['token']==proof['original'] and controls['slot']==proof['slot']==3518,
            '3518 控制、授权或原件变化')
    require(actual['frames']==controls['frames']==3647 and actual['terminal_recovered'] is True
            and actual['grants']==1824 and gaps['enabled']==1800 and actual['inactive_skip_ms']==[]
            and actual['applied']['accepted']==controls['accepted']==3592 and not controls['missing']
            and actual['over_500']==2 and actual['max_gap_ms']==4934.434235
            and actual['rejected_in_motion']==2 and [f['ms'] for f in proof['control_rejections']]==[34300,34350],
            '3518 授权、跟踪或运动中拒控不符')
    expected=[(34250,672,34450,726,2629535857,34500,727,345),
              (149250,2972,149450,3068,4934434235,None,None,None)]
    paired_recovery(3518,expected,controls,actual,gaps)
    moving,parked=controls['intervals']
    require(0<moving['displacement_m']<.025 and parked['displacement_m']==0
            and all(q['speed']>.05 for q in moving['steps'][1:3]) and moving['steps'][3]['speed']==0
            and all(q['speed']==0 for q in parked['steps']) and moving['first_drive']['status']['at']==34600
            and moving['steps'][-1]['status']['reason']=='no_task_lease'
            and parked['steps'][-1]['status']['reason']=='stale_state'
            and all(s['frames'][0]['wall_only_expired'] and
                    all(f['confirming_renewal'] for f in s['frames'][1:]) for s in actual['intervals']),
            '3518 运动中拒控、静止制动或跟踪状态不符')
    expected_tail=[(t,0.,0.,1.,True) for t in range(149450,182301,50)]
    require(review.get('terminal_hold')==dict(count=658,start=149450,end=182300,all_accepted_brake=True,
            digest=digest(expected_tail)),'3518 末段静止制动凭证不符')


def dock_permit_slots(db,cid,*,projected=None):
    """旧组七次诊断和补测已完成，本组第三次原始实跑前不得提前建诊断。"""
    dock_slots(db,db.execute('SELECT cid FROM slots WHERE slot=3501').fetchone()[0],projected=True,completed=True)
    actual=list(map(tuple,db.execute("""SELECT slot,rep,kind,side,json_extract(result,'$.platform'),
        json_extract(result,'$.algorithm') FROM slots WHERE batch=? AND cid=? ORDER BY slot""",(BATCH,cid))))
    expected=[(3517,1,'original',0,'通过','失败'),(3518,2,'original',0,'证据不足','证据不足'),
              (3519,3,'original',0,None,None)]
    if projected or (projected is None and len(actual)==4):
        expected.append((4228,1,'retest',0,None,None))
        link,=db.execute("""SELECT r.original,r.slot,f.original,f.retry FROM retests r
            JOIN formal_repairs f ON f.retry=r.slot WHERE r.slot=4228""")
        require(tuple(link)==(3518,4228,3518,4228),'3518 补测前驱不符')
    require(cid=='1ea794be8e000a21b52a3fa39886b379b0495d2ae47f6677b4fdb2d2dab259bb' and actual==expected,
            '3518 原始状态、已执行补测或剩余任务变化')


DIAGNOSTIC_GAPS='855b73edfd56a4be9672e5ed6dca9245d9b3f589d8b35d1c1371c0a07d17cada'


def verify_diagnostic_gaps(review,span):
    """仅核对 4171 原件。区分启动前的未使能间隔与行驶中授权过期。"""
    gaps=review.get('grant_gaps')
    require(digest(gaps)==DIAGNOSTIC_GAPS and gaps['lease']==digest(review['lease_review']),
            '4171 独立授权间隔复核变化')
    idle,active=gaps['gaps']
    require(idle['elapsed_ns']==501405529 and not idle['before']['enabled'] and not idle['after']['enabled']
            and [s['ms'] for s in idle['steps']]==[2200,2250,2300]
            and all(not s['accepted'] and s['speed']==s['throttle']==0 and s['brake']==1 for s in idle['steps'])
            and active['elapsed_ns']==1685124449 and active['before']==span['grants'][1]
            and active['after']==span['grants'][2] and active['before']['enabled'] and active['after']['enabled']
            and [f['ms'] for f in span['frames']]==[65600,65650,65700]
            and span['frames'][0]['wall_only_expired'] and span['frames'][0]['speed']>.05
            and all(f['speed']==0 and f['confirming_renewal'] for f in span['frames'][1:]),
            '4171 未使能窗口、运动中拒控或停稳确认异常')


NARROW=ClosedRenewal(
    SOURCE='s-q11-_05zkq36',
    PREVIOUS='s-q11-kq05h1ap',
    starts={1558:'23adf7d764c64a818c976b3e74a58851',1559:'0162b4ba2b13498c9b00955336580678',
        1560:'8d967ca1955145f2bc478fed7e89e9d3',1561:'a7333e0984c34c78bd06268d0c653ce6',
        1562:'b5560fec9d954ed29f3baaa8c2c7916f'},
    INPUTS='c5251dade6ff5675f27ca154addfd5d5af952213dd960562484676eb0cdd1906',
    TICKET='5cc608b107ee1745901be45e5e92288eeb9509fb71ac66ea9e8692dfea7e0fac',
    LOG='329b2c45b467dd2ee22c57a55fd7b8c95702bf8ad2aca5a2263d5b594b91725a',
    HEAD='964ac78fd8a45296ef2fc0375e13c9020296da23afe306f3f301cac9c8c9cd08',
    POSITION='d3a8fcce9374cee29890395f79f9dad04f8f8153ea487228b1c55f1ed2d8f6df',
    RESULT='87324e75cf773d203802028e953578eeeb9f87029eccf5d3cd6c1bce9a4d21f2',
    LEASE='d66784376927d5090123e07d970cdbb97f281c04e3d97a7c3293801cf9bd117a',
    SAFETY='8545ed658d4e0e0ab0588f4f923a55a4f4c4d42e72ff23940273b235e08b03a6',
    REPAIR='9d56fa30fd98ece9d7419c2076a075f94f54a93b67edd89c3f2f24820b73ef2b',
    slot=1562,retry=4156,frames=3650,grants=1825,before=(5200,93),after=(5400,107),holds=1,
    records=299,pending=76,available=160,previous_ns=34250377902795,active_ns=264634587099)

FOLLOW=ClosedRenewal(
    SOURCE='s-q11-kkgwuo1_',PREVIOUS='s-q11-ovxjfpas',
    starts={1791:'4f747a32d56344e88b7b9706fc6280d6',1837:'fd1160d86e2d44f09b1065df5778a898'},
    INPUTS='3bd178868ea0639b1e18606724fdfdb8ae8dab1e31ed731bdf1b2fd0ca290e46',
    TICKET='f3480c7ee7da3f111afb689b9e8e8819acdd28c0fcb1b6a189414b00314941d9',
    LOG='1d43e52d5ae586a81aa2e805891fee8aed298fc11179afbb45fe7dbf8d13a28a',
    HEAD='cd610a7e3ca7a76c7d380b4e0daf0e1669058e19bd933aa13a6f7460dff4854a',
    POSITION='2769a9bc7dde75134cb3f2e5001512b44da9d17484adc752ac9f09d5aaeabcb9',
    RESULT='0b509bad17c31b9edecbed4aecdd373129775234420015a585f3ca26898f8e54',
    LEASE='e3d9fb46b10f51240b526e6f5904de07bc5dfe5bbaf4e786fc93b0565b635f41',
    SAFETY='6c94158171d08edf1ee9606a203948c324aefc997c827305a0e952a61550057c',
    REPAIR='15ce8d59ca96d0a159140717df477b4c47d0ff65615b4dfad71cd70a7f78d443',
    slot=1837,retry=4165,frames=1801,grants=901,before=(26700,527),after=(26950,560),holds=0,
    records=334,pending=50,available=134,previous_ns=44813106762204,active_ns=117275543292)

FOLLOW_DIAGNOSTIC=ClosedRenewal(
    SOURCE='s-q11-9ptpqmuf',PREVIOUS='s-q11-oepipp_2',
    starts={4167:'3ccb013687c64ced8e9cca775dae306b',4168:'84d067c507d5467db4c6c7c86b94703c',
            4169:'75a428d540fb4a62a618f28d2ca3399c',4170:'7be00d180ed94eca86ffd034a25a8b5e',
            4171:'4fbee915ffcb4c91be06a3ddd6b5eff3'},
    INPUTS='caa2abcbc08e69329d94a688fae8bdc0eca06431861eabffc597b5670f981129',
    TICKET='032c748d966d3be85ff71735734d57c94234c2f4a9e5f4070f6356a8ad836cb0',
    LOG='bea6ba0579b7c48280bb949e066e5eb2ffdeca24119928855ae7d368dfe551b6',
    HEAD='9bad7b14ea9db20690f12d2fba839c1fe01ad0e6f1817ccf15bb1007b3433b3f',
    POSITION='172087fe27eec32ac00be830478a1739459485fa3c842933c42e7ce06f3d9409',
    RESULT='0b71d92ead2bf6c324227c7f5d431f07fde583344347f555e41ccf585572ca8a',
    LEASE='6e6aaa83466df64e49d1c3a117fadce0ce69d49eb61c646d1353c8fea2312c9a',
    SAFETY='b0429fcf16733a222c83bfdb6cad9142e0da38633f92c6a04512c8e7c042304d',
    REPAIR='b44a3769cdf48462411b417dd4814d15855a4ae82a7878a3db390b1c61480027',
    slot=4171,retry=4173,frames=1801,grants=901,before=(65550,1300),after=(65750,1330),holds=2,
    records=343,pending=48,available=132,previous_ns=45923116366081,active_ns=122121961782)

CUT_IN=ClosedRenewal(
    SOURCE='s-q11-kq7um376',PREVIOUS='s-q11-9ptpqmuf',
    starts='31daba4e6483507024803f30a271d7b1396b10a6ea526912afafb71047a9400c',
    INPUTS='22c7838b4d1725fa32f6a435caf1bae92f3e66c8c3b2eb5c6a40d1ed4196aec3',
    TICKET='6d6bcadc917d72a2be021d29d7857e92258f74afd29cb7115b8c8181ab9ace10',
    LOG='129705fc9b1b38edec858141ba432e98d15a29dfcd0700503d542801912c85f5',
    HEAD='4a34de48a8fbf68ed1726ed6910a9c229f0b3d20d49bd1a2386380e197873461',
    POSITION='0551e6e0341aef34b9245c00058943fda45cd1c1cee900e403d7a85fcb68b264',
    RESULT='d496b8ca8bfb17cdafc1871b0d12634c735b0afeb5a3cc1d5a5131afe7c3f65b',
    LEASE='8edcbc497d67473612bc6e11a80b21048c6c2523806fe1b85c21e2bb60867dec',
    SAFETY='a8c06f7fbc52237d0be756bd443d4fa3acd37d0a68e36fad53b0db9d7e522e8b',
    REPAIR='d2ce57e8bf200db2e1889b46290f2806e1a8596f02df132884d86730f38777d9',
    slot=2740,retry=4182,frames=1801,grants=900,before=(65050,2106),after=(68600,2265),holds=3,
    records=387,pending=14,available=98,previous_ns=53571702505713,active_ns=249576423920)

CUT_IN_RETRY=ClosedRenewal(
    SOURCE='s-q11-pqel1gul',PREVIOUS='s-q11-51e0noif',
    starts='a1a226dac7bfdac72b3213fb88a40cb0071dbddcf6a460326ef2743666713d8f',
    INPUTS='5f47269948ba5e2eceb8ea5aad945bbd31449286b0894e739c7b655fe7b70402',
    TICKET='442d5880574b84fabafb4508e88bab65aca734bd0047639c636f145875431bfc',
    LOG='fd00641f879719b125bee70dfb4964ddaa21a0413a95319311bd502f85794d9f',
    HEAD='5ab8efea22e3afb3957371234bfd3e55d447bf1c1615cd421146a57a8c061e19',
    POSITION='23a0e1e22de34da2890580e21a93fdbef34a9b1e050eedc1bd000da279f529e6',
    RESULT='4b10662a0f5678f30736a3ebc8efec9c9792d971adf63699d1bfcfb87bded948',
    LEASE='043c51e520b21ebc3018e6d629f0fc02183cc15310bfd6cc146aa11ce67e0e82',
    SAFETY='c12a664dfbe79c57aac9fc8dad63790fbb736868366fa4e76bf18c891da5d428',
    REPAIR='c18e844437b450b8811a0e8460268be86e9bc00add219c33c62d189af3d48d2f',
    slot=4184,retry=4185,frames=1801,grants=900,before=(46150,1450),after=(46400,1478),holds=1,
    records=391,pending=13,available=97,previous_ns=54428727594548,active_ns=230356472034)

DOCK=ClosedRenewal(
    SOURCE='s-q11-x972ftk0',PREVIOUS='s-q11-exlmboin',
    starts={3501:'6c1b758b612845068433e65db6107d56'},
    INPUTS='410e614e665989536325b5be9ec78192b3a9e36ea71cf959ed99f819068f3a1e',
    TICKET='586ae860b6dc8cbb964418e88e9db51b1fefd7db9a6de7f409ccdaa8445dbed9',
    LOG='690f15b5112e0c65add132479d0f328f73a706ec1c1008dcc5832361836c97a3',
    HEAD='8dfa8a7bb910a5baf7b4ec743ec741ffcdb7defa006d7b5b1aee4d7a0d0c069d',
    POSITION='4abc633719f724d393fd95752c47611e3363f20159bd9eacacf643a75ae5be94',
    RESULT='6df3b2c9b56bfbd6ce8b326516b16163235e38530c2a28c1ad656e4c34d4e673',
    LEASE='3387b367becd9f3443dd427f312a8fd5276d2d352008797cb31a4265fdc4ef3f',
    SAFETY='639aa68ca8da3ae2fff970b234bb2b010196821fcb95fa44ab95d12febde4521',
    REPAIR='2eea67614c28ef5e2a2e84e9c8cfa7bd89e213ffbf10f1800cca72b6dea45845',
    slot=3501,retry=4227,frames=3647,grants=1824,before=(81550,1618),after=(86850,1851),holds=0,
    records=478,pending=45,available=45,previous_ns=69869144746897,active_ns=226882312220)

DOCK_PERMIT=ClosedRenewal(
    SOURCE='s-q11-lx78f4s3',PREVIOUS='s-q11-x972ftk0',
    starts='73b61dfa06cf8604c2ff711efdd12cccdeb23b8b9f18edeae0a16fbe5bef8963',
    INPUTS='3febfbdafe94b820a691c345e71f84d750894341f8045167d7a67d3c538a46b7',
    TICKET='423de6934cda4117c890245ddc1a8e82524c29cbc104a0fe162769457b909d75',
    LOG='8851718b4cdf462dda20852e67d494acb6331ef7d70b3300920c3606eec6d558',
    HEAD='b53cebca3e0fb5520dd5719055eee752cbc2f2b3d7618b0ed1edf53f778bc14e',
    POSITION='8f9ba0549c09a83ead98c386fb96c6f4ef13764f45a3bc328fa9b6336ee1cf39',
    RESULT='39f45d2d8c1098eef11a5eec1b40a2e0a444a1b4eba6a4cddb2a69a26d8d4e41',
    LEASE='8d81cc7c059b504867b1b218ede397fc475f73b85243a08d3efbd87e95365d01',
    SAFETY='6ed474fa130aa6ba2034a09173c65f63e586e5ca159690530142f2a03fd20d5f',
    REPAIR='b8c82b57cd5884ac43983a7cf8adbb739a111258d4cb3379b2fd2f3300c25cc3',
    slot=3518,retry=4228,frames=3647,grants=1824,before=(34250,672),after=(149450,3068),holds=2,
    records=488,pending=43,available=43,previous_ns=72154131570550,active_ns=213895874102)

CASES={case.SOURCE:case for case in (NARROW,FOLLOW,FOLLOW_DIAGNOSTIC,CUT_IN,CUT_IN_RETRY,DOCK,DOCK_PERMIT)}
BY_SLOT={case.slot:case for case in CASES.values()}
