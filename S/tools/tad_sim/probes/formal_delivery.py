"""关闭副本的六份报告。根据原始台账和各录制原件独立复算，禁止将中途快照当作验收。"""
from collections import Counter
import argparse
import json
import math
from pathlib import Path

from campaign_gate import COUNTS, DIMENSIONS
from campaign_reports import reports
from ego_config import encode
from formal import APPROVAL, BATCH, PLAN, approved, digest, require
from formal_archive import Catalog, ReadLedger
from formal_gate import DOCS
from probes import formal_audit
from probes.formal_checkpoint import collect
from probes.isolated import ROOT
from release_store import digest_file


NAMES={'基线总览','九类专项','失败用例','能力缺口','稳定性','基线版本'}
KINDS=('original','diagnostic','retest')


def counts(items):
    totals=dict.fromkeys(('planned','recorded','executed','valid','triggered','passed',
                          'unexecuted','rejected','drift'),0)
    platform,algorithm=Counter(),Counter()
    for r in items:
        totals['planned']+=1
        v=r['result']
        if not v:
            platform['未登记']+=1
            algorithm['未登记']+=1
            continue
        totals['recorded']+=1
        platform[v['platform']]+=1
        algorithm[v['algorithm']]+=1
        if v['executed']:
            totals['executed']+=1
            if v['platform']=='通过' and not v.get('drift'):
                totals['valid']+=1
        else:
            require(v['algorithm']=='不支持' and 'run_id' not in v and v.get('proof') and v.get('component'),
                    '未执行原因或归属缺失')
            totals['unexecuted']+=1
        for name in ('triggered','rejected','drift'):
            if v.get(name) is True:
                totals[name]+=1
        if v['algorithm']=='通过':
            require(v['executed'] and v['platform']=='通过' and v['triggered'] and not
                    (v.get('drift') or v.get('rejected') or v.get('halt')),'出现无效的通过结果')
            totals['passed']+=1
        else:
            require(v.get('reason'),'未通过缺少原因')
    return dict(totals,platform=platform,algorithm=algorithm)


def verify_level(section,rows):
    coverage=section['coverage']
    for kind in KINDS:
        require(coverage[kind]==counts(r for r in rows if r['kind']==kind),'原始或追加次数不符')
    original=coverage['original']
    side,=section['sides']
    require(all(original[k]==side[k] for k in ('planned','executed','valid','triggered','passed'))
            and side['rate']==100*original['passed']/original['planned'],'样本分母或通过率不符')
    modes={}
    for r in rows:
        if r['kind']!='original':
            continue
        c=r['data']
        if c['category'] in ('S01','S02'):
            mode='按条件触发' if c['cases'][0] in ('S01-05','S01-09','S01-10','S01-11','S02-07') else '固定世界'
        else:
            mode='待绑定'
            v=r['result'] or {}
            if v and (r.get('slot') in (3943,3945) or v.get('algorithm')=='执行中断' or v.get('audit')=='missing'):
                from representative_interruption import original as interrupted_result, CID
                case=interrupted_result(v)
                require(r.get('slot')==case.SLOT and digest(c)==CID,'报告中断位置或条件不符')
                mode='执行中断'
            elif v.get('executed') and (not v.get('halt') or v.get('review',{}).get('mode')):
                mode=v['review']['mode']
                require(mode in ('固定世界','按条件触发') and v.get('condition')==digest(c),
                        '未核实的新增执行模式或不同条件')
        modes.setdefault(mode,[]).append(r)
    require(coverage['trigger_modes']=={k:counts(v) for k,v in modes.items()},'触发模式未分列')


