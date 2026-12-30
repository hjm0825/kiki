"""Read-only Q22.15 diagnosis. Keep a measured waiting interval separate from a restart."""
import json
import math
from pathlib import Path
import re
import threading
import weakref

from .contract import ensure, number, token

_STEP=50
_LEAD=(3<<30)+1
_NAMES=('lead_mps','ego_mps','clearance_m','swept_m','ego_x_m','lead_x_m','target_mps',
        'requested_throttle','requested_brake','applied_source_ms','applied_throttle','applied_brake',
        'travel_m','accepted','c1_stopped','holding','left','right','overtake','cause','intent','progress',
        'lp_first_mps','station_m','block','selected_left','acceleration','elapsed_ms','lp_target',
        'line_m','head_tail_m','head_head_m','tail_head_m')
_FLAGS={'accepted','c1_stopped','holding','left','right','overtake','selected_left'}
_TEXT={'cause','intent','progress','block','lp_target'}
_PROJECTIONS=('车身首次跨越分界线','主车头与前车尾平齐','两车头平齐','主车尾与前车头平齐且尚未回归')


def _bound(case):
    if type(case) is not dict or case.get('clause')!='Q22.15':
        return False
    from p2_product.restart_bound import bound
    try:
        return (bound(case) and case.get('supported') is True and case['step_ms']==_STEP
                and case['timeout_ms']==90000 and case['layer'] in ('核心','扩展'))
    except (ValueError,TypeError,KeyError):
        return False


def eligible(case,row):
    return (isinstance(row,dict) and _bound(case)
            and row.get('complete') is True and row.get('recomputed') is True
            and row.get('passed') is False and row.get('layer')==case['layer']
            and not any(row.get(k) for k in ('scope_issue','condition_issue','receipt_issue'))
            and all(type(row.get(k)) is type(case.get(j)) and row.get(k) is not None and row[k]==case[j] for k,j in
                    (('slot','slot'),('repeat','rep'),('case_id','case_id'),('condition_hash','cid'))))


def _sample(f,previous):
    from p2_product.drive_window import applied_pair
    from p2_product.scenarios import digest
    t=f['sim_ms']
    node=f['p2']
    d=node['decision']
    p=d.get('product') or {}
    ld,lp=p.get('ld') or {},p.get('lp') or {}
    tr=d.get('trajectory') or {}
    pts=tr.get('points') or []
    ctl=node['control']
    received=ctl['receipt']
    applied=f['control']
    used=previous is not None and applied_pair(previous,f)
    if previous is not None and applied.get('accepted') is True:
        ensure(used,'实际施加与前拍命令不相符')
    travel=math.hypot(f['x']-previous['x'],f['y']-previous['y']) if previous else None
    lead,=f['objects']
    w=f['world']
    ensure(lead['id']==_LEAD and lead['source_ms']==w['ms']==t and lead['kind']=='vehicle'
           and w['token']==node['context']['task'] and w['epoch']==node['context']['epoch']
           and digest(w['entities'])==digest([lead]),'目标、时刻或运行实例不匹配')
    projections=w['s04']['projected']
    diag=lp.get('diagnostics') or []
    def one(prefix,pattern):
        hits=[s for s in diag if s.startswith(prefix)]
        matches=[re.fullmatch(pattern,s) for s in hits]
        ensure(len(hits)<=1 and all(matches),'LP 诊断记录冲突')
        return matches[0][1] if matches else None
    cause=one('lead_stop:',rf'lead_stop:{_LEAD}:([a-z_]+)')
    elapsed=one('standstill_ms:',r'standstill_ms:([0-9]+)/5000')
    block=one('wait_reason_unverified:',rf'(wait_reason_unverified):{_LEAD}')
    scores=lp.get('scores') or []
    left=any(s['side']==1 and s['selected'] is True for s in scores) if scores else None
    values=[lead['speed'],f['speed'],f['clearance'],f['swept_clearance_lower_m'],f['x'],lead['x'],
            ctl.get('target_speed') if pts else None,ctl.get('throttle'),ctl.get('brake'),
            applied['source_ms'] if used else None,applied['throttle'] if used else None,
            applied['brake'] if used else None,travel,received['accepted'],received['stopped'],
            tr.get('behavior')=='stop',ld.get('left'),ld.get('right'),ld.get('overtake'),
            cause,lp.get('intent'),(p.get('feedback') or {}).get('progress'),
            pts[0]['speed'] if pts else None,ld.get('station'),block,left,f['acceleration'],
            int(elapsed) if elapsed is not None else None,lp.get('target') or None,
            *(projections[k] for k in _PROJECTIONS)]
    for k,v in zip(_NAMES,values,strict=True):
        if v is None:
            continue
        valid=(type(v) is bool if k in _FLAGS else
               type(v) is str and 0<len(v)<=240 if k in _TEXT else number(v))
        ensure(valid,'前车起步实录字段无效 '+k)
    return values


