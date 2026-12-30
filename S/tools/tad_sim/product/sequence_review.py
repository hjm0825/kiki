"""Engineering-only Q22 curve and stop/restart evidence on closed S recordings.

LP observations, projected controller target, command and applied motion
remain separate. Never invent a missing next tick or a restart delay.
"""
import math
import json
import weakref
from .contract import ensure, number, token
from pathlib import Path
import threading

_STEP=50
_SCOPE={2020:('Q22.7',150000),2092:('Q22.9',90000),2119:('Q22.9',90000),
        2149:('Q22.10',90000),2194:('Q22.11',180000)}
_NAMES=('lead_mps','ego_mps','clearance_m','longitudinal_m','accel_mps2',
        'ld_mps','original_mps','limited_mps','behavior_mps','terminal_s_m',
        'lp_first_mps','lp_peak_mps','lp_last_mps','target_mps',
        'requested_throttle','requested_brake','applied_source_ms',
        'applied_throttle','applied_brake','travel_m','holding','c1_stopped',
        'feedback_stopped','accepted','tracker','lead_zero_elapsed_ms','c1_stationary_ms',
        'projected_lead_mps','available_m','headway_s','guard_mps','path_m','approach_mps')


def _bound(case):
    if not isinstance(case,dict):
        return False
    slot,rep=case.get('slot'),case.get('rep')
    return (type(slot) is int and type(rep) is int and 1<=rep<=3
            and _SCOPE.get(slot-rep+1)==(case.get('clause'),case.get('timeout_ms'))
            and case.get('category')=='S04' and case.get('layer')=='核心'
            and case.get('supported') is True and case.get('source')=='S-Q28-R1'
            and case.get('step_ms')==_STEP and not case.get('supplement') and not case.get('module_profile'))

def eligible(case,row):
    return (isinstance(row,dict) and _bound(case)
            and row.get('complete') is True and row.get('recomputed') is True
            and row.get('passed') is False
            and not any(row.get(k) for k in ('scope_issue','condition_issue','receipt_issue'))
            and all(type(row.get(k)) is type(case.get(j)) and row.get(k) is not None and row[k]==case[j] for k,j in
                    (('slot','slot'), ('repeat','rep'), ('case_id','case_id'), ('condition_hash','cid'))))


def _motion(f,previous,longitudinal):
    node=f['p2']
    product=node['decision'].get('product') or {}
    applied=f['control']
    lp=product.get('lp') or {}
    limits=lp.get('headway') or []
    hw=limits[0] if len(limits)==1 else {}
    points=(node['decision'].get('trajectory') or {}).get('points') or []
    c=node['control']
    diag=c.get('diagnostics') or {}
    speeds=[p['speed'] for p in points]
    term=lp.get('terminal_s')
    room=term-lp['station'] if number(term) and number(lp.get('station')) else None
    travel=math.hypot(f['x']-previous['x'],f['y']-previous['y']) if previous else None
    origin=applied.get('source_ms')
    observed=applied.get('accepted') is True and origin is not None
    speed=f['objects'][0].get('speed') if len(f['objects'])==1 else None
    values=[speed,f['speed'],f.get('clearance'),longitudinal,
            f.get('acceleration'),(product.get('ld') or {}).get('speed_limit') if f['sim_ms'] else None,
            hw.get('original_mps'),hw.get('limited_mps'),lp.get('behavior_cap_mps') if hw else None,
            room if hw else None,speeds[0] if speeds else None,max(speeds) if speeds else None,
            speeds[-1] if speeds else None,c.get('target_speed') if speeds else None,
            c.get('throttle'),c.get('brake'),origin if observed else None,
            applied.get('throttle') if observed else None,applied.get('brake') if observed else None,travel,
            (node['decision'].get('trajectory') or {}).get('behavior')=='stop',
            (c.get('receipt') or {}).get('stopped'),(product.get('feedback') or {}).get('stopped'),
            (c.get('receipt') or {}).get('accepted'),diag.get('tracker_executed'),None,
            diag.get('stationary_ms')]+_speed_layers(product,points,lp,hw)
    ensure(len(values)==len(_NAMES) and all(v is None or type(v) is bool or number(v) for v in values),
           '跟车时刻含无效数值')
    return values


def _speed_layers(product,points,lp,limit):
    ld=product.get('ld') or {}
    guard=product.get('guard') or {}
    # Reconstruct the first-point approach ceiling for FOLLOW only.
    # The extra 10 cm hold anchor is neither travel nor a permitted restart.
    length=None
    approach=None
    if points and lp.get('state')==3 and lp.get('intent')=='FOLLOW':
        length=sum(math.hypot(b['pose']['x']-a['pose']['x'],b['pose']['y']-a['pose']['y'])
                   for a,b in zip(points,points[1:]))
        approach=max(.01,.6*(length-.05))
    return [limit.get('lead_mps'),limit.get('available_m'),ld.get('headway_s') if limit else None,
            guard.get('cap') if limit else None,length,approach]


def _measured(case,rows,proof):
    geom=None
    if case['clause']=='Q22.7':
        from p2_product.curve_geometry import bind
        geom=bind(case)
    result=[]
    last=None
    still=None
    for i,f in enumerate(rows):
        ms=f['sim_ms']
        ensure(type(ms) is int and ms==i*_STEP and f['p2']['case_id']==case['case_id'],
               '实录时刻或条件不符')
        y=None
        if len(f.get('objects') or [])==1:
            if geom:
                y=geom(f,ms)['longitudinal_m']
            else:
                from p2_product.traffic_window import _gap
                y=_gap(f,f['objects'][0])
        v=_motion(f,last,y)
        if v[0]==0:
            still=ms if still is None else still
            v[25]=ms-still
        else:
            still=None
        if proof and i:
            ensure(v[16]==ms-_STEP and v[17:19]==result[-1][14:16] and v[23] is True,
                   '前拍请求与本拍实际施加不一致')
        result.append(v)
        last=f
    return result