def verify_retests(rows,repairs):
    """补测沿同场景由早到晚逐边关联，不能用一次成功抹去未经复核的停派。"""
    by_number={r['slot']:r for r in rows}
    links={}
    unresolved=[]
    require(len(by_number)==len(rows),'重复位置')
    for row in rows:
        n=row['slot']
        if row['kind']!='retest':
            require('retest_of' not in row,'非补测含来源')
            continue
        parent=row.get('retest_of')
        require(parent in by_number and parent<n,'补测来源缺失或非更早位置')
        first=by_number[parent]
        require(first['result'] and first['cid']==row['cid'] and first['side']==row['side']
                and first['batch']==row['batch']==BATCH,'补测条件或版本不一致')
        if first['result'].get('halt'):
            require(parent not in links and parent in repairs and repairs[parent]['retry']==n
                    and repairs[parent]['review']['original']==first['result']['run_id']
                    and repairs[parent]['review']['original_digest'] and repairs[parent]['review']['probes'][-1]['ok'],
                    '停派凭证或补测链接不符')
            links[parent]=n
    require(links.keys()==repairs.keys(),'补测凭证与位置不对应')
    for n,r in by_number.items():
        if (r['result'] or {}).get('halt'):
            child=by_number[links[n]]['result'] if n in links else None
            if not child or (not child.get('halt') and not (child['platform']=='通过'
                    and child.get('locked') and child.get('audit')=='verified' and child.get('storage'))):
                unresolved.append(n)
    return dict(links=len(links),unresolved_stops=sorted(unresolved))


def verify_groups(data,rows):
    require(set(data)==NAMES and set(data['九类专项'])==COUNTS.keys(),'六份报告或专项不完整')
    verify_level(data['基线总览'],rows)
    by_number={r['slot']:r for r in rows}
    compared=set()
    extras={}
    issues={}
    for category,size in COUNTS.items():
        section=data['九类专项'][category]
        records=[r for r in rows if r['data']['category']==category]
        require(len(section['groups'])==size and section['coverage']['original']['planned']==3*size,
                '专项固定分母 '+category)
        verify_level(section,records)
        for g in section['groups']:
            condition=g['condition']
            cid=digest(condition)
            require(condition['category']==category,'专项错位')
            original=[]
            diagnostic=[]
            for position in g['slots']:
                n=position['slot']
                require(n not in compared and n in by_number and cid==position['cid']
                        and dict(position,data=condition)==by_number[n],'位置重复、缺失或条件错配')
                compared.add(n)
                if position['kind']=='original':
                    original.append(position)
                elif position['kind']=='diagnostic':
                    diagnostic.append(position['rep'])
                if position['kind']!='original':
                    extras[cid]=g
            require(sorted(s['rep'] for s in original)==[1,2,3],'原始重复号')
            statuses={s['result']['algorithm'] for s in original if s['result']}
            inconsistent=len(statuses)>1
            require(inconsistent==('不一致' in g['tags']),'稳定性标记')
            if 'representative' in data['基线总览']:
                observed=[slot['result'] for slot in sorted(original,key=lambda s:s['rep'])]
                changes={}
                if all(v and v['executed'] for v in observed):
                    for v in observed:
                        if 'verdicts' not in v:
                            from representative_interruption import original as interrupted_result
                            interrupted_result(v)
                    for key in {k for v in observed for k in v.get('verdicts',{})}:
                        seq=[v['verdicts'].get(key,'不适用') if 'verdicts' in v else '执行中断，未判定'
                             for v in observed]
                        if seq.count(seq[0])<3:
                            changes[key]=seq
                require(changes==g.get('metric_differences',{}) and bool(changes)==('单项差异' in g['tags']),
                        '原始三次的指标状态变化遗漏或误报')
                if changes:
                    extras[cid]=g
            required=inconsistent and all(s['result'] for s in original)
            require(sorted(diagnostic)==(list(range(1,8)) if required else []),'七次诊断不符')
            if inconsistent:
                issues[cid]=g
    require(compared==by_number.keys(),'专项未覆盖全部位置')
    expected=extras|issues
    require(len(data['稳定性'])==len(expected) and
            {digest(g['condition']):g for g in data['稳定性']}==expected,'稳定性清单不符')
    for name,statuses in [('失败用例',{'失败','执行中断','场景无效'}),('能力缺口',{'证据不足','不支持'})]:
        listed=data[name]
        if name=='能力缺口':
            for item in listed:
                v=item['result']
                info=item['verification']
                require(info.get('requirement') and info['target']==('P2 对照' if v['algorithm']=='不支持'
                        else '证据复查'),'未解释缺证或后续验证')
            listed=[{k:v for k,v in item.items() if k!='verification'} for item in listed]
        require(listed==[r for r in rows if (r['result'] or {}).get('algorithm') in statuses],name+'不符')
    pending=sum(not r['result'] for r in rows)
    require(data['基线总览']['unresolved_positions']==pending
            and bool(pending)==(data['基线总览']['collection']=='采集中'),'未登记位置计数')
    return dict(inconsistent=len(issues),diagnostic_groups=sum(any(s['kind']=='diagnostic'
                for s in g['slots']) for g in extras.values()),unresolved=pending)