_BUSY=threading.Lock()
_LAST=weakref.WeakKeyDictionary()


def _review(catalog,ident):
    from .follow_review import _closed_engineering
    from p2_product.catalog import digest, hash_file, read
    from p2_product.assessment import evaluate_function
    from p2_product.scenarios import STEP
    from p2_product.restart_rights import verify_route

    with _closed_engineering(catalog,ident,restart=True) as data:
        assessment,case,run,meta,archive=data
        end,size=assessment['last_ms'],assessment['frames']
        ensure(_bound(case) and STEP==_STEP and type(end) is type(size) is int
               and 0<end<=case['timeout_ms'] and (size-1)*STEP==end,
               '非指定工况或档案时序不完整')
        ensure(assessment['verdict'] and assessment['passed'] is False,
               '非工程诊断实录或未取得原判')
        # Even a cache hit requires the original locks, signatures and current
        # evaluator to be checked. A caller may mutate the returned object.
        key=(ident,digest(assessment),digest(meta),digest(catalog.evaluator),digest(archive),
             hash_file(Path(__file__)),hash_file(Path(__file__).with_name('follow_review.py')))
        if catalog in _LAST and _LAST[catalog][0]==key:
            return json.loads(_LAST[catalog][1])
        ack=assessment['audit']
        proof=(assessment['obligations'].get('events') or {}).get('timed_follow')
        frames=list(run.frames())
        ensure(len(frames)==size and ack['checked_frames']==size
               and all(f['p2']['context']==run.manifest['p2_context'] and f['p2']['case_id']==case['case_id'] for f in frames),
               '主车上下文、帧数或回执不符')
        if proof is not None:
            ensure(end==case['timeout_ms'] and size==proof['frames'] and proof['observed_ms']==end,
                   '观察窗与时间轴不匹配')
            replay=evaluate_function(case,frames,read(run.path/'trigger.json'),run.outcome,
                                     read(run.path/'permits.json'),strict=True)
            ensure(digest(replay)==digest(assessment['obligations']), '逐帧路权证据与原判不符')
            reply=read(run.path/'route.json')['reply']
            verify_route(case,reply,frames,run.manifest['p2_context'])
        samples=[_sample(f,frames[i-1] if i else None) for i,f in enumerate(frames)]
        mode=bool(proof and ack['ok'] is True and not ack['issues']
            and ack['accepted_frames']==ack['native_frames']==size and ack['unconfirmed_frames']==0
            and ack['applied_pairs']==size-1 and ack['tracking_frames']==proof['tracker_frames'])
        view=dict(scope='engineering_restart_only',run_id=ident,ego=meta['ego'],clause=case['clause'],
                  slot=case['slot'],case_id=case['case_id'],repeat=case['rep'],condition_hash=case['cid'],
                  build=meta['build'],complete=True,acceptance=False,passed=False,
                  verdict=assessment['verdict'],reason=assessment['reason'],outcome=run.outcome,
                  step_ms=STEP,last_ms=end,expected_ms=case['timeout_ms'],audit=ack,reviewed=mode,
                  window=proof,stationary=assessment['obligations']['events'].get('stationary'),names=list(_NAMES),samples=samples,at_ms=assessment['focus_ms'],
                  proof=dict(freeze=catalog.inner.header_hash,dispatch=catalog.report['dispatch_sha256'],
                             case=case['case_sha256'],campaign=catalog.state.name,archive=archive,
                             permit=assessment['permit_sha256'],
                             reviewer=catalog.evaluator['restart_window.py'],
                             rights=catalog.evaluator['restart_rights.py'],
                             bound=catalog.evaluator['restart_bound.py'],
                             projection=catalog.evaluator['restart_projection.py'],
                             report=catalog.evaluator['restart_report.py'],
                             response=catalog.evaluator['restart_response.py'],
                             presentation=hash_file(Path(__file__))))
        packed=json.dumps(view,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    _LAST[catalog]=(key,packed)
    return view


def read_restart(catalog,ident):
    ensure(token(ident),'需要唯一实录编号')
    ensure(_BUSY.acquire(blocking=False),'前车起步核验正在读取原件')
    try:
        return _review(catalog,ident)
    except BlockingIOError as exc:
        raise ValueError('采样或写入期间不开放前车起步核验') from exc
    except (OSError,AttributeError,KeyError,IndexError,ImportError,TypeError,ArithmeticError) as exc:
        raise ValueError('前车、路权、轨迹或控制回执缺证') from exc
    finally:
        _BUSY.release()
