"""4276 停派只读复算。观察原件独立于 SDK。反例和顺序对照均只在内存中进行。"""
from contextlib import closing
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
import json
import sqlite3

from audit_incident import (HERE,P,SOURCE,TOKEN,blocks,read,raw_inventory,lp,
                            require,digest_file,history,BUDGET,HEAD,events,digest,rejected,audit_lease)

TRACE=P/'lp-rejection.json'
FAIL='正式采集核验失败 · LP 新标识替换、复用或混代'
CODE=SOURCE/'S/tools/tad_sim/representative_lp_identity.py'
CODE_SHA='e2d8777197f9a8b670c5707d841e1c0f50ec4452aac45d5199264e89a904ddd6'
TRACE_SHA='7cca349ba28ced791cd745ea7ce172f9b62fe5f9c3b277d092bcb7e8314509fc'


def original_identity():
    require(digest_file(CODE)==CODE_SHA and digest_file(TRACE)==TRACE_SHA,'运行版本或失败观察变化')
    spec=spec_from_file_location('stopped4276_original',CODE)
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def endpoint_check(trace):
    model=original_identity()
    sample=trace['observations']
    base=trace['process']['sent']['before']
    old=trace['process']['sent']
    offline=trace['process']['offline']
    started=trace['process']['spawned']
    require(trace['version']==model.VERSION=='lp-dual-v2' and trace['scope']==old['scope']==TOKEN
            and trace['ms']==sample['ms']==38150 and trace['ms']-started['ms']==50
            and trace['stage']=='raw' and trace['phase']=='starting' and trace['exception']=='ValueError'
            and trace['reason']==FAIL and trace['prior'] is None and not trace['requested'] and not trace['accepted']
            and 'requested' not in sample and 'confirmed' not in sample and 'joint' not in sample
            and offline['pidfd_exit'] and offline['observer_domain']==sample['domain']==trace['domain']==30
            and old['old_pid']==offline['old_pid']==sample['old_pid']!=sample['new_pid']==started['new_pid']
            and offline['old_start']==old['old_start']<sample['new_start']==started['new_start'],
            '失败时刻、阶段或进程身份不符')
    raw=sample['raw']
    ids=lambda r:[x[2] for x in r]
    names=lambda r:[x[1] for x in r]
    require(set(raw)=={'primary','fresh'} and all(set(side)==set(model.TYPES) for side in raw.values())
            and all(len(e)==4 and e[3]==model.TYPES[key] for side in raw.values() for key in side for e in side[key])
            and all(len(q)==len(set(q)) for side in raw.values() for q in [
                [i for row in side.values() for i in ids(row)]]),'原始话题、类型或端点唯一性不符')
    for key in lp.OUTPUT:
        require(not raw['fresh'][key] and ids(raw['primary'][key])==base[key]
                and names(raw['primary'][key])==['local_path_planner'],'输出观察不符')
    primary,fresh=(raw[k][lp.INPUT] for k in ('primary','fresh'))
    require(len(primary)==4 and len(fresh)==3
            and sorted(names(primary))==['c1_control','local_decision_node','local_path_planner','tad_t100_runtime']
            and all(e[0]=='/' for e in primary)
            and {e[2] for e in primary if e[1]=='local_path_planner'}==set(base[lp.INPUT])
            and set(ids(fresh))==set(ids(primary))-set(base[lp.INPUT]),'输入订阅端数量、身份或旧代次不符')
    by_gid={r[2]:r for r in primary}
    unknown=[r for r in fresh if tuple(r[:2])==model.UNKNOWN]
    require(len(unknown)==2 and {by_gid[r[2]][1] for r in unknown}=={'c1_control','local_decision_node'}
            and all(by_gid[r[2]]==r for r in fresh if r not in unknown),'两路原始标识或已知同伴变化')
    # 同一原件，原顺序及反序均在冻结观察器中触发同一拒绝。
    error=rejected(FAIL,model.Identity(base).observe,deepcopy(raw))
    flipped=deepcopy(raw)
    flipped['fresh'][lp.INPUT].reverse()
    rejected(FAIL,model.Identity(base).observe,flipped)
    controls=[]
    for row in unknown:
        # 只留一个未知订阅端时，它会进入 LP 端点候选表，即使原观察已经显示它是另一订阅节点。
        reduced=deepcopy(raw)
        reduced['fresh'][lp.INPUT]=[r for r in fresh if r not in unknown or r==row]
        peer_conflict=rejected('同一标识被其他节点使用',model.Identity(base).observe,reduced)
        # 再从内存对照中移去另一观察端的同一订阅者，检查它到底进入了哪个状态。
        reduced['primary'][lp.INPUT]=[r for r in primary if r[2]!=row[2]]
        state=model.Identity(base)
        pending=state.observe(reduced)
        require(not pending['joint'] and pending['pending']==[['fresh',lp.INPUT,row[2]]]
                and state.published=={lp.INPUT:row[2]} and not state.requested,'单个未知订阅者未复现候选冲突')
        controls.append(dict(topic=lp.INPUT,kind=row[3],direction='subscription',gid=row[2],
                             primary=by_gid[row[2]][:2],fresh=row[:2],single_unknown_with_peer=peer_conflict,
                             became_candidate_in_isolation=True,
                             fresh_verified=False))
    resolved=deepcopy(raw)
    resolved['fresh'][lp.INPUT]=[by_gid[r[2]] for r in fresh]
    control=model.Identity(base).observe(resolved)
    require(not control['joint'] and not control['pending'] and not any(control['fresh'].values()),
            '非 LP 订阅者不能作为新代次')
    require(digest_file(TRACE)==TRACE_SHA and read(TRACE)==trace,'拒绝原件被修改')
    return dict(observed_unknown_subscriptions=controls,old_output_ids_only=True,
                no_fresh_output=True,original_refusal=error,live_later_identity=None,
                comparison_only=dict(reversed_same_refusal=True,isolated_unknown_candidates=2,
                    peer_names_only_no_lp=True,authentication=False),
                request=False,confirmed=False,recovery_authorized=False)


