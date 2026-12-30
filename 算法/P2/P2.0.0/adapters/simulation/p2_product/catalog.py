"""Read-only native archive binding for P2 product runs and the report picker."""
from pathlib import Path
import hashlib
import json
import math
import re
import sqlite3

from history import read_run


ERRORS=(ValueError,TypeError,OSError,KeyError,IndexError,sqlite3.Error,AttributeError)
RECORD_FILES=('manifest.json','sdk-members.json','sdk-execution.json','route.json','history.db',
              'sdk.blocks','diagnostics.blocks','trigger.json')


def read(p):
    return json.loads(p.read_bytes())


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def digest(value):
    if not isinstance(value,bytes):
        value=json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
    return hashlib.sha256(value).hexdigest()


def secure(path,root):
    require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
            '原件路径不可用 '+path.name)
    return path


def hash_file(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(2**20),b''):
            h.update(chunk)
    return h.hexdigest()


def stamp(path):
    stat=path.stat()
    return stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns


def check_route(run,reply):
    ctx=run.manifest['p2_context']
    require(reply['permission']['context']==ctx and reply['now_ms']==0,'GP 上下文不匹配')
    route=reply.get('route')
    if not route:
        require(reply['check']['ok'] is False and reply['check']['reason'] and
                reply['permission']['move'] is False,'GP 无路线也无拒绝证据')
        return
    h=route['header']
    require(reply['check']['ok'] is True and h['context']==ctx and h['instance']==ctx['task'] and
            h['source']=='gp' and h['stamp_ms']==0 and reply['summary']['digest'],'GP 身份不匹配')
    points=route['samples']
    require(isinstance(points,list) and len(points)>=2 and
            all(type(q['pose'][axis]) in (float,int) and math.isfinite(q['pose'][axis])
                for q in points for axis in ('x','y','yaw')),'路线数据不完整')


