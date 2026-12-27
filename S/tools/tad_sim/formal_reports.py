"""正式报告的附加索引。保留计划触发原文，已核实的运行模式和未绑定位置分列。"""
from collections import Counter, defaultdict
import json

from conditions_static import STATIC
from formal import APPROVAL, BATCH, PLAN, approved, digest, require


FOLLOW_UP={
    'right_only':'在相同路界切换左禁右准，核实地图、决策与规划逐级接收。分别验证右绕回归与右侧无空间时不向左借道。',
    'traffic':'同区域下分别更换车辆、请求、时效、地图和业务版本，核对拒绝原因与车身是否越线。保留有效许可对照。',
    'area':'核实 obs_check 生效边界、目标类型与距离等号。用区域外对照区分专用限速、禁绕、解除计时和基础避碰。',
    'proposal':'保留待授权候选、用户决定、路线版本和失效时刻。验证拒绝、过期和错误身份不能触发路线切换。',
    'closure':'连续任务保留封路记录，核对任务间选路、按记录解封和过期记录的处理。',
    'locate':'在同一区域连续访问，回送前次切换结果，核对本次身份、新定位质量与恢复动作。',
    'confirm':'同一任务连续触发两次恢复，核对旧人工确认被拒绝，独立验证当前执行租约。'}


def follow_up(row):
    v=row['result']
    if v['algorithm']=='不支持':
        require(v['basis'] in FOLLOW_UP and v.get('component') and v.get('proof'),'未列明能力归属或复核要求')
        return dict(row,verification=dict(target='P2 对照',requirement=FOLLOW_UP[v['basis']]))
    return dict(row,verification=dict(target='证据复查',requirement=(
        '保留停派原判，核实原始录制、补测关联及控制恢复。' if v.get('halt') else
        '逐项核实缺失的输入、验收义务、算法回执和指标，补测单列。')))


def failed_metrics(result):
    return sorted(k for k,v in result['verdicts'].items() if v=='失败')


def mode(row,result=None):
    if row['category'] in ('S01','S02'):
        return '固定世界' if row['trigger']==STATIC else '按条件触发'
    # 只有实际部署核实了开始及干预语义才能归入一种模式。
    if (result or {}).get('executed'):
        if result.get('audit')=='missing':
            from representative_interruption import original, CID
            original(result)
            require(digest(row)==CID,'中断所属条件变化')
            return '执行中断'
        from representative_evidence import mode as expected
        verified=expected(row)
        review=result.get('review',{})
        require(result.get('condition')==digest(row) and
                (review.get('mode')==verified or result.get('halt') and 'mode' not in review),
                '后段触发模式与实录不符')
        return verified if review.get('mode') else '待绑定'
    return '待绑定'


def rollup(rows):
    values=[r['result'] or {} for r in rows]
    return dict(planned=len(rows),recorded=sum(bool(v) for v in values),
                executed=sum(v.get('executed') is True for v in values),
                valid=sum(v.get('executed') is True and v['platform']=='通过' and not v.get('drift')
                          for v in values),triggered=sum(v.get('triggered') is True for v in values),
                passed=sum(v.get('algorithm')=='通过' for v in values),
                unexecuted=sum(v.get('executed') is False for v in values),
                rejected=sum(bool(v.get('rejected')) for v in values),
                drift=sum(bool(v.get('drift')) for v in values),
                platform=Counter(v.get('platform','未登记') for v in values),
                algorithm=Counter(v.get('algorithm','未登记') for v in values))


def breakdown(rows):
    original=[r for r in rows if r['kind']=='original']
    modes=defaultdict(list)
    for row in original:
        modes[mode(row['data'],row.get('result'))].append(row)
    return dict(original=rollup(original),
                diagnostic=rollup([r for r in rows if r['kind']=='diagnostic']),
                retest=rollup([r for r in rows if r['kind']=='retest']),
                trigger_modes={k:rollup(v) for k,v in modes.items()})