def verify_probes(review,proof):
    """保留旧同步采集及准入索引事故各自采用的探测规则。"""
    from formal_transition import INCIDENT
    from representative_renewal import BY_SLOT
    key=proof['slot']
    require(review['original']==proof['original'] and review['original_digest']==digest(proof),
            '复测关联未指向原始停派凭证')
    size=40 if key in (3,4032) else 200
    asynchronous='write_queue' in proof and digest(proof)!=INCIDENT
    checks=review['probes']
    for item in checks:
        times=item['sync_ms']
        require(item['free']>=51*2**30 and len(times)==size
                and all(type(t) in (int,float) and math.isfinite(t) and t>=0 for t in times)
                and item['ok'] is (max(times)<50),'写入探测记录')
    need=2 if asynchronous else 1
    require(len(checks)>=need and all(c['ok'] for c in checks[-need:]),'写入检查未连续通过')
    from representative_wait_recovery import BY_SLOT as wait_cases
    if proof.get('kind') in {case.KIND for case in wait_cases.values()} or key in wait_cases:
        require(key in wait_cases,'等待计数停派位置错误')
        wait_cases[key].verify_review(review,proof)
    elif proof.get('kind')=='ld_clock_review' or key==4238:
        from representative_ld_recovery import verify_review
        verify_review(review,proof)
    elif proof.get('kind')=='motion_review' or key==652:
        from representative_motion_recovery import verify_review
        verify_review(review,proof)
    elif key in (3943,3945,4276) or proof.get('kind')=='lp_interrupted':
        from representative_interruption import SLOTS
        require(key in SLOTS,'未获确认的中断编号')
        SLOTS[key].verify_review(review,proof)
    elif key==973:
        from representative_lease_recovery import verify_review
        verify_review(review,proof)
    elif key in BY_SLOT:
        BY_SLOT[key].verify_review(review,proof)
    elif asynchronous:
        document=review.get('lease_review')
        if document:
            require(document['kind']=='lease_review' and document['slot']==key and
                    document['original_digest']==digest(proof) and document['original']==proof['original']
                    and document['entry']['archive']==proof['archive_sha256'] and
                    document['result_sha256']==proof['result_sha256'] and
                    document['review']['frames']==proof['frame_count'] and
                    document['review']['rejected_in_motion']==len(proof['control_rejections']),
                    '租约复查与原始拒控不符')
        else:
            require(proof.get('renewal_only') is True,'异步拒控缺独立凭证')


def position(out,n):
    path=ROOT.parent/DOCS/'formal'/f'position-{n}.json'
    if not path.exists():
        path=out/'verified'/path.name
    return json.loads(path.read_bytes())


