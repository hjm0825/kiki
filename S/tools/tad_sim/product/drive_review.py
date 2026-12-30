"""Independent recorded views of traction loss, road rights, and measured clearance.

This view accepts only closed engineering archives. It never reconstructs
onboard knowledge from scenario timing, physical truth or the final verdict.
"""
import json
import math
from pathlib import Path
import re
import threading
import weakref

from .contract import ensure, number, token

_STEP=50
_LEAD=(3<<30)+22
_SIDE=_LEAD+2
_NAMES=('lead_mps','ego_mps','side_mps','clearance_m','swept_m','ego_x_m','lead_x_m','side_x_m',
        'target_mps','requested_throttle','requested_brake','applied_source_ms','applied_throttle',
        'applied_brake','travel_m','accepted','c1_stopped','holding','left','right','overtake',
        'contact','offer','receipt','mapped','cause','intent','progress','lp_first_mps','station_m',
        'block','selected_left','observed_side','side_gap_m','side_slot_m','section_blocked',
        'acceleration','lead_gap_m','elapsed_ms','ld_visit','lp_target')
_FLAGS={'accepted','c1_stopped','holding','left','right','overtake','contact','offer','mapped',
        'selected_left','observed_side','section_blocked'}
_TEXT={'receipt','cause','intent','progress','block','lp_target'}


def _bound(case):
    if type(case) is not dict or case.get('clause')!='Q22.14':
        return False
    from p2_product.drive_channel import bound
    try:
        return (case.get('category')=='S04' and case.get('layer')=='核心'
                and case.get('supported') is True and case.get('step_ms')==_STEP
                and case.get('timeout_ms')==90000 and bound(case))
    except (ValueError,TypeError,KeyError):
        return False


def eligible(case,row):
    return (isinstance(row,dict) and _bound(case)
            and row.get('complete') is True and row.get('recomputed') is True
            and row.get('passed') is False
            and not any(row.get(k) for k in ('scope_issue','condition_issue','receipt_issue'))
            and all(type(row.get(k)) is type(case.get(j)) and row.get(k) is not None and row[k]==case[j] for k,j in
                    (('slot','slot'),('repeat','rep'),('case_id','case_id'),('condition_hash','cid'))))


def _sample(f,previous,geo):
    from p2_product.drive_window import applied_pair
    from p2_product.scenarios import digest
    t=f['sim_ms']
    node=f['p2']
    d=node['decision']
    packet=node['input']
    p=d.get('product') or {}
    ld=p.get('ld') or {}
    lp=p.get('lp') or {}
    tr=d.get('trajectory') or {}
    pts=tr.get('points') or []
    ctl=node['control']
    received=ctl['receipt']
    applied=f['control']
    used=previous is not None and applied_pair(previous,f)
    if previous is not None and applied.get('accepted') is True:
        ensure(used,'实际施加与前拍命令不相符')
    travel=math.hypot(f['x']-previous['x'],f['y']-previous['y']) if previous else None
    ensure(geo['sim_ms']==t and geo['ego_x_m']==f['x'] and geo['ego_mps']==f['speed'],
           '当前帧与独立轮廓核验不符')
    actor=f.get('actor_drive') or {}
    reading=actor.get('reading') or {}
    ack=p.get('actor_drive') or {}
    offer=packet['scene'].get('actor_drive')
    if reading:
        ensure(reading['actor_id']==_LEAD and reading['source_ms']==t and
               reading['token']==node['context']['task'] and reading['epoch']==node['context']['epoch'],
               '牵引采样目标、时刻或实例错误')
    if offer is not None:
        ensure(offer['source_ms']==t and offer['actor_id']==_LEAD and offer['expires_ms']==t+_STEP
               and offer['connected'] is reading.get('connected'),'牵引投影与本次触点不符')
    if ack:
        ensure(ack['at_ms']==t and type(ack['mapped']) is bool and
               ack['mapped'] is (ack['state']=='open'),'原生实收时刻或状态不符')
        if ack['state'] not in ('rejected','absent'):
            ensure(offer is not None and ack['target']==str(_LEAD)
                   and digest(ack['source'])==digest(offer),'原生接收的目标或内容与本次发送不符')
    diag=lp.get('diagnostics') or []
    def one(prefix,pattern):
        hits=[s for s in diag if s.startswith(prefix)]
        matches=[re.fullmatch(pattern,s) for s in hits]
        ensure(len(hits)<=1 and all(matches),'LP 诊断记录冲突')
        return matches[0][1] if matches else None
    cause=one('lead_stop:'+str(_LEAD)+':',rf'lead_stop:{_LEAD}:([a-z_]+)')
    elapsed=one('standstill_ms:',r'standstill_ms:([0-9]+)/5000')
    block=one('disabled_blocked:',rf'disabled_blocked:{_LEAD}:(.+)')
    target=lp.get('target') or None
    if cause=='disabled':
        ensure(target==str(_LEAD) and ack.get('mapped') is True,'LP 故障判断缺同一目标的原生映射')
    scores=lp.get('scores') or []
    left=any(s['side']==1 and s['selected'] is True for s in scores) if scores else None
    if block:
        ensure(scores and scores[0]['rejection']==block and scores[0]['selected'] is False,
               '原生首项拒因与候选评分不一致')
    visits=[v for v in ld.get('visits',()) if v['zone']=='no_borrow' and v['inside'] is True]
    ensure(len(visits)<=1,'同一拍有多个活动禁借区访问')
    seen=[o for o in packet['observations']['objects'] if o['id']==str(_SIDE)]
    ensure(len(seen)<=1,'侧车观测不唯一')
    values=[geo['lead_mps'],f['speed'],geo['side_mps'],f['clearance'],f['swept_clearance_lower_m'],
            f['x'],geo['lead_x_m'],geo['side_x_m'],ctl.get('target_speed') if pts else None,
            ctl.get('throttle'),ctl.get('brake'),applied['source_ms'] if used else None,
            applied['throttle'] if used else None,applied['brake'] if used else None,travel,
            received['accepted'],received['stopped'],tr.get('behavior')=='stop',ld.get('left'),
            ld.get('right'),ld.get('overtake'),reading.get('connected'),
            offer['connected'] if offer is not None else None,ack.get('state'),ack.get('mapped'),
            cause,lp.get('intent'),(p.get('feedback') or {}).get('progress'),
            pts[0]['speed'] if pts else None,ld.get('station'),block,left,
            bool(seen) if geo['side_mps'] is not None else None,geo['side_rear_minus_lead_front_m'],
            geo['longitudinal_slot_excess_m'],geo['section_blocked'],f['acceleration'],
            geo['lead_rear_x_m']-geo['ego_front_x_m'],int(elapsed) if elapsed is not None else None,
            visits[0]['visit'] if visits else None,target]
    for k,v in zip(_NAMES,values,strict=True):
        if v is None:
            continue
        valid=(type(v) is bool if k in _FLAGS else
               type(v) is str and 0<len(v)<=240 if k in _TEXT else number(v))
        ensure(valid,'故障实录字段无效 '+k)
    return values