def _increments(rows,proof):
    """The first stronger applied brake is reported separately from a new onset."""
    measures=[]
    for cycle in (proof or {}).get('cycles',[]):
        start=cycle['brake_ms']//_STEP
        end=cycle['stop_ms']//_STEP
        found=None
        for i in range(start,end):
            old,f,after=rows[i-1:i+2]
            a,c=old['p2']['control'],f['p2']['control']
            r=c['receipt']
            applied=after['control']
            if (f['objects'][0]['speed']<old['objects'][0]['speed']
                    and c['target_speed']<a['target_speed'] and c['brake']>a['brake']
                    and c['throttle']==0 and c['brake']>0 and r['accepted'] is True
                    and applied['source_ms']==f['sim_ms'] and applied['accepted'] is True
                    and applied['brake']==c['brake'] and applied['throttle']==0
                    and after['acceleration']<min(0.,f['acceleration']) and after['speed']<f['speed']):
                found=dict(command_ms=f['sim_ms'],applied_ms=after['sim_ms'],
                           brake_before=a['brake'],brake=c['brake'],accel_before=f['acceleration'],
                           accel_after=after['acceleration'],sequence=r['header']['sequence'])
                break
        measures.append(found)
    return measures


_BUSY=threading.Lock()
_LAST=weakref.WeakKeyDictionary()


def _review(catalog,ident):
    from .follow_review import _closed_engineering
    from p2_product.catalog import digest, hash_file, read
    from p2_product.assessment import evaluate_function
    from p2_product.scenarios import STEP
    from p2_product.follow_route import verify_route

    with _closed_engineering(catalog,ident) as data:
        assessment,case,run,meta,archive=data
        end=assessment['last_ms']
        size=assessment['frames']
        ensure(_bound(case) and STEP==_STEP and 0<end<=case['timeout_ms']
               and type(end) is type(size) is int and (size-1)*STEP==end,
               '非原始跟车工况或档案时序不完整')
        ensure(assessment['verdict'] and assessment['passed'] is False,
               '非诊断实录或未取得原判')
        # Recheck locks, file identities, hashes, evaluator and assessment
        # every time. Reuse only the last immutable trace for this Probe so a
        # second entry or jump does not decompress an entire recording again.
        key=(ident,digest(assessment),digest(meta),digest(catalog.evaluator),digest(archive),
             hash_file(Path(__file__)),hash_file(Path(__file__).with_name('follow_review.py')))
        if catalog in _LAST and _LAST[catalog][0]==key:
            return json.loads(_LAST[catalog][1])
        ack=assessment['audit']
        proof=((assessment['obligations'].get('events') or {}).get('timed_follow'))
        frames=list(run.frames())
        ensure(len(frames)==size and ack['checked_frames']==size
               and all(f['p2']['context']==run.manifest['p2_context'] and f['p2']['case_id']==case['case_id'] for f in frames),
               '主车上下文、帧数或回执不符')
        if proof is not None:
            ensure(end==case['timeout_ms'] and size==proof['frames'] and proof['observed_ms']==end,
                   '观察窗与时间轴不匹配')
            replay=evaluate_function(case,frames,read(run.path/'trigger.json'),run.outcome,
                                     read(run.path/'permits.json'),strict=True)
            ensure(digest(replay)==digest(assessment['obligations']), '逐拍跟车证据与原判不符')
            verify_route(read(run.path/'route.json')['reply'],frames,run.manifest['p2_context'])
        samples=_measured(case,frames,proof)
        mode=bool(proof and ack['ok'] is True and not ack['issues']
            and ack['accepted_frames']==ack['native_frames']==size and ack['unconfirmed_frames']==0
            and ack['applied_pairs']==size-1 and ack['tracking_frames']==proof['tracker_frames'])
        view=dict(scope='engineering_sequence_only',run_id=ident,ego=meta['ego'],clause=case['clause'],
                    slot=case['slot'],case_id=case['case_id'],repeat=case['rep'],condition_hash=case['cid'],
                    build=meta['build'],complete=True,acceptance=False,passed=False,
                    verdict=assessment['verdict'],reason=assessment['reason'],outcome=run.outcome,
                    step_ms=STEP,last_ms=end,expected_ms=case['timeout_ms'],audit=ack,reviewed=mode,
                    window=proof,names=list(_NAMES),samples=samples,at_ms=assessment['focus_ms'],
                    increments=_increments(frames,proof),
                    proof=dict(freeze=catalog.inner.header_hash,dispatch=catalog.report['dispatch_sha256'],
                               case=case['case_sha256'],campaign=catalog.state.name,archive=archive,
                               permit=assessment['permit_sha256'],
                               reviewer=catalog.evaluator['sequence_follow.py'],
                               route=catalog.evaluator['follow_route.py'],
                               report=catalog.evaluator['sequence_report.py'],
                               presentation=hash_file(Path(__file__))))
        packed=json.dumps(view,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    _LAST[catalog]=(key,packed)
    return view


def read_sequence(catalog,ident):
    ensure(token(ident),'需要唯一实录编号')
    ensure(_BUSY.acquire(blocking=False),'跟车核验正在读取原件')
    try:
        return _review(catalog,ident)
    except BlockingIOError as exc:
        raise ValueError('采样或写入期间不开放逐帧跟车核验') from exc
    except (OSError,AttributeError,KeyError,IndexError,ImportError,TypeError,ArithmeticError) as exc:
        raise ValueError('跟车原件、路线或控制回执缺证') from exc
    finally:
        _BUSY.release()