def verify_repairs(out,repairs):
    folder=ROOT.parent/DOCS/'formal'
    for n,item in repairs.items():
        proof=(json.loads((folder/f'interruption-{n}.json').read_bytes()) if n in (3943,3945,4276) else position(out,n))
        review=item['review']
        require(proof['slot']==n,'事故位置')
        verify_probes(review,proof)
        record=folder/f'repair-{n}.json'
        # 运行过程中自动关联保留在台账，人工复核另有独立文件。
        if record.exists() or review.get('lease_review') or n in (3,7,652,3682,3801,3943,3945,4032,4036,4037,4039,4238,4246,4249,4252,4255,4259,4265,4276):
            require(json.loads(record.read_bytes())==dict(review,retry_slot=item['retry']),
                    '独立凭证与台账补测不一致')
        if review.get('lease_review'):
            require(json.loads((folder/f'lease-review-{n}.json').read_bytes())==review['lease_review'],
                    '原始租约复核不一致')


def verify_metrics(value,rules):
    from campaign_results import SAFETY
    metrics=value['metrics']
    expected=rules['metrics']
    excluded=value.get('not_applicable',{})
    verdicts=value['verdicts']
    require(metrics.keys()==expected.keys() and {v['dimension'] for v in metrics.values()}==set(DIMENSIONS)
            and verdicts.keys()==expected.keys()-excluded.keys() and excluded.keys()<=expected.keys()
            and all(excluded.values()),'六维指标、适用性或逐项结论不齐')
    for key,rule in expected.items():
        item=metrics[key]
        v=item['value']
        require(item.get('method') and item['unit']==rule['unit'] and item['dimension']==rule['dimension']
                and ((v is None and item.get('reason')) or (type(v) in (float,int) and math.isfinite(v))),
                '指标维度、单位或缺值说明 '+key)
        if key in excluded:
            continue
        if key=='accel' and 'accel_roundoff_mps2' in value.get('review',{}):
            require(v is not None and 3<v<=3+1.e-12 and rule['limit']==3 and
                    value['review']['accel_roundoff_mps2']==v-3,'加速度原始舍入量')
            v=3
        status='证据不足' if v is None else '通过' if (
            v<=rule['limit'] if rule['direction']=='lower' else v>=rule['limit']) else '失败'
        require(verdicts[key]==status,'指标判定与门限不对应 '+key)
    events=value.get('actual_failures',{})
    evidence=value.get('review',{})
    safety=any(k in events or (metrics[k]['value'] or 0)>0 for k in SAFETY)
    if (safety or value['outcome']['collision'] or evidence.get('boundary')
            or evidence.get('strict_stop',{}).get('crossing')):
        require(value['algorithm']=='失败' and value.get('ms') is not None,'实测安全失败未保留')
    if value['algorithm']=='通过':
        require(value.get('obligations') is True and not value.get('task_failed')
                and not value.get('input_unconfirmed') and not evidence.get('unresolved_sweep')
                and set(verdicts.values())=={'通过'} and 'collision' in verdicts and 'boundary' in verdicts,
                '通过所需义务、安全结果或指标证据缺失')


def verify_frozen(version,cfg):
    # 按交付要求列出应有字段，不从被核对的版本清单反推字段。
    keys=('step_ms','defaults','modules','defaults_environment','traffic_seed','sensor_seed','recording',
          'manual_tuning','reset_each_repeat','runtime_fields_to_check','parameters_digest','simulation')
    require(digest(version['frozen'])==digest({k:cfg[k] for k in keys}),'冻结配置缺项或有变动')