def _measured(case,frames,proof):
    from p2_product.drive_clearance import audit
    from p2_product.scenarios import digest
    data=audit(case,frames,include_samples=True,inspect_prefix=True)
    names=data.pop('names')
    rows=data.pop('samples')
    ensure(len(rows)==len(frames)==data['checked_frames'],'原件不足以逐帧复核实际轮廓')
    if proof is not None:
        ensure(proof['kind']=='drive' and proof['applied_pairs']==len(rows)-1 and
               digest(proof['geometry'])==digest(data),'独立轮廓或施加拍数和原判不符')
    return [_sample(f,frames[i-1] if i else None,dict(zip(names,row,strict=True)))
            for i,(f,row) in enumerate(zip(frames,rows,strict=True))]


_BUSY=threading.Lock()
_LAST=weakref.WeakKeyDictionary()


def _review(catalog,ident):
    from .follow_review import _closed_engineering
    from p2_product.catalog import digest, hash_file, read
    from p2_product.assessment import evaluate_function
    from p2_product.scenarios import STEP
    from p2_product.drive_window import verify_route

    with _closed_engineering(catalog,ident) as data:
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
        samples=_measured(case,frames,proof)
        mode=bool(proof and ack['ok'] is True and not ack['issues']
            and ack['accepted_frames']==ack['native_frames']==size and ack['unconfirmed_frames']==0
            and ack['applied_pairs']==size-1 and ack['tracking_frames']==proof['tracker_frames'])
        view=dict(scope='engineering_drive_only',run_id=ident,ego=meta['ego'],clause=case['clause'],
                  slot=case['slot'],case_id=case['case_id'],repeat=case['rep'],condition_hash=case['cid'],
                  build=meta['build'],complete=True,acceptance=False,passed=False,
                  verdict=assessment['verdict'],reason=assessment['reason'],outcome=run.outcome,
                  step_ms=STEP,last_ms=end,expected_ms=case['timeout_ms'],audit=ack,reviewed=mode,
                  window=proof,stationary=assessment['obligations']['events'].get('stationary'),names=list(_NAMES),samples=samples,at_ms=assessment['focus_ms'],
                  proof=dict(freeze=catalog.inner.header_hash,dispatch=catalog.report['dispatch_sha256'],
                             case=case['case_sha256'],campaign=catalog.state.name,archive=archive,
                             permit=assessment['permit_sha256'],
                             reviewer=catalog.evaluator['drive_window.py'],
                             actors=catalog.evaluator['queue_actors.py'],
                             contact=catalog.evaluator['drive_evidence.py'],
                             geometry=catalog.evaluator['drive_clearance.py'],
                             projection=catalog.evaluator['drive_projection.py'],
                             route=catalog.evaluator['follow_route.py'],
                             report=catalog.evaluator['drive_report.py'],
                             presentation=hash_file(Path(__file__))))
        packed=json.dumps(view,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    _LAST[catalog]=(key,packed)
    return view


def read_drive(catalog,ident):
    ensure(token(ident),'需要唯一实录编号')
    ensure(_BUSY.acquire(blocking=False),'故障占道核验正在读取原件')
    try:
        return _review(catalog,ident)
    except BlockingIOError as exc:
        raise ValueError('采样或写入期间不开放故障占道核验') from exc
    except (OSError,AttributeError,KeyError,IndexError,ImportError,TypeError,ArithmeticError) as exc:
        raise ValueError('故障、路权、轨迹或控制回执缺证') from exc
    finally:
        _BUSY.release()
