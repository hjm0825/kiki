"""Read-only Q22.12 / Q22.13 evidence from the current engineering recording.

Read the world, planner input, LD, LP, C1 and measured motion separately.
The front vehicle's programmed cause never supplies a planner observation.
"""
import json
import math
from pathlib import Path
import re
import threading
import weakref

from .contract import ensure, number, token

_STEP=50
_SCOPE={2224:('Q22.12',90000,'S-Q28-R1'),2251:('Q22.13',120000,'P2-Q28-R1')}
_NAMES=('lead_mps','ego_mps','clearance_m','ego_x_m','lead_x_m','target_mps',
        'requested_throttle','requested_brake','applied_source_ms','applied_throttle',
        'applied_brake','travel_m','accepted','c1_stopped','holding','left','right',
        'overtake','inside','granted','stop_s','sent','signal','reply','elapsed_ms',
        'review','cause','intent','progress','lp_first_mps','station_m','ld_visit','request')
_FLAGS=frozenset(('accepted','c1_stopped','holding','left','right','overtake','inside','granted',
                  'sent','signal','reply','review'))
_TEXT=frozenset(('cause','intent','progress','request'))


def _bound(case):
    if not isinstance(case,dict):
        return False
    slot,rep=case.get('slot'),case.get('rep')
    return (type(slot) is int and type(rep) is int and 1<=rep<=3
            and _SCOPE.get(slot-rep+1)==(case.get('clause'),case.get('timeout_ms'),case.get('source'))
            and case.get('category')=='S04' and case.get('layer')=='核心'
            and case.get('supported') is True and case.get('step_ms')==_STEP
            and not case.get('supplement') and not case.get('module_profile'))


def eligible(case,row):
    return (isinstance(row,dict) and _bound(case)
            and row.get('complete') is True and row.get('recomputed') is True
            and row.get('passed') is False
            and not any(row.get(k) for k in ('scope_issue','condition_issue','receipt_issue'))
            and all(type(row.get(k)) is type(case.get(j)) and row.get(k) is not None and row[k]==case[j] for k,j in
                    (('slot','slot'),('repeat','rep'),('case_id','case_id'),('condition_hash','cid'))))


def _diagnostics(lp,leader):
    """Use the actual LP turn and target, even on the first stationary tick."""
    diag=lp.get('diagnostics') or ()
    causes=[s for s in diag if s.startswith('lead_stop:')]
    times=[s for s in diag if s.startswith('standstill_ms:')]
    reviews=[s for s in diag if s.startswith('wait_reason_unverified:')]
    if not (causes or times or reviews):
        return None,False,None
    ensure(leader is not None and len(causes)==len(times)==1,'停因、计时或前车身份不唯一')
    reason=re.fullmatch(r'lead_stop:([0-9]+):([a-z_]+)',causes[0])
    clock=re.fullmatch(r'standstill_ms:([0-9]+)/5000',times[0])
    ensure(reason and clock and reason[1]==str(leader['id']),'前车停因或计时来源不符')
    elapsed=int(clock[1])
    ensure(leader['speed']==0 and elapsed%_STEP==0 and
           reviews==(['wait_reason_unverified:'+reason[1]] if elapsed>=5000 else []),
           '停因复核、实测零速或前车身份不符')
    return elapsed,bool(reviews),reason[2]


def _sample(f,previous):
    node=f['p2']
    d=node['decision']
    product=d.get('product') or {}
    scene=node['input']['scene']
    ld=product.get('ld') or {}
    lp=product.get('lp') or {}
    trajectory=d.get('trajectory') or {}
    points=trajectory.get('points') or []
    control=node['control']
    receipt=control['receipt']
    applied=f['control']
    origin=applied.get('source_ms')
    observed=bool(previous) and applied.get('accepted') is True and origin is not None
    if observed:
        ensure(type(origin) is int and origin==previous['sim_ms']==f['sim_ms']-_STEP,
               '施加源时刻与前一拍不符')
    travel=math.hypot(f['x']-previous['x'],f['y']-previous['y']) if previous else None
    lead=f['objects'][0] if len(f['objects'])==1 else None
    visits=[v for v in ld.get('visits',()) if v['zone']=='A' and v['inside'] is True]
    ensure(len(visits)<=1,'同一时刻存在多个 A 区有效访问')
    v=visits[0] if visits else {}
    world=f['world']['permits']
    elapsed,review,cause=_diagnostics(lp,lead)
    values=[lead['speed'] if lead else None,f['speed'],f.get('clearance'),f['x'],lead['x'] if lead else None,
            control.get('target_speed') if points else None,control.get('throttle'),control.get('brake'),
            origin if observed else None,applied.get('throttle') if observed else None,
            applied.get('brake') if observed else None,travel,receipt['accepted'],receipt['stopped'],
            trajectory.get('behavior')=='stop',ld.get('left'),ld.get('right'),ld.get('overtake'),
            v.get('inside'),v.get('granted'),(d.get('constraints') or {}).get('stop_before_s'),
            bool(world['sends']),bool(scene['signals']),bool(world['replies']),elapsed,review,cause,
            lp.get('intent'),(product.get('feedback') or {}).get('progress'),
            points[0]['speed'] if points else None,ld.get('station'),v.get('visit'),v.get('request')]
    for name,value in zip(_NAMES,values,strict=True):
        if value is None:
            continue
        valid=(type(value) is bool if name in _FLAGS else
               type(value) is str and 0<len(value)<=200 if name in _TEXT else number(value))
        ensure(valid,'停因或路权实录含无效字段 '+name)
    return values