def verify_records(out,catalog,rows,version):
    state=catalog.roots[0]
    plan,_,cfg,rules=approved(state)
    verify_frozen(version,cfg)
    service=formal_audit.player(catalog)
    require(version['source']==PLAN and version['approval']==APPROVAL and
            version['conditions']=={digest(c):c for c in plan} and
            version['recordings'].keys()==catalog.entries.keys(),'基线版本索引')
    require(version.get('interruptions',{}).keys()==catalog.interruptions.keys(),'版本清单遗漏或多计中断')
    facts={}
    for row in rows:
        value=row['result'] or {}
        if not value.get('executed'):
            continue
        token=value['run_id']
        n=row['slot']
        if token in catalog.interruptions:
            from representative_interruption import original as interrupted_result
            interrupted=interrupted_result(value)
            manifest=interrupted.raw(ROOT/'runs'/interrupted.SOURCE/interrupted.STATE/'runs'/token,ROOT)
            entry=version['interruptions'][token]
            require(row['kind']==interrupted.KIND and row['rep']==interrupted.repetition
                    and row.get('retest_of')==interrupted.PARENT,'中断原始、补测类别或关联错误')
            require(n==interrupted.SLOT and digest(row['data'])==row['cid']==interrupted.CID
                    and entry==dict(interrupted.marker(),condition=row['cid'],
                                    binding=manifest['formal']['scene_binding'],implementation=entry['implementation'])
                    and entry['implementation']==json.loads((ROOT/'runs'/interrupted.SOURCE/'dispatch').read_bytes())['implementation']
                    and not (out/'verified'/f'replay-{n}.json').exists(),'中断误作完整档、原件或实现版本变化')
            continue
        entry=version['recordings'][token]
        run=catalog.recorded_run(token)
        m=run.manifest
        actual=m['snapshot']
        require(n==entry['slot']==m['campaign']['slot'] and entry['binding']==m['formal']['scene_binding']
                and entry['result_digest']==digest(value) and entry['bundle']==actual['bundle_id']
                and actual['traffic_random_seed']==entry['seed']==55 and entry['sensor_seed']==1
                and actual['step_ms']==50 and m['binding']['ego']=='Ego_001'
                and m['formal']['rules']==rules['version']==value['rule_version']
                and all(digest(m['binding'][role][k])==digest(v) for role,b in cfg['modules'].items()
                        for k,v in b.items()),'发车版本或脚本条件不一致')
        info=m['formal']
        if row['data']['category'] in ('S01','S02','S03'):
            mode='按条件触发' if info.get('obstacle_trigger') else '固定世界'
        else:
            from representative_cases import active_row,driver
            from representative_evidence import mode as expected
            condition=active_row(m)
            require(condition==row['data'],'实跑行与条件不符')
            deployed=driver(condition).validate(actual,m['binding'],condition)
            require(digest(deployed)==digest({k:info[k] for k in deployed}),'实际脚本或业务变更')
            mode=expected(condition)
        if row['data']['category'] not in ('S01','S02'):
            review=value.get('review',{})
            if value.get('halt') and 'mode' not in review:
                mode='待绑定'
            else:
                require(review['mode']==mode,'复核与执行模式不同')
        require(entry['mode']==mode,'实际触发模式不一致')
        verify_metrics(value,rules)
        require(entry['failed_metrics']==sorted(k for k in value['verdicts'] if value['verdicts'][k]=='失败'),
                '录制索引的失败指标不完整')
        replay=json.loads((out/'verified'/f'replay-{n}.json').read_bytes())
        require(replay['token']==token and replay['entry']==catalog.entries[token]
                and entry['decision_ms']==value.get('ms'),'回放入口指向错误运行')
        rebuilt=formal_audit.replay(catalog,service,token,position(out,n))
        require(digest(rebuilt)==digest(replay),'直接回看录制与存档的关键帧不一致')
        if value['algorithm']=='失败':
            ms=value['ms']
            require(replay['mapping']['result']==ms and str(int(ms)) in replay['samples'],'未验证失败帧')
        path=run.path/'module-readback.json'
        loaded=json.loads(path.read_bytes())
        require(loaded['token']==token and not loaded['differences'] and len(loaded['parameters'])==410
                and all(loaded['parameters'][k]==v for b in cfg['modules'].values() for k,v in b['values'].items()),
                '实际参数缺失或存在差异')
        facts[token]=dict(position=n,source=catalog.entries[token]['origin'],recording=digest_file(run.path/'manifest.json'),
                          readback=digest_file(path),scene=actual['scene_digest'],map=actual['map_sha256'],
                          xodr=actual['xodr_sha256'],environment=actual['environment_sha256'],replay=digest(replay),
                          samples=len(replay['samples']))
    require(facts.keys()==catalog.entries.keys(),'实录缺失或重复使用')
    return facts