def bindings(db):
    entries={}
    for item in db.execute("""SELECT a.id,a.slot,s.cid,coalesce(h.data,f.data) entry,
            coalesce(h.seal,f.seal) seal FROM slots s JOIN attempts a ON a.slot=s.slot
            JOIN formal_scenes f ON f.batch=s.batch AND f.cid=s.cid
            LEFT JOIN formal_prior_bindings h ON h.token=a.id
            WHERE s.batch=? AND a.result=s.result AND json_extract(s.result,'$.executed')=1""",(BATCH,)):
        data=json.loads(item['entry'])
        require(digest(data)==item['seal'] and data['frozen_cid']==item['cid']
                and data['scope']==APPROVAL,'版本索引的历史场景绑定不符')
        entries[item['id']]=dict(slot=item['slot'],condition=item['cid'],binding=item['seal'],
                                 **{k:data[k] for k in ('bundle','scene_id','name','implementation',
                                                        'checked','seed','sensor_seed')})
    return entries


def enrich(state,rows,reports,entries,registered=None):
    _,_,preflight,rules=approved(state)
    overall=reports['基线总览']
    version=reports['基线版本']
    require(overall['batch']==BATCH and version['rules']['scope']==APPROVAL
            and version['rules']['metrics']==rules['metrics'],'报告批次或指标版本')
    counts=breakdown(rows)
    actual={r['result']['run_id']:r for r in rows if (r['result'] or {}).get('executed')}
    require(actual.keys()==entries.keys() and len(entries)==sum(c['executed'] for k,c in counts.items()
            if k!='trigger_modes'),'录制索引与原始、复测、诊断位置不一致')
    interrupted={}
    for token,item in list(entries.items()):
        row=actual[token]
        result=row['result']
        require(item['slot']==row['slot'] and item['condition']==row['cid'] and result['locked'],'录制位置或锁定')
        from representative_interruption import SLOTS, original, CID
        if row['slot'] in SLOTS:
            case=original(result)
            require(row['slot']==case.SLOT and row['cid']==CID and row['kind']==case.KIND
                    and row['rep']==case.repetition,'版本索引中断原件不符')
            interrupted[token]=dict(case.marker(),binding=item['binding'],condition=CID,implementation=item['implementation'])
            del entries[token]
            continue
        item.update(kind=row['kind'],rep=row['rep'],result_digest=digest(result),mode=mode(row['data'],result),
                    frame_count=result['frame_count'],last_ms=result['last_ms'],
                    recording='locked',audit=result['audit'],decision_ms=result.get('ms'),
                    key_frames=result.get('review',{}).get('frames',{}),
                    failed_metrics=failed_metrics(result))
    missing=sum(counts[k]['planned']-counts[k]['recorded'] for k in ('original','diagnostic','retest'))
    overall.update(coverage=counts,unresolved_positions=missing,
                   collection='采集中' if missing else '已登记全部位置，待复核')
    for category,section in reports['九类专项'].items():
        section['coverage']=breakdown([r for r in rows if r['data']['category']==category])
    version.update(source=PLAN,approval=APPROVAL,recordings=entries,
                   frozen={k:preflight[k] for k in ('step_ms','defaults','modules','defaults_environment',
                          'traffic_seed','sensor_seed','recording','manual_tuning','reset_each_repeat',
                          'runtime_fields_to_check','parameters_digest','simulation')})
    if interrupted:
        version['interruptions']=interrupted
        from representative_interruption import ALL
        markers=[case.marker() for case in ALL if case.TOKEN in interrupted]
        overall['interruptions']=markers
        reports['九类专项']['S09']['interruptions']=markers
    reports['能力缺口']=[follow_up(row) for row in reports['能力缺口']]
    from representative_coverage import source, attach, deployment
    folder=source(state)
    if folder:
        attach(folder,rows,reports,deployment(state,registered) if registered is not None else None)
    return reports
