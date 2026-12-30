"""Index completed formal recordings inside one viewer. Never cache an active or changing run."""
import hashlib
import json
import stat
from threading import RLock

from .contract import ensure, stamp, token


def identity(path, directory=False):
    s = path.lstat()
    ensure(stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode),
           '原件缺失、类型改变或链接替换 · '+path.name)
    # A small receipt can be rewritten in the same filesystem tick, with the same length.
    digest = hashlib.sha256(path.read_bytes()).digest() if not directory and s.st_size <= 4096 else None
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, digest


def observation(run, item):
    """Keep the evaluator text and the actual frame distinct, including one-tick actuation lag."""
    ms = item['at_ms']
    f = run.at(ms)['frame']
    p = f['p2']
    context = p['context']
    ensure(f['sim_ms']==ms and p['case_id']==item['case_id'] and context['task']==run.run_id==item['run_id']
           and context['ego']==run.manifest['snapshot']['p2_product']['ego'], '诊断帧来源不一致')
    control = p.get('control') or {}
    receipt = control.get('receipt') or {}
    head = receipt.get('header') or {}
    valid = (head.get('context')==context and head.get('instance')==run.run_id and
             stamp(head.get('stamp_ms')) and head['stamp_ms']==ms and head.get('source')=='c1')
    return dict(ms=ms, run_id=run.run_id, ego=context['ego'], map=context.get('map'),
                x=f.get('x'), y=f.get('y'), yaw=f.get('yaw'), speed=f.get('speed'),
                command={k:control.get(k) for k in ('throttle','brake','reason')}, receipt=receipt,
                receipt_bound=valid, applied=f.get('control'), localization=(p.get('product') or {}).get('localization'))


def rejected_receipts(run, item):
    """Bind refusal to this run's verified trigger, not a phrase in a scenario name."""
    summary = item['evidence']['archive']
    path = run.path/'trigger.json'
    signature = identity(path)
    blob = path.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    ensure(digest == summary['trigger.json'] and signature == identity(path),
           '操作回执档案变化或摘要不一致')
    trigger = json.loads(blob)
    manifest = run.manifest
    case = manifest['condition']
    ensure(item['run_id'] == run.run_id == manifest['run_id'] and
           case['slot'] == trigger['slot'] == item['slot'] and
           case['cid'] == trigger['cid'] == item['condition_hash'] and
           trigger['case_sha256'] == case['case_sha256'] and
           trigger['verified_frames'] == manifest['frame_count'] and
           trigger['last_ms'] == manifest['last_ms'], '操作回执与运行或条件不一致')
    marked = trigger['rejected']
    receipts = trigger['receipts']
    ensure(isinstance(marked, list) and isinstance(receipts, list) and
           all(isinstance(r, dict) for r in receipts), '操作回执列表不完整')
    seen = set()
    result = []
    for r in receipts:
        if r.get('status') != 'rejected':
            continue
        rid, ms = r['id'], r['source_ms']
        ensure(isinstance(rid, str) and rid and rid not in seen and
               stamp(ms) and ms % 50 == 0 and ms <= manifest['last_ms'] and
               isinstance(r['reason'], str) and r['reason'].strip(), '拒绝回执身份或时刻缺证')
        proof = r['evidence']
        request, reply = proof['command'], proof['response']
        ensure(request['id'] and request['id'] == reply['id'] and request['op'] == reply['op'] and
               stamp(request['source_ms']) and request['source_ms'] <= ms and
               stamp(reply['source_ms']) and reply['source_ms'] == ms and
               reply['status'] == 'rejected' and reply['reason'] == r['reason'],
               '拒绝回执未匹配原始请求和响应')
        detail = reply.get('evidence') or {}
        if 'instance' in detail:
            ensure(detail['instance'] == run.run_id, '拒绝回执来自其他实例')
        if request.get('closure_id'):
            ensure(request['closure_id'].split('/')[0] == run.run_id, '改路回执来自其他实例')
        seen.add(rid)
        result.append(dict(run_id=run.run_id, receipt=rid, request=request['id'], op=reply['op'],
                           requested_ms=request['source_ms'], source_ms=ms, reason=r['reason'],
                           status=reply['status'], trigger_sha256=digest))
    ensure(len(marked) == len(seen) and set(marked) == seen, '拒绝索引与原始回执不符')
    return result


def refusal_proof(run, item):
    try:
        return dict(item, rejections=rejected_receipts(run, item))
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as error:
        return dict(item, rejections=[], receipt_issue='拒绝回执缺证 · '+str(error))