def _measured(rows,proof):
    samples=[]
    previous=None
    for i,f in enumerate(rows):
        ensure(type(f['sim_ms']) is int and f['sim_ms']==i*_STEP,'原帧时刻不连续')
        samples.append(_sample(f,previous))
        previous=f
    if proof is not None:
        ensure(proof['kind']=='queue' and proof['applied_pairs']==len(rows)-1
               and proof['cause_input'] is False,'停因或路权核验与原始帧不一致')
        for field,event in (('sent','sent_ms'),('signal','accepted_ms'),('reply','reply_ms')):
            times=[i*_STEP for i,sample in enumerate(samples) if sample[_NAMES.index(field)]]
            ensure(times==([proof['permit'][event]] if proof['permit'] else []),'许可原始时刻与专项核验不符')
    return samples


_BUSY=threading.Lock()
_LAST=weakref.WeakKeyDictionary()


def _review(catalog,ident):
    from .follow_review import _closed_engineering
    from p2_product.catalog import digest, hash_file, read
    from p2_product.assessment import evaluate_function
    from p2_product.scenarios import STEP
    from p2_product.follow_route import verify_route
    from p2_product.queue_window import bind, verify_road

    with _closed_engineering(catalog,ident) as data:
        assessment,case,run,meta,archive=data
        end,size=assessment['last_ms'],assessment['frames']
        ensure(_bound(case) and STEP==_STEP and type(end) is type(size) is int
               and 0<end<=case['timeout_ms'] and (size-1)*STEP==end,
               '非指定工况或档案时序不完整')
        ensure(assessment['verdict'] and assessment['passed'] is False,
               '非工程诊断实录或未取得原判')
        bind(case,run.manifest['p2_context'])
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
            verify_road(case,reply['route'])
            verify_route(reply,frames,run.manifest['p2_context'])
        samples=_measured(frames,proof)
        mode=bool(proof and ack['ok'] is True and not ack['issues']
            and ack['accepted_frames']==ack['native_frames']==size and ack['unconfirmed_frames']==0
            and ack['applied_pairs']==size-1 and ack['tracking_frames']==proof['tracker_frames'])
        view=dict(scope='engineering_queue_only',run_id=ident,ego=meta['ego'],clause=case['clause'],
                  slot=case['slot'],case_id=case['case_id'],repeat=case['rep'],condition_hash=case['cid'],
                  build=meta['build'],complete=True,acceptance=False,passed=False,
                  verdict=assessment['verdict'],reason=assessment['reason'],outcome=run.outcome,
                  step_ms=STEP,last_ms=end,expected_ms=case['timeout_ms'],audit=ack,reviewed=mode,
                  window=proof,names=list(_NAMES),samples=samples,at_ms=assessment['focus_ms'],
                  proof=dict(freeze=catalog.inner.header_hash,dispatch=catalog.report['dispatch_sha256'],
                             case=case['case_sha256'],campaign=catalog.state.name,archive=archive,
                             permit=assessment['permit_sha256'],
                             reviewer=catalog.evaluator['queue_window.py'],
                             actors=catalog.evaluator['queue_actors.py'],
                             permission=catalog.evaluator['queue_permit.py'],
                             route=catalog.evaluator['follow_route.py'],
                             report=catalog.evaluator['queue_report.py'],
                             presentation=hash_file(Path(__file__))))
        packed=json.dumps(view,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    _LAST[catalog]=(key,packed)
    return view


def read_queue(catalog,ident):
    ensure(token(ident),'需要唯一实录编号')
    ensure(_BUSY.acquire(blocking=False),'停因与路权核验正在读取原件')
    try:
        return _review(catalog,ident)
    except BlockingIOError as exc:
        raise ValueError('采样或写入期间不开放停因与路权核验') from exc
    except (OSError,AttributeError,KeyError,IndexError,ImportError,TypeError,ArithmeticError) as exc:
        raise ValueError('停因、路权、轨迹或控制回执缺证') from exc
    finally:
        _BUSY.release()
