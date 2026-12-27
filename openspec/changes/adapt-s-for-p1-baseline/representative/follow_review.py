"""从已关闭的原始录制核对 Q22.2–7 实速、实距、同目标跟随及变速先后。不改正式判定。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
from statistics import fmean,pstdev

from review_index import EVIDENCE,HERE,check,digest,load_reports,read,sha,source_directory,unique

CLAUSES={f'Q22.{k}' for k in range(2,8)}
FIRST=(1837,1891,1930,1954,1981,2020)


def stats(rows,key):
    vals=[v[key] for v in rows]
    check(vals and all(math.isfinite(x) for x in vals),'非有限的跟车观测')
    return dict(mean=fmean(vals),sd=pstdev(vals),minimum=min(vals),maximum=max(vals),
                min_ms=rows[vals.index(min(vals))]['ms'],max_ms=rows[vals.index(max(vals))]['ms'])


def quantify(rows):
    check(rows and all(r['ms']==rows[0]['ms']+i*50 for i,r in enumerate(rows)),'不连续运动记录')
    return dict(start=rows[0]['ms'],end=rows[-1]['ms'],frames=len(rows),
                change_m=rows[-1]['gap']-rows[0]['gap'],
                **{key:stats(rows,key) for key in ('gap','speed','lead','closing','accel')})


def responses(rows,changes):
    """相同方向的加速度切换点，不能用变速前已有的加减速证明响应。"""
    result=[]
    last=rows[-1]['ms']
    for j,e in enumerate(changes):
        t,s=e['at'],e['sign']
        stop=changes[j+1]['at'] if j+1<len(changes) else last+50
        check(s in (-1,1) and 50<=t<stop<=last+50 and t%50==stop%50==0,'前车变速窗口')
        i=t//50
        check((rows[i]['lead']-rows[i-1]['lead'])*s>0,'前车实测变速方向')
        window=rows[i:stop//50]
        same=next((v['ms'] for v in window if v['accel']*s>0),None)
        check(same==e['first_same_direction_ms'],'首次同向加速度与归档不符')
        onset=next((r['ms'] for p,r in zip(rows[i-1:],window)
                    if p['accel']*s<=0<r['accel']*s),None)
        result.append(dict(at=t,sign=s,until_exclusive=stop,already=rows[i-1]['accel']*s>0,
                           simultaneous=rows[i]['accel']*s>0,first_same_ms=same,
                           first_new_ms=onset,offset_ms=None if onset is None else onset-t,
                           before={key:rows[i-1][key] for key in ('ms','speed','lead','gap','accel')},
                           measured=quantify(window)))
    return result


def windows(rows,dispatch,received,action,leader):
    """最小记录单元是实收的新序号。丢号和变化截断，同一时刻多次回执没有时间跨度。"""
    spans=[]
    matched=False
    seen=0
    previous=0
    for seq,v in received.items():
        check(seq>0 and 0<=v['observed']<=v['ms']<=rows[-1]['ms'],'实收时钟')
        yes=bool(v['ms']>=dispatch and v['valid'] and v['action']==action and v['target']==leader)
        if yes:
            seen+=1
            if not matched or previous+1!=seq or v['ms']<spans[-1]['last']:
                spans.append(dict(first=v['ms'],last=v['ms'],count=0,first_seq=seq,max_gap_ms=0))
            cur=spans[-1]
            cur['max_gap_ms']=max(cur['max_gap_ms'],v['ms']-cur['last'])
            cur.update(last=v['ms'],count=cur['count']+1,last_seq=seq)
        previous,matched=seq,yes
    for span in spans:
        span['motion']=quantify(rows[span['first']//50:span['last']//50+1])
    return dict(samples=seen,spans=spans,ends_follow=matched,
                last_age_ms=rows[-1]['ms']-spans[-1]['last'] if spans else None)


def one(condition,item,record):
    from history import read_run
    from formal_native_inputs import frozen_car
    from representative_dynamic_decisions import Observed
    from representative_interaction import Interaction
    from representative_s03_cdr import decode,FRAME
    from probes.first_wire import LD
    from ld_local_decision_output_msgs.msg import BehaviorDecisionMsg
    status=item['result']
    slot=item['slot']
    token=record['token']
    src=source_directory(record['source'])
    run=read_run(src/'S/runs/tad-sim/runs',token)
    check(record['slot']==slot and record['result_digest']==digest(status) and
          record['manifest_sha256']==sha((run.path/'manifest.json').read_bytes()) and
          token==status['run_id']==run.run_id and run.locked and run.status=='complete' and
          run.manifest['campaign']['cid']==digest(condition)==item['cid'],'绑定、录制或判定变化')
    result=dict(slot=slot,first=slot-item['rep']+1 if item['kind']=='original' else None,
                token=token,category=condition['clause'],kind=item['kind'],algorithm=status['algorithm'],
                platform=status['platform'],source=src.name,result=record['result_digest'])
    if status['platform']!='通过':
        return dict(result,omitted=status['reason'])
    facts=status['review']['details']
    original=facts['interaction']
    check(original['thresholds']==[2.,.6,2.5],'跟车参数变化')
    observed=Observed()
    series=Interaction(condition,frozen_car()['envelope_m'],original['thresholds'])
    for f in run.frames({'motion','world','observation','control','decision','plan','wire:'+LD}):
        series.step(f)
        for rec in f.get('wire',{}).get(LD,[]):
            check(rec['type']==FRAME and rec['source']=='S.rx','跟随决策来源')
            observed.accept(f['sim_ms'],rec,decode(rec).behavior_decision)
    samples=series.series
    check(digest(samples)==original['series_sha256'] and len(samples)==run.manifest['frame_count']
          and observed.summary()==facts['decision_sequence'],'逐帧实测或去重决策与原档不符')
    dispatch=facts['dispatch_ms']
    motion=samples[dispatch//50:]
    changes=responses(samples,original['changes'])
    # 仅提供固定时长描述统计，不增设通过阈值。
    tail={str(seconds):quantify(motion[-seconds*20:]) for seconds in (5,10,20) if len(motion)>=seconds*20}
    follow=windows(samples,dispatch,observed.rows,BehaviorDecisionMsg.BEHAVIOR_FOLLOW,original['leader'])
    check(follow['ends_follow'] is bool(follow['samples'] and facts['ld']['follow_transitions']
          and facts['ld']['follow_transitions'][-1]['target']==original['leader']) or
          facts['decision_sequence']['gaps'],'同目标末次决策不符')
    measured=quantify(motion)
    for key in ('gap','speed','closing','lead'):
        check(all(original['stats'][key][k]==v for k,v in measured[key].items()),'对齐后的运动统计与实录不同')
    return dict(result,observed=observed.summary(),motion=measured,near_ms=original['first_near_ms'],
                speed_changes=changes,tail=tail,follow=follow,ego_stops=facts['stops'],
                before=original.get('before_change'),bend=original.get('phases'),series=digest(samples))


def inspect(path):
    v,ck,reports,_=load_reports(path)
    records=unique(ck['records'],'slot')
    data=[]
    for group in reports['九类专项']['S04']['groups']:
        cond=group['condition']
        if cond['clause'] not in CLAUSES:
            continue
        for item in group['slots']:
            if not (item.get('result') or {}).get('executed'):
                continue
            row=one(cond,item,records[item['slot']])
            data.append(row)
            print(row['slot'],row['algorithm'],row.get('follow',{}).get('samples'),flush=True)
    expected={i+j for i in FIRST for j in range(3)}
    check({r['slot'] for r in data if r['kind']=='original'}==expected,'尚缺跟车原始录制')
    return dict(source=v['source'],ledger=v['ledger'],snapshot=path.name,
                original=len(expected),kinds=dict(Counter(x['kind'] for x in data)),runs=data)


def fmt(x):
    return '—' if x is None else f'{x:.3f}'


def render(report):
    text=['# S04 跟车实测复核','',
          f"对应[关闭台账](../evidence/formal/checkpoint-R1-{report['source']}.json)和[逐项复算](follow-review.json)。"
          '按实收决策序号去重，断号重新分段，跟随目标必须是同一前车。取仿真时间并保留原判。',
          '','近距触发距离按实速乘 2 秒后限制在 0.6–2.5 m。该距离只用于核对触发。表中列出末 10 秒实测，并保留末 5、20 秒和各连续决策段的统计。'
          '缺少双方同速、实距平稳和有效同目标决策的共同证据时，稳定时刻与耗时保持待核。'
          '最后一段以首末回执计时，不能推定其间每一步都收到了新指令。','',
          '| 位置 | 条款 | 首次近距 / s | 实收跟随次数 | 最后一段跟随 / s | 段内最长回执间隔 / ms | 末次跟随距结束 / ms | 末 10 秒主车 / 前车均速 (m/s) | 平均净距 ± 标准差 (m) | 最小净距 / m |',
          '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in report['runs']:
        n=r['slot']
        prefix=f"| [{n}](review.html#slot={n}) | {r['category']} |"
        if 'omitted' in r:
            text.append(prefix+' — | — | — | — | — | 平台'+r['platform']+' | — | — |')
            continue
        near=None if r['near_ms'] is None else r['near_ms']/1000
        follow=r['follow']
        span=follow['spans'][-1] if follow['spans'] else {}
        final=f"{span['first']/1000:.2f}–{span['last']/1000:.2f}" if span else '—'
        tail=r['tail'].get('10')
        speed=gap='观察不足'
        if tail:
            speed=fmt(tail['speed']['mean'])+' / '+fmt(tail['lead']['mean'])
            gap=fmt(tail['gap']['mean'])+' ± '+fmt(tail['gap']['sd'])
        age=follow['last_age_ms']
        text.append(prefix+f" {fmt(near)} | {follow['samples']} | {final} | {span.get('max_gap_ms','—')} | "
                    f"{age if age is not None else '—'} | {speed} | {gap} | {fmt(r['motion']['gap']['minimum'])} |")
    text.extend(['','## 前车变速和主车实测加速度','',
                 '主车变速前已有同向加速度的情况单列。新起点取变速至下一次变速前首次从非同向切换到同向的实测步。'
                 '两者的时间差只说明先后，不能单凭同向变化归因于跟车指令。','',
                 '| 位置 | 前车实测变速 / s | 方向 | 上一步已同向 | 首个新同向起点与变速的间隔 / ms | 期间最小净距 / m |',
                 '|---|---:|---|---|---:|---:|'])
    for r in report['runs']:
        for event in r.get('speed_changes',[]):
            n=r['slot']
            direct='减速' if event['sign']<0 else '加速'
            delta=event['offset_ms']
            text.append(f"| [{n}](review.html#slot={n}) | {event['at']/1000:.2f} | {direct} | "
                        f"{'是' if event['already'] else '否'} | {delta if delta is not None else '未见'} | "
                        f"{fmt(event['measured']['gap']['minimum'])} |")
    return '\n'.join(text)+'\n'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('snapshot')
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+',args.snapshot),'快照名称不符')
    report=inspect(EVIDENCE/args.snapshot)
    for name,body in (('follow-review.json',json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2)+'\n'),
                      ('follow-review.md',render(report))):
        target=HERE/name
        if args.check:
            check(target.read_text()==body,name+' 与实录不同')
        else:
            target.write_text(body,encoding='utf-8')