class Catalog:
    def __init__(self,state):
        self.state=Path(state).resolve(strict=True)
        self.file=secure(self.state/'freeze.json',self.state)
        self.initial=stamp(self.file)
        self.freeze=read(self.file)
        self.cases={}
        self._verified={}
        self._handoffs={}
        self.reason=''
        self.header_hash=hash_file(self.file)
        v=self.freeze['versions']
        require(self.freeze['schema']==1 and v['planning']['version']=='P2.0.0' and
                self.freeze['acceptance'] is v['planning']['frozen'] and
                self.freeze['step_ms']==50,'批次身份不符')
        self._module_receipt=None
        if 'module_origin' in self.freeze:
            require(len(self.freeze['cases'])==1 and 'module_profile' in self.freeze['cases'][0],
                    '工作台来源不能混入其他采集任务')
        for case in self.freeze['cases']:
            n=case['slot']
            require(type(n) is int and 1<=n<=4026 and n not in self.cases and
                    case['rep']==(n-1)%3+1 and case['id']==case['condition']['id']==case['case_id'] and
                    digest(case['condition'])==case['cid'] and
                    digest({k:x for k,x in case.items() if k!='case_sha256'})==case['case_sha256'],
                    '场景或重复身份不匹配')
            if ('module_profile' in case or 'engineering_edit' in v.get('control',{}) or
                    str(case.get('supplement','')).startswith('S-module-v1-') or
                    str(self.freeze.get('supplement','')).startswith('S-module-v1-')):
                from .edited import check_archive
                from .receipt_audit import C1_DIGEST
                check_archive(case,self.freeze,C1_DIGEST)
                if 'module_origin' in self.freeze:
                    from .editor_origin import challenge, validate
                    origin=self.freeze['module_origin']
                    expected=challenge(self.state.name,origin['challenge']['run_id'],
                                       case['module_profile'],case['case_sha256'])
                    self._module_receipt=validate(origin,expected,case,v)
            if 'destination' in case or str(case.get('supplement','')).startswith('S-goal-v1-'):
                from .cases import verify
                require(self.freeze.get('interactive') is True and self.freeze['acceptance'] is False and
                        self.freeze.get('supplement')==case.get('supplement') and case.get('destination') and
                        len(self.freeze['cases'])==1 and case['layer']=='新增' and not case.get('operator_actions'),
                        '人工目标不属于独立工程任务')
                verify(case)
            if case.get('operator_actions'):
                from .operator_input import PROFILE
                require(self.freeze.get('interactive') is True and self.freeze['acceptance'] is False
                        and self.freeze.get('supplement')==case.get('supplement')==PROFILE
                        and len(self.freeze['cases'])==1 and case['layer']=='新增',
                        '人工处置记录不得作为正式证据或原始位置')
            if 'speed_exercise' in case or str(case.get('supplement','')).startswith('P2-speed-'):
                from .cases import verify
                from .speed_exercise import enabled
                require(self.freeze.get('supplement')==case.get('supplement') and
                        enabled(case,self.freeze['acceptance'],self.freeze.get('interactive'),len(self.freeze['cases'])),
                        '速度专项不属于工程独立批次')
                verify(case)
            self.cases[n]=case
        self._index_key=None
        self._index={}

    def dispatched(self):
        require(stamp(self.file)==self.initial,'批次清单发生变化，请重新打开')
        f=self.state/'dispatch.jsonl'
        if not f.exists():
            return {}
        key=stamp(secure(f,self.state))
        if key!=self._index_key:
            slots={}
            for line in f.read_bytes().splitlines():
                entry=json.loads(line)
                n,token=entry['slot'],entry['run_id']
                c=self.cases[n]
                require(c['supported'] is True and re.fullmatch('[a-f0-9]{32}',token) and
                        n not in slots and token not in slots.values() and
                        (entry['case_id'],entry['cid'],entry['repeat'])==(c['case_id'],c['cid'],c['rep']),
                        '派发表有重复、未支持或错配')
                slots[n]=token
            self._index=slots
            self._index_key=key
        return dict(self._index)

    def get(self,token):
        require(isinstance(token,str) and re.fullmatch('[a-f0-9]{32}',token),'运行编号无效')
        slot=next((n for n,t in self.dispatched().items() if t==token),None)
        require(slot is not None,'未登记的运行')
        case=self.cases[slot]
        directory=self.state/'runs'/token
        require(not directory.is_symlink() and directory.resolve().is_relative_to(self.state),
                '禁止链接到其他录制')
        secure(directory/'manifest.json',directory)
        run=read_run(self.state/'runs',token)
        m=run.manifest
        meta=m['snapshot']['p2_product']
        versions=self.freeze['versions']
        require(m['p2_context']['task']==token==m['request_id']==run.run_id and
                (meta['slot'],meta['case_id'],meta['repeat'],meta['condition_hash'])==
                (slot,case['case_id'],case['rep'],case['cid']) and
                meta['version']==versions['planning']['version'] and meta['controller_version']=='C1.0.0' and
                meta['build']==versions['planning']['build_sha256'] and
                meta['ego']==m['p2_context']['ego']==m['binding']['ego']=='Ego_001' and
                meta['acceptance'] is self.freeze['acceptance'] and m['condition']==case and
                m['snapshot']['bundle_id']==case['bundle_id'] and
                all(m['binding'][k]['identity']==versions[k] for k in ('planning','control')),
                '车辆、运行条件或版本不一致')
        # Source-less legacy recordings remain playable. Never mark their source verified.
        if self._module_receipt is not None or 'module_receipt' in m:
            require(self._module_receipt is not None and self._module_receipt['run_id']==token and
                    m.get('module_receipt')==self._module_receipt and
                    digest(m['deployment'])==digest(versions['deployment']),
                    '运行号、实装来源回执或启动组合失配')
        return run

    def verify(self,run):
        if run.status!='complete':
            return False,{'recording':'录制进行中','interrupted':'录制中断'}.get(run.status,'未完整录制')
        paths=[secure(run.path/f,run.path) for f in RECORD_FILES]
        signature=tuple(stamp(p) for p in paths)
        cached=self._verified.get(run.run_id)
        if cached and cached[0]==signature:
            return cached[1]
        check_route(run,read(run.path/'route.json')['reply'])
        audit=run.audit()
        listing=run.listing()
        require(audit['status']=='verified' and not audit['gaps'] and listing['frame_count']>0 and
                set(listing['sdk_members'])=={'planning','control'},'双模块录制未通过完整性核查')
        require(read(run.path/'trigger.json')['verified_frames']==listing['frame_count'] and
                read(run.path/'sdk-execution.json')['steps']==listing['frame_count'],'回读与实录帧数不符')
        initial=run.manifest['p2_context']
        chain=()
        if run.manifest['condition']['category']=='S08':
            from .route_chain import trace
            chain=trace(run.frames(),run.manifest)
        final=chain[-1]['context'] if chain else initial
        for tick,identity in ((0,initial),(listing['last_ms'],final)):
            packet=run.at(tick); frame=packet['frame']
            require(not packet['gaps'] and frame['sim_ms']==tick and
                    digest(frame['p2']['context'])==digest(identity) and
                    frame['p2']['case_id']==run.manifest['condition']['case_id'],'首尾帧身份或时刻不符')
        require(signature==tuple(stamp(p) for p in paths),'核对路线交接期间原件变化')
        self._handoffs[run.run_id]=(signature,chain)
        self._verified[run.run_id]=(signature,(True,''))
        return True,''

    def committed_route(self,run,context,ms):
        """Return the immutable GP transfer applying at this exact recorded time."""
        from .route_chain import active
        cache=self._handoffs.get(run.run_id)
        if not cache:
            return None
        require(run.path==self.state/'runs'/run.run_id and
                tuple(stamp(secure(run.path/f,run.path)) for f in RECORD_FILES)==cache[0],
                '原始轨迹已变化，请重新核验')
        return active(cache[1],context,ms)

    def rows(self,*,use_assessment=True):
        ids={}
        self.reason=''
        try:
            ids=self.dispatched()
        except ERRORS as exc:
            self.reason='派发表不可用 · '+str(exc)
        assessed={}
        report_issue=''
        report=self.state/'assessment.json'
        if use_assessment and report.exists():
            try:
                doc=read(secure(report,self.state))
                require(doc['freeze_sha256']==self.header_hash and
                        doc['dispatch_sha256']==hash_file(self.state/'dispatch.jsonl') and
                        doc['campaign']==self.state.name,'报告与当前批次不符')
                require(doc['acceptance'] is self.freeze['acceptance'] and
                        doc['source']['planning']==self.freeze['versions']['planning'] and
                        doc['source']['control']==self.freeze['versions']['control'] and
                        doc['source']['build_record']==self.freeze['versions']['build_record'] and
                        doc['host']['sha256']==hash_file(secure(self.state/'host.jsonl',self.state)),
                        '报告与候选、控制或主机记录不同')
                if any(x.get('passed') for x in doc['runs']):
                    require(doc['source']['ok'] is True and doc['host']['ok'] is True and
                            self.freeze['acceptance'] is True,'缺证或工程批次出现通过判定')
                assessed={r['run_id']:r for r in doc['runs']}
                require(len(assessed)==len(doc['runs']) and set(assessed)==set(ids.values()),'报告运行集合不符')
            except ERRORS as exc:
                assessed={}
                report_issue='报告缺证 · '+str(exc)
        for n,case in self.cases.items():
            token=ids.get(n)
            item=dict(slot=n,case_id=case['case_id'],condition_hash=case['cid'],label=case['display_id']+' '+case['label'],
                      repeat=case['rep'],run_id=token,complete=False,verdict='未执行',
                      reason=self.reason or '尚未派发',at_ms=None)
            listing=None
            if not case['supported']:
                item.update(verdict='不支持',reason='，'.join(case['reasons']))
            elif token:
                try:
                    run=self.get(token)
                    ready,reason=self.verify(run)
                    if ready:
                        from copy import deepcopy
                        listing=deepcopy(run.listing())
                        listing['snapshot']['p2_product']['complete']=True
                        failed=run.outcome.get('status')=='failed'
                        verdict='失败' if failed else '待核验' if self.freeze['acceptance'] else '工程实录'
                        item.update(complete=True,verdict=verdict,reason=run.outcome.get('reason') or '缺少终态原因',
                                    at_ms=int(listing['last_ms']))
                        if report_issue:
                            item.update(verdict=verdict+' · 缺证',reason=item['reason']+' · '+report_issue)
                        if token in assessed:
                            try:
                                self._present(item,run,assessed[token],listing)
                            except ERRORS as exc:
                                item.update(verdict=verdict+' · 缺证',reason=item['reason']+' · '+str(exc))
                    else:
                        item.update(verdict=reason,reason=run.outcome.get('reason') or reason)
                except ERRORS as exc:
                    item.update(complete=False,verdict='无完整录制',reason=str(exc),at_ms=None)
                    listing=None
            item.update(status=item['verdict'],focus_ms=item['at_ms'])
            yield item,listing

    def _present(self,item,run,row,listing):
        if row.get('complete') is False:
            # Some earlier readers compared the last route to the initial one.
            # Keep the bound missing-evidence verdict. Verify the actual recording
            # separately and allow playback only with the full transaction chain.
            chain=self._handoffs.get(run.run_id,(None,()))[1]
            require(chain and row['passed'] is False and row['verdict']=='缺证' and
                    row['reason']=='原始证据无法复核 首尾帧身份或时刻不符' and
                    row['candidate']==self.freeze['versions']['planning']['build_sha256'] and
                    row['run_id']==run.run_id and row['slot']==item['slot'] and
                    row['case_id']==item['case_id'] and row['cid']==item['condition_hash'] and
                    row['repeat']==item['repeat'] and row['focus_ms'] is None,
                    '未绑定完整评估或报告身份不符')
            files={k:hash_file(secure(run.path/k,run.path)) for k in (*RECORD_FILES,'audit.json')}
            ms=chain[0]['ms']
            require(self.committed_route(run,chain[0]['context'],ms) is not None,
                    '缺少可核实的实录路线版本')
            item.update(passed=False,verdict='缺证',reason=row['reason']+'。已核实改路录制，未补写原评估。',
                        at_ms=ms,metrics={},findings=[dict(kind='缺证',ms=ms,reason=row['reason'])],
                        safety=dict(known=False,observed=None),evaluated=False,
                        evidence=dict(archive=files,original=row,source='playback_only',
                            markers=[dict(label='NAV 已授权改路',at_ms=e['ms']) for e in chain]))
            return
        require(row['slot']==item['slot'] and row['outcome']==run.outcome and
                row['frames']==listing['frame_count'] and
                row['candidate']==self.freeze['versions']['planning']['build_sha256'],'报告与终态冲突')
        keys=set(RECORD_FILES)|{'audit.json'}
        require(set(row['archive'])==keys and all(hash_file(secure(run.path/k,run.path))==row['archive'][k]
               for k in keys),'报告与原件摘要不符')
        t=row['focus_ms']
        require(type(t) is int and 0<=t<=listing['last_ms'] and t%50==0 and run.at(t)['frame']['sim_ms']==t,
                '定位时刻无实录')
        if run.outcome['status']=='failed':
            require(not row['passed'],'失败与通过判定冲突')
        require(row['run_id']==run.run_id and row['cid']==item['condition_hash'] and
                row['case_id']==item['case_id'] and row['repeat']==item['repeat'] and
                row['complete'] is True,'报告与条件或重复序号不符')
        if 'permit_sha256' in row:
            require(hash_file(secure(run.path/'permits.json',run.path))==row['permit_sha256'],'许可档案变化')
        q=row['metrics']
        require(q['frame_count']==row['frames'] and len(q['metrics'])==33 and len(q['service_metrics'])==16
                and q['rules_sha256']==self.freeze['gates']['rules'],'评估项数、规则或帧数不符')
        if row['passed'] or row['verdict']=='符合':
            require(row['passed'] is True and row['verdict']=='符合' and self.freeze['acceptance']
                    and not row['findings'] and row['audit']['ok'] and row['safety']['known']
                    and not row['safety']['observed'] and not row['obligations'].get('unknown')
                    and all(v['verdict'] in ('通过','不适用') for v in q['metrics'].values()),
                    '报告判定与指标、回执或安全证据冲突')
        markers=[dict(label=f['kind']+' '+f['reason'],at_ms=f['ms']) for f in row['findings']
                 if type(f['ms']) is int and 0<=f['ms']<=listing['last_ms'] and f['ms']%50==0]
        for label,ms in q['events'].items():
            if type(ms) is int and 0<=ms<=listing['last_ms'] and ms%50==0:
                markers.append(dict(label=label,at_ms=ms))
        item.update(verdict=row['verdict'],reason=row['reason'],at_ms=t,passed=row['passed'],
            safety=row['safety'],findings=row['findings'],obligations=row['obligations'],
            metrics={**q['metrics'],**q['service_metrics']},
            deadline_evidence=q['supplementary'].get('deadline_evidence'),
            evidence=dict(events=q['events'],markers=markers,issues=row['findings'],
                          motion=q['motion'],diagnostics=q['failed_service_metrics'],
                          gaps=q['missing_service_metrics'],archive=row['archive']))
