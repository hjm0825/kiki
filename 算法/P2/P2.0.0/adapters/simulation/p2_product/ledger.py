"""Response to Q28-R1: count immutable batches without cherry-picking repetitions.

The four layers remain separate. A recorded failure does not disappear if
another candidate is built. Historical P1 supplements are never P2 originals.
"""
import argparse
from collections import Counter,defaultdict
from pathlib import Path

from .assessment import after_collection,check_host,directory,encode,preserve,SAFETY
from .candidate import S
from .catalog import Catalog,digest,hash_file,read,require,secure
from .metrics import _rules,RULES_SHA
from .cases.compiler import _rows
from .scenarios import vehicle

LAYERS=('核心','能力缺口','扩展','新增')


def binding(freeze):
    v=freeze['versions']
    gates=freeze['gates']
    require(freeze['acceptance'] is True and not freeze.get('interactive') and
            v['planning']['version']=='P2.0.0' and v['planning']['frozen'] is True
            and v['planning']['source_sha256']==digest(v['sources']) and
            v['control']['version']=='C1.0.0' and v['control']['frozen'] is True
            and freeze['vehicle']==vehicle() and freeze['step_ms']==50 and
            gates['scope']=='Q28-R1' and gates['rules']==RULES_SHA and
            gates['zero_safety_violations'] is True and gates['exact_replay_required'] is True,
            '非正式候选、控制或验收条件已变')
    return digest({k:v for k,v in freeze.items() if k not in ('cases','supplement')})


def dimensions(row):
    q=row['metrics']
    rules=_rules()['metrics']
    require(set(q['metrics'])==set(rules) and len(rules)==33 and q['rules_sha256']==RULES_SHA,
            '指标集合或判据不一致')
    results=defaultdict(Counter)
    for key,m in q['metrics'].items():
        require(all(m[k]==v for k,v in rules[key].items()),'指标判据变动 '+key)
        require(m['verdict'] in ('通过','失败','缺证','不适用'),'未知指标判定')
        results[m['dimension']][m['verdict']]+=1
    require(len(results)==6,'未报告所有六维指标')
    failures={k for k,m in q['metrics'].items() if m['verdict']=='失败'}
    unknown={k for k,m in q['metrics'].items() if m['verdict']=='缺证'}
    require(failures==set(q['failed_metrics']) and unknown==set(q['missing_metrics']) and
            set(row['safety']['failed_metrics'])==failures & SAFETY and
            set(row['safety']['missing_metrics'])==unknown & SAFETY,
            '摘要与逐指标结果矛盾')
    return {k:dict(v) for k,v in results.items()}


def check_slot(case,master,supplement):
    n=case['slot']
    require(type(n) is int and 1<=n<=len(master),'位置超出批准范围')
    row=master[n-1]
    layer='新增' if supplement else row['layer']
    require(row['slot']==n and case['cid']==row['cid'] and case['rep']==row['rep'] and
            case['case_id']==row['id'] and case['category']==row['condition']['category'] and
            case['condition']==row['condition'] and case['seed']==row['seed'] and
            case['sensor_seed']==row['condition']['sensor_seed'] and case['layer']==layer and
            case.get('supplement')==supplement and (supplement is None or type(supplement) is str and supplement.strip()),
            '补充专项或原始位置身份不符 '+str(n))
    return supplement,n


def empty(row):
    return dict(slot=row['slot'],cid=row['cid'],case_id=row['id'],repeat=row['rep'],
                category=row['condition']['category'],clause=row['condition']['clause'],
                layer=row['layer'],priority=row['priority'],supplement=None,scheduled=False,
                run_id=None,campaign=None,frames=0,complete=False,passed=False,
                verdict='未执行',reason='无当前候选实录',safety=None,dimensions={})