def inspect():
    a=read(HERE/'audit.json')
    trace=read(TRACE)
    require(a['raw_files']==raw_inventory() and a['committed_prefix']['rejection']==trace
            and (P/'history.db-wal').stat().st_size==0 and not (P/'history.db-journal').exists()
            and not a['allow_continue'] and history(BUDGET,True)[-1]['hash']==HEAD,'现场变化')
    rows=[]
    with closing(sqlite3.connect((P/'history.db').as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        for block,t in db.execute("SELECT id,t FROM blocks WHERE stream='diagnostics' AND t>=38100 ORDER BY id"):
            data,gaps=blocks.read(P,db,block,t)
            require(not gaps and set(data)=={'diagnostics'},'诊断块缺失')
            v=blocks.unpack(data)
            rows.append(dict(block=block,t=t,**v))
        require(not db.execute('SELECT 1 FROM frames WHERE t>=38150').fetchone(),'存在额外 SDK 帧')
    previous,failed=rows
    first,last=previous['packet'],failed['packet']
    error,=[m for m in last['moduleStatus'] if m['ec']]
    end=events(SOURCE)[-3]
    require(previous['t']==first['stepMessage']['timestamp']==38100 and first['ec']==0
            and failed['t']==last['stepMessage']['timestamp']==38150 and last['ec']==3000
            and last['stepMessage']['msgInfo']==[] and error['msg']==FAIL
            and error['name']=='P1_Planning' and error['ec']==3 and error['feedback']==''
            and any(TOKEN in m['feedback'] for m in last['moduleStatus'])
            and previous['monotonic_ns']<failed['monotonic_ns']<end['ns']
            and end['event']=='回读' and end['token']==TOKEN and end['audit']=='missing'
            and (P/'worker-error.log').read_text().strip().endswith('ValueError: '+FAIL)
            and not any(q in str(last) for q in ('endpoint_gid','_NODE_NAME_UNKNOWN_','_NODE_NAMESPACE_UNKNOWN_')),
            '诊断、报错或锁定结果不符')
    require(previous['monotonic_ns']<trace['wall_ns']<failed['monotonic_ns']
            and (P/'worker-error.log').read_text().strip().endswith(FAIL),'拒绝与正式流顺序错误')
    raw=[]
    with closing(sqlite3.connect((P/'history.db').as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        for t,ref in db.execute('SELECT t,block FROM frames ORDER BY t'):
            parts,missing=blocks.read(P,db,ref,t,{'motion','control','decision'})
            require(not missing,'已提交控制证据缺失')
            raw.append(blocks.unpack(parts))
    spans,stale=audit_lease.windows(raw,763)
    low=[]
    for r in reversed(raw):
        if abs(r['speed'])>.05:break
        low.append(r)
    require(not spans and not stale and len(low)==6 and low[-1]['sim_ms']==37850
            and low[0]['sim_ms']==38100 and all(r['control']['accepted'] and r['control']['brake']==1 for r in low)
            and not a['committed_prefix']['collisions'],'已提交控制轨迹不符')
    native=(P/'native-planning.log').read_text().splitlines()
    markers=[dict(line=i,record=s) for i,s in enumerate(native,1) if 'signal_handler(' in s or 'what()' in s or 'SIGABRT' in s]
    for proc,name,error in [(1942221,'[rclcpp]','could not create service'),(1941919,'[move_base-3]','Asked to publish result for goal')]:
        sig=next(m for m in markers if name in m['record'] and 'signal_handler(' in m['record'])
        issue=next(m for m in markers if error in m['record'])
        abort=next(m for m in markers if f'received by PID {proc} ' in m['record'] and 'SIGABRT' in m['record'])
        require(sig['line']<issue['line']<abort['line'],'本机进程信号及异常记录顺序变化')
    identity=endpoint_check(trace)
    require(a['raw_files']==raw_inventory(),'复核后原件变化')
    return dict(diagnostic_only=True,allow_continue=False,signed_off=False,source=SOURCE.name,
                token=TOKEN,slot=4276,terminal_diagnostics=rows,identity=identity,
                observation_ns_after_spawn=trace['wall_ns']-trace['process']['spawned']['wall_ns'],
                motion=dict(accepted_full_brake_last_six=True,low_start=37850,low_end=38100,
                            observed_ms=250,stop_confirmed=False,denied=0,stale=0),
                native_logs_in_file_order=markers,inputs={p.name:digest_file(p) for p in (
                    HERE/'audit.json',HERE/'capture.json',TRACE,CODE,P/'worker-error.log',P/'native-planning.log',
                    P/'diagnostics.blocks',P/'sdk.blocks')})


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False))