def snapshot(out):
    checkpoint=collect(out)
    state=out/'S/runs/tad-sim'
    ledger=ReadLedger(state)
    catalog=Catalog(state,ROOT)
    data=reports(ledger,BATCH)
    with ledger.transaction() as db:
        rows=ledger._positions(db,BATCH)
        links=dict(db.execute('SELECT slot,original FROM retests'))
        for row in rows:
            if row['kind']=='retest':
                row['retest_of']=links[row['slot']]
        require(links.keys()=={r['slot'] for r in rows if r['kind']=='retest'},'补测索引覆盖')
        repairs={r['original']:dict(retry=r['retry'],review=json.loads(r['review']))
                 for r in db.execute('SELECT * FROM formal_repairs')}
        attempts=[dict(r,result=json.loads(r['result'])) for r in db.execute('SELECT * FROM attempts')]
    version=data['基线版本']
    require(version['config']==checkpoint['plan'] and sorted(attempts,key=lambda x:x['id'])==
            sorted(version['attempts'],key=lambda x:x['id']),'运行尝试不一致')
    checked=verify_groups(data,rows)
    from formal_archive import lineage
    from representative import SOURCE
    expected=SOURCE/'S/runs/tad-sim' in lineage(state,ROOT)[1:]
    require(expected==('representative' in data['基线总览']),'来源链与代表集报告不符')
    if expected:
        from probes.formal_representative_check import verify
        checked['representative']=verify(out,rows,data)
    checked.update(verify_retests(rows,repairs))
    verify_repairs(out,repairs)
    from probes.formal_safety import check_all
    checked['stopped_safety']=list(check_all(catalog))
    for check in checked['stopped_safety']:
        result=catalog.results[check['token']]
        require(not check['violations'] or result['algorithm']=='失败','停派实录中有未单列的安全失败')
        require(not check['unresolved'] or result['algorithm']!='通过','停派区间未决仍判通过')
    checked['records']=verify_records(out,catalog,rows,version)
    if catalog.interruptions:
        require(data['基线总览']['interruptions']==data['九类专项']['S09']['interruptions']==
                checkpoint['interruptions']==list(catalog.interruptions.values()),'交付报告的中断覆盖不一致')
        checked['interruptions']=checkpoint['interruptions']
    checked.update(source=out.name,batch=BATCH,signed_off=False,coverage=data['基线总览']['coverage'],
                   ledger=checkpoint['sha256']['S/runs/tad-sim/batches.sqlite'])
    return data,checked


def export(out,base):
    data,checked=snapshot(out)
    base.mkdir(exist_ok=False)
    location=base/'reports'
    location.mkdir()
    for name,report in data.items():
        file=location/(name+'.json')
        raw=dict(batch=BATCH,report=name,data=report)
        file.write_text(encode(raw)+'\n')
        require(json.loads(file.read_bytes())==raw,'导出回读差异 '+name)
    checked['files']={p.name:digest_file(p) for p in sorted(location.iterdir())}
    require(len(checked['files'])==6,'文件数量')
    (base/'verification.json').write_text(json.dumps(checked,ensure_ascii=False,indent=2,allow_nan=False))
    return checked


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    check=export(args.directory.absolute(),args.destination)
    totals=check['coverage']
    pending=[totals[k]['planned']-totals[k]['recorded'] for k in ('original','diagnostic','retest')]
    require(sum(pending)==check['unresolved'],'待登记分类与总数不符')
    print(check['source'],len(check['records']),'份独立实录，原始、诊断、复测待登记数依次为',*pending)