def batch(cat,master,used,ids,expected):
    state=cat.state
    freeze=cat.freeze
    cohort=binding(freeze)
    require(expected is None or cohort==expected,'禁止混算不同候选、平台输入、配置或门槛')
    report=secure(state/'assessment.json',state)
    data=read(report)
    v=freeze['versions']
    require(data['campaign']==state.name and data['acceptance'] is True
            and data['freeze_sha256']==cat.header_hash and data['source']['ok'] is True
            and data['source']['planning']==v['planning'] and data['source']['control']==v['control']
            and data['source']['build_record']==v['build_record']
            and data['source']['inputs']==digest(freeze['inputs']),'评估与冻结输入不一致')
    dispatch=cat.dispatched()
    require(data['dispatch_sha256']==(hash_file(secure(state/'dispatch.jsonl',state)) if dispatch else None),
            '派发表与绑定报告不一致')
    host=check_host(state,cat)
    require(host==data['host'],'主机记录不一致')
    supplement=freeze.get('supplement')
    runs={r['slot']:r for r in data['runs']}
    untouched={r['slot']:r for r in data['unrun']}
    require(len(runs)==len(data['runs']) and set(runs)==set(dispatch) and
            len(untouched)==len(data['unrun']) and set(untouched)==set(cat.cases)-set(dispatch),
            '报告缺行或多行')
    verified={e['slot']:e for e,_ in cat.rows()}
    for n,case in cat.cases.items():
        key=check_slot(case,master,supplement)
        require(key not in used,'原始或同一补充位置重复，需独立列示重试 '+str(key))
        row=empty(master[n-1])
        row.update(layer=case['layer'],supplement=supplement,scheduled=True,campaign=state.name)
        used[key]=row
        if n in untouched:
            m=untouched[n]
            require(m['verdict']==('未执行' if case['supported'] else '不支持') and
                    m['cid']==row['cid'] and m['repeat']==row['repeat'],'未运行位置不符')
            row.update(verdict=m['verdict'],reason=m['reason'] or '未派发')
            continue
        r=runs[n]
        ident=dispatch[n]
        require(ident not in ids and r['run_id']==ident and r['candidate']==v['planning']['build_sha256']
                and r['cid']==case['cid'] and r['repeat']==case['rep'] and r['layer']==case['layer']
                and r['supplement']==supplement,'重复运行、错绑位置或组别')
        ids.add(ident)
        row.update(run_id=ident,verdict=r['verdict'],reason=r['reason'])
        entry=verified[n]
        if not r['complete']:
            require(not r['passed'] and not entry.get('passed'),'实录不完整却判定通过')
            if entry.get('complete'):row['reason']='录制可读，评估证据不足 '+row['reason']
            continue
        require(entry.get('complete') and entry.get('run_id')==ident and
                entry.get('verdict')==r['verdict'] and entry.get('passed') is r['passed'] and
                entry.get('at_ms')==r['focus_ms'] and entry.get('reason')==r['reason'],
                '录制与报告、用户入口不一致 '+str(n))
        require(not r['passed'] or host['ok'] and r['audit']['ok'] and
                r['safety']['known'] and not r['safety']['observed'] and not r['findings']
                and r['verdict']=='符合','通过项缺少主机、控制、安全或功能证据')
        row.update(complete=True,passed=r['passed'],frames=r['frames'],focus_ms=r['focus_ms'],
                   safety=r['safety'],dimensions=dimensions(r),failed_metrics=r['metrics']['failed_metrics'],
                   missing_metrics=r['metrics']['missing_metrics'],findings=r['findings'],
                   raw_metrics=r['metrics']['metrics'],archive_sha256=digest(r['archive']))
    return dict(campaign=state.name,cohort=cohort,planning=v['planning'],assessment_sha256=hash_file(report),
                freeze_sha256=cat.header_hash,host_ok=host['ok'],host_issues=host['issues'],
                scheduled=len(cat.cases),recorded=len(dispatch),supplement=supplement,
                open_command='./S/p2-product.sh S/runs/'+state.name)


def summarize(rows):
    metrics=defaultdict(Counter)
    groups=defaultdict(list)
    for r in rows:
        groups[r['supplement'],r['cid']].append(r)
        for name,counts in r['dimensions'].items():metrics[name].update(counts)
    return dict(positions=len(rows),scheduled=sum(r['scheduled'] for r in rows),
                dispatched=sum(bool(r['run_id']) for r in rows),complete=sum(r['complete'] for r in rows),
                passed=sum(r['passed'] for r in rows),frames=sum(r['frames'] for r in rows),
                verdicts=dict(Counter(r['verdict'] for r in rows)),
                safety_observed=sum(bool(r['safety'] and r['safety']['observed']) for r in rows),
                safety_unknown=sum(not r['safety'] or not r['safety']['known'] for r in rows),
                groups=len(groups),all_three=sum(len(g)==3 and {r['repeat'] for r in g}=={1,2,3}
                    and all(r['passed'] for r in g) for g in groups.values()),
                dimensions={d:dict(v) for d,v in metrics.items()})


def collect(paths):
    master=_rows()
    used={}
    ids=set()
    batches=[]
    for state in paths:
        cat=Catalog(directory(state,('p2-product-batch-',)))
        with after_collection(cat.state):
            batches.append(batch(cat,master,used,ids,batches[0]['cohort'] if batches else None))
    require(bool(batches),'未指定批次')
    rows=[used.get((None,r['slot']),empty(r)) for r in master]
    rows.extend(v for (supp,_),v in used.items() if supp)
    layers={}
    for layer in LAYERS:
        group=[r for r in rows if r['layer']==layer]
        layers[layer]=summarize(group)
        layers[layer]['categories']={c:summarize([r for r in group if r['category']==c])
                                      for c in ('S%02d'%i for i in range(1,10))}
    require([layers[k]['positions'] for k in LAYERS[:3]]==[411,252,3363],'原始分母变化')
    return dict(schema=1,cohort=batches[0]['cohort'],batches=batches,layers=layers,rows=rows,
                scope='仅按候选统计技术结果。新增只计登记批次，未核对原生点击和双平台门禁，不授予发布结论。')


def main():
    p=argparse.ArgumentParser()
    p.add_argument('batches',type=Path,nargs='+')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    require(not a.output.resolve().is_relative_to((S/'runs').resolve()),'不得写入原始批次')
    report=collect(a.batches)
    preserve(a.output,encode(report))
    for k,v in report['layers'].items():
        print(k,v['positions'],v['complete'],v['passed'],v['verdicts'])


if __name__=='__main__':
    main()