class FinalCatalog:
    """A snapshot is published only after Catalog validates all content and both signatures agree."""
    def __init__(self, inner, files):
        self.inner=inner
        self.state=inner.state
        self.freeze=inner.freeze
        self.files=tuple(files)
        self.guard=RLock()
        self.fingerprint=None
        self.items=None
        self.scopes={}
        self.index_guard=RLock()
        self.latest=None

    @property
    def reason(self):
        return self.inner.reason

    def signature(self, paths):
        ensure(self.state.resolve(strict=True)==self.state, '原始目录中存在替换链接')
        return tuple(identity(p,d) for p,d in paths)

    def require_stable(self, paths, before):
        try:
            stable=self.signature(paths)==before
        except (ValueError,OSError):
            stable=False
        if not stable:
            self.items=None
            raise ValueError('录制或报告已变化，请关闭后重新核验原始目录')

    def prepare(self):
        root=self.state
        ids=self.inner.dispatched()
        if not ids:
            return False
        base=[(root,True),(root/'runs',True)]
        base.extend((root/k,False) for k in ('freeze.json','active.json','dispatch.jsonl','assessment.json','host.jsonl'))
        groups={}
        for ident in ids.values():
            ensure(token(ident),'运行身份缺失')
            folder=root/'runs'/ident
            group=[(folder,True)]+[(folder/k,False) for k in self.files]
            groups[ident]=group
        paths=base+[p for g in groups.values() for p in g]
        before=self.signature(paths)
        if json.loads((root/'active.json').read_bytes()).get('token') is not None:
            return False
        result=[]
        for item,listing in self.inner.rows():
            if listing and item.get('complete') and 'passed' in item and item.get('evidence',{}).get('archive'):
                run=self.inner.get(item['run_id'])
                focus=observation(run,item)
                item=refusal_proof(run,dict(item,focus_frame=focus))
                failed_metric=' · '.join(
                    f"{k} {x.get('value')} {x.get('unit')} · 门限 {x.get('limit')} {x.get('unit')}"
                    for k,x in item['metrics'].items() if x.get('verdict')=='失败' and not x.get('reference'))
                listing=dict(listing,report_result=dict(slot=item['slot'],run_id=run.run_id,
                             safety=item['safety'],failed_metric=failed_metric,
                             verdict=item['verdict'],reason=item['reason'],passed=item['passed'],at_ms=item['at_ms']))
            elif item.get('run_id'):
                return False
            result.append((item,listing))
        ensure(self.inner.dispatched()==ids and {r['run_id'] for r,_ in result if r.get('run_id')}==set(ids.values()),
               '索引构建中派发范围变化')
        self.require_stable(paths,before)
        by_path=dict(zip(paths,before))
        self.scopes={i:(base+g,tuple(by_path[p] for p in base+g)) for i,g in groups.items()}
        self.fingerprint=(paths,before)
        self.items=tuple(result)
        return True

    def replay_index(self, ident):
        """Share a single sealed recording between report and playlist. Never cache a live run."""
        from .channels import indexed
        # Do not hold the catalog's general lock while the marker scan is in progress.
        with self.index_guard:
            run=self.get(ident)
            if self.latest is None or self.latest[0]!=ident:
                summary, data=indexed(run)
                self.get(ident)
                self.latest=(ident,summary,data)
            _,summary,data=self.latest
            result=dict(run.listing(),**summary)
            self.get(ident)
            return result,data

    def rows(self,*,use_assessment=True):
        with self.guard:
            ensure(self.items is not None,'目录状态已改变，请重新核对')
            self.require_stable(*self.fingerprint)
            result=self.items
        return iter(result)

    def get(self, ident):
        with self.guard:
            ensure(self.items is not None and ident in self.scopes,'录制身份已改变或不在原批次')
            self.require_stable(*self.scopes[ident])
            run=self.inner.get(ident)
            self.require_stable(*self.scopes[ident])
            return run


def closed(catalog):
    if (getattr(catalog,'freeze',{}).get('acceptance') is not True or
            not (catalog.state/'assessment.json').is_file()):
        return catalog
    from p2_product.catalog import RECORD_FILES, ERRORS
    view=FinalCatalog(catalog,(*RECORD_FILES,'audit.json','permits.json'))
    try:
        if view.prepare():
            return view
    except ERRORS:
        pass
    # The standard reader retains all of its partial, missing or invalid evidence explanations.
    return catalog
