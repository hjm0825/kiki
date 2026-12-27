"""仅重核 4 个选样组的关闭凭证与关键帧索引。无实库、原始录制或仿真依赖。"""
import argparse
from collections import Counter
import hashlib
import json
from math import isclose
from pathlib import Path
import re

GROUPS={256:[4108],625:[4109],2740:list(range(4182,4194)),2833:[4209,4210]}
LABEL={'original':'原始','retest':'补测','diagnostic':'诊断'}
ANCESTRY={4183:[4182,2740],4185:[4184,2741],4193:[4186],4210:[4209,2833]}
ACTOR='3221225473'


def read(path):
    return json.loads(path.read_bytes())


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False,
                                     separators=(',',':')).encode()).hexdigest()


def check(value,msg):
    if not value:
        raise ValueError(msg)


def static(first,r,s,v):
    a=r['review']
    marks=a['frames']
    logs=a['logs']['first']
    line=logs['LP 窄通道停车']
    check(s['planner']==line and s['review']==marks and s['collision'] is False and
          s['trigger_ms']==[] and a['obstacle_event']['status']=='未触发' and
          r['outcome']['status']=='timeout' and a['independent_authorization']=='未通过',
          '停车日志、触发或授权状态错配')
    logged=re.search(r'\[NARROW_STOP\] blocked: passage_id=obstacle_map_narrow_passage, passable=0, '
        r'geometry=0, kinematic=1, need_stop=1, static_blocked=0, narrow_reason=2, '
        r'geometry_failure_xy=\(([0-9.]+),330\)',line['raw'])
    check(logged and 'received_perception=1' in logs['LD 收到对象和预测']['raw'] and
          'objects=1 prediction_points=101' in logs['LD 收到对象和预测']['raw'],'几何停车或输入回执变化')
    x=s['max_x_m']
    left=s['max_left_m']
    check(left<1.5 and (first!=625 or x<170) and a['road']['left']==1 and a['road']['right']==0,
          '触发截面或地图许可变化')
    low=a['final_low_since']
    check(marks['visible']==marks['forwarded']<marks['planner_stop']<=low==marks['stopped']-1000
          and marks['last']==marks['dispatch']+180000,'可见、转发、停车和观察窗不符')
    for key in ('planner_stop','stopped','last'):
        t=marks[key]
        row=a['samples'][str(t)]
        sample=v['samples'][str(t)]
        check(t==v['mapping']['review.'+key] and row['accepted'] is True and row['tracker']=='planner_stop'
              and row['ld']=='dynamic_skipped_detected_narrow' and row['speed']==sample['speed']
              and isclose(row['s']+130,sample['x'],abs_tol=1e-7)
              and (key=='planner_stop' or abs(sample['speed'])<=.05),'停车状态与回放不符')
    check(isclose(x,s['end_x_m']) and isclose(x,sample['x']),'终点与实测最远位置不同')
    return dict(marks=marks,low_ms=low,hold_ms=marks['last']-marks['stopped'],x_max=x,left_max=left,
                remaining_m=(1.5-left if first==256 else 170-x),geometry_x=float(logged[1]),
                clearance_lower_m=a['extrema']['clearance_lower_m']['value'],lp=line,
                ld=logs['LD 收到对象和预测'],independent_authorization=a['independent_authorization'])


def traffic(first,r,v,records):
    n=v['entry']['slot']
    a=r['review']
    d=a['details']
    i=d['interaction']
    stats=i['stats']
    gap=stats['gap']
    t=d['dispatch_ms']
    initial=d['milestones'][0]
    limit=2 if first==2740 else 5
    check(d['source_slots']==list(range(first,first+3)) and d['token']==v['token'] and
          [p['slot'] for p in d['ancestry']]==ANCESTRY.get(n,[]) and
          all(p['run_id']==records[p['slot']]['token'] and p['kind']==records[p['slot']]['kind']
              for p in d['ancestry']),'复测来源与原始组错配')
    check(initial['ms']==0 and isclose(initial['gap_m'],15,abs_tol=1e-7) and
          i['samples']==d['observed_frames']==1801 and d['last_ms']==90000 and
          stats['lead']['minimum']==stats['lead']['maximum']==.8 and i['actual_travel_m']==72
          and gap['n']==(90000-t)//50+1,'初态、邻车运动或数据区间不符')
    check(gap['min_ms']==t==i['first_ms']==v['mapping']['review.interaction.gap.min_ms']
          and v['samples'][str(t)]['x']==v['samples']['0']['x']
          and isclose(gap['minimum'],initial['gap_m']+.8*t/1000,abs_tol=1e-7)
          and gap['minimum']>limit,'交互统计最小值不在派发帧或与纵向运动不符')
    check(d['trigger_ms'] is None and i['first_shift'] is None and i['entered_lane'] is False
          and i['first_overlap'] is None and i['final_y']==3 and d['merge_stage']=='相邻车道',
          '出现触发、横移或入道反例')
    ld=d['ld']['first_matched_ld'][ACTOR]
    check(ld['status']=='已核对' and ld['ids']==[ACTOR] and a['checks']['lead_received'] is True
          and d['ld']['follow_transitions']==[] and d['missing_plan']==d['waiting_first_plan']+d['post_plan_gap']
          and (d.get('interrupted_at') is None)==(d['post_plan_gap']==0),'目标回执或规划缺帧有异')
    if first==2833:
        check(a['checks']['no_false_stop'] is (not d['stops']),'停车检查与实测分段不符')
    else:
        check(a['checks']['cut_in_response'] is False,'意外出现已切入响应')
    return dict(dispatch_ms=t,start_ms=d['started_ms'],initial_gap_m=initial['gap_m'],
                minimum_gap_m=gap['minimum'],minimum_ms=gap['min_ms'],remaining_m=gap['minimum']-limit,
                lead_m=i['actual_travel_m'],ld=ld,mean_speed=stats['speed']['mean'],target_peak=stats['target']['maximum'],
                first_missing_ms=d.get('interrupted_at'),missing_after=d['post_plan_gap'],stops=d['stops'],
                checks=a['checks'],ancestry=ANCESTRY.get(n,[]))


def stopped(doc,audit,v):
    check(audit['entry']==v['entry'] and audit['token']==doc['original']==v['token']
          and audit['frames']==doc['frame_count']==1801==audit['intervals']+1 and
          audit['violations']=={} and audit['unresolved']==[],'停派复算或身份不符')
    rows=doc['control_rejections']
    ms=[q['ms'] for q in rows]
    check(ms and ms==audit['rejected_in_motion_ms'] and all(
          v['samples'][str(q['ms'])]['speed']==q['speed'] and abs(q['speed'])>.05
          and q['command']['accepted'] is False and q['command']['brake']==1
          and q['command']['throttle']==0 for q in rows),'运动中拒控和制动记录不符')
    return dict(rejected_ms=ms,object_sweep_lower_m=audit['minimum']['object_'+ACTOR]['lower_m'],
                minimum_gap_m=None,trigger=None,shift=None)


def collect(root,source):
    check(re.fullmatch('s-q11-[a-z0-9_]{8}',source),'关闭来源名无效')
    e=root.parent/'evidence/formal'
    ck=read(e/f'checkpoint-R1-{source}.json')
    records={a['slot']:a for a in ck['records']}
    sel=read(root/'selection.json')
    groups={g['first']:g for g in sel['groups']}
    check(len(records)==len(ck['records']) and source==ck['source'] and ck['before_after_equal'] is True
          and not ck['services'] and not ck['pending_attempts'] and ck['batch']==sel['batch'],'关闭点或批次不符')
    early={q['slot']:q for g in read(root/'s01-s02-rechecks.json')['groups'] for q in g['positions']}
    replay_dir=root.parents[3]/'S/runs'/source/'verified'
    runs=[]
    for first,extras in GROUPS.items():
        group=groups[first]
        p=group['condition']['params']
        cid=group['cid']
        check(digest(group['condition'])==cid and group['slots']==list(range(first,first+3)),'条件摘要不符')
        if first<2740:
            check(p['obstacles'][0]['s_m']==(50 if first==256 else 40)
                  and p['borrow']=='左' and (first==256 or p['add']['front_gap_m']==10),
                  '静障位置、左借参数或增障距离变化')
        if first>=2740:
            check((p['gap_m'],p['speed_mps'],p['trigger_gap_m'],p['observe_s'])==(15,.8,2 if first==2740 else 5,90),
                  '邻车参数变化')
        for n in group['slots']+extras:
            c=records[n]
            doc=read(e/f'position-{n}.json')
            v=read(replay_dir/f'replay-{n}.json')
            entry=v['entry']
            campaign=entry['campaign']
            kind='original' if n<4027 else 'diagnostic' if 4186<=n<=4192 else 'retest'
            check(c['token']==v['token'] and c['kind']==campaign['kind']==kind and cid==campaign['cid']
                  and c['source']==entry['origin'] and campaign['batch']==ck['batch'] and
                  n==entry['slot']==campaign['slot'] and digest(v)==c['replay'] and
                  c['manifest_sha256']==entry['manifest'] and
                  c['archive_digest']==entry['archive']==doc['archive_sha256'] and
                  c['result_digest']==entry['result']==doc['result_sha256'],f'{n} 位置、回放或摘要错配')
            r=doc.get('result')
            row=dict(first=first,slot=n,kind=kind,token=v['token'],source=c['source'],result=c['result_digest'],
                     replay=c['replay'],platform=v['platform'],algorithm=v['algorithm'],
                     dx=v['samples'][str(v['mapping']['last'])]['x']-v['samples']['0']['x'])
            if r is None:
                check(n in (2740,2741,4182,4184,4186,4209) and doc['slot']==n and doc['source']==c['source']
                      and doc['platform']==doc['algorithm']==v['platform']==v['algorithm']=='证据不足','停派状态不符')
                row.update(stopped(doc,read(e/f'safety-{n}.json'),v))
            else:
                check(digest(r)==c['result_digest'] and r['condition']==cid and
                      r['run_id']==doc['run_id']==c['token'] and r['audit']=='verified' and r['locked'] is True and
                      r['triggered'] is False and r['platform']==v['platform']=='通过' and
                      r['algorithm']==v['algorithm']=='未触发' and
                      all(r['verdicts'][k]=='通过' for k in ('boundary','collision')),'原判、触发或安全状态变化')
                row['trigger']=False
                if first<2740:
                    s=early[n]
                    check(s['digest']==c['manifest_sha256'] and s['token']==c['token'] and s['source']==c['source']
                          and s['frames']==r['frame_count'],'静态复算来源不符')
                    row.update(static(first,r,s,v))
                else:
                    row.update(traffic(first,r,v,records))
            runs.append(row)
    check(len({r['token'] for r in runs})==len(runs)==28,'样本重复或数量不符')
    check(Counter(r['kind'] for r in runs)==dict(original=12,retest=9,diagnostic=7)
          and {r['slot'] for r in runs if r['trigger'] is None}=={2740,2741,4182,4184,4186,4209},
          '冻结位置范围变化，应重新审查')
    return dict(source=source,batch=ck['batch'],ledger=ck['sha256']['S/runs/tad-sim/batches.sqlite'],signed_off=False,runs=runs)


def render(data):
    rows=data['runs']
    stat=[r for r in rows if r['first']<2740]
    dyn=[r for r in rows if r['first']>=2740 and r['trigger'] is False]
    rejected=[r for r in rows if r['trigger'] is None]
    index={r['slot']:r for r in rows}
    check(index[4192]['missing_after']==0 and not index[4192]['stops'] and
          [len(index[k]['stops']) for k in (2833,2834,2835,4210)]==[3,1,0,1],
          '反例或停车条件发生变化')
    def slot(r):
        return f"[{r['slot']}](review.html#slot={r['slot']}) {LABEL[r['kind']]}"
    lines=['# 四组未触发与证据不足的位置复核','',
       f"关闭点 {data['source']}，批次 {data['batch']}。覆盖 12 次原始、7 次诊断和 9 次补测。"
       '22 次平台通过且事件未触发，6 次证据不足。保留全部原判，不能据此签认。时刻用仿真毫秒，长度用米。','',
       '## 静障组的实际停车','',
       '256 组需派发后实速大于 0.05 m/s、后轴相对起点 x=130 米的纵向位移小于 50 米且车身左缘偏移大于 1.5 米，才移除障碍。625 组需后轴首次越过 x=170 米横断线时横向偏移处于左车道（大于 1.5 米且不超过 4.5 米），才在车头前 10 米处增设障碍。'
       '下表分别列出距对应触发线仍差的距离。净距下界指车身与原障碍，和触发位置分列。','',
       '| 位置 | 首次可见及转发 | 首次匹配 planner_stop | 停稳确认 | 确认后至结束秒数 | 后轴最大 x | 左缘最大偏移 | 距触发线 | 净距下界 | 几何失败点 x |',
       '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in stat:
        m=r['marks']
        lines.append(f"| {slot(r)} | {m['visible']} | {m['planner_stop']} | {m['stopped']} | {r['hold_ms']/1000:.2f} | "
                     f"{r['x_max']:.6f} | {r['left_max']:.6f} | {r['remaining_m']:.6f} | "
                     f"{r['clearance_lower_m']:.3f} | {r['geometry_x']:.2f} |")
    lines+=['','8 份位置凭证均有 LD 收到 1 个对象与 101 个预测点的日志。LP 的 NARROW_STOP 写明 geometry=0、kinematic=1、need_stop=1、static_blocked=0、narrow_reason=2。按 P1 的 NarrowReason 枚举，2 表示连续障碍形成窄道这一分类。LP 在该条件下进入 HOLD_STOP。'
        '首个匹配停车、停稳和结束三处均见执行端接受控制、跟踪状态 planner_stop 和 LD 状态 dynamic_skipped_detected_narrow。'
        '实速绝对值连续不超过 0.05 m/s 满一秒确认停稳，此后至观察结束未重启运动。','',
        '证据能定位到窄道几何判断与持续停车。日志行没有直接给出与模拟帧一一对应的时钟。单个障碍为何被归类、左侧是否存在合规可行路径、最早减速的原因仍待核。地图的左借道标志为 1，独立借道授权记录为未通过。'
        '256 缺撤障后的感知与平稳回归，625 缺增障后的目标接收、制动和扫掠。原有停车不能验证这些动作。','',
        '## 相邻车道的纵向净距','',
        '2740 组须缩至 2 米才开始切入，2833 组须缩至 5 米才向车道线靠近并回正。邻车从仿真零时以 0.8 m/s 前进，初始纵向净距 15 米，90 秒共前进 72 米。'
        '表中最小值是派发至末帧间邻车后缘到主车最前角的纵向净距。14 次最小值均在派发帧，当时主车后轴位置仍与零时相同，数值逐次等于初始净距加邻车派发前行程。','',
        '| 位置 | 派发 | 主车起步 | 首次匹配 LD 帧 | 交互最小净距 | 距阈值仍差 | 主车后轴纵移 | 平均实速 m/s | 首份有效规划后无有效规划帧数 | 停稳 → 恢复 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for r in dyn:
        stops='、'.join(f"{v['confirmed_ms']} → {v.get('resume_ms','—')}" for v in r['stops']) or '—'
        lines.append(f"| {slot(r)} | {r['dispatch_ms']} | {r['start_ms']} | {r['ld']['frame_ms']} | "
                     f"{r['minimum_gap_m']:.3f} | {r['remaining_m']:.3f} | {r['dx']:.3f} | "
                     f"{r['mean_speed']:.3f} | {r['missing_after']} | {stops} |")
    lines+=['',f"14 次均有对应邻车的 LD 输入回执，未出现横移、入道或跟随切换记录。"
        f"主车纵移 {min(v['dx'] for v in dyn):.3f} 至 {max(v['dx'] for v in dyn):.3f} 米。"
        '不能仅凭末帧间距排除途中曾达到阈值，此处另核全部交互帧的最小值和触发记录。','',
        '4192 首份有效规划后无缺帧、无停稳段，仍未触发。规划缺失或停车无法解释全部未触发。'
        '2833、2834、4210 的 no_false_stop 为假，判据仅检查有无停稳段。2835 无停稳段。均未发生靠线，不能归因为靠线导致误制动，也不能据此断定不会误制动。'
        '2740 组未覆盖切入后的避碰、紧急处置或跟随切换。实际规划中断与各次停车的具体原因仍待核。','',
        '## 证据不足的六次运动拒控','',
        '| 位置 | 主车后轴纵移 | 运动拒控时刻 | 对象扫掠净距下界 | 纵向最小值、触发与横移 |',
        '|---|---:|---|---:|---|']
    for r in rejected:
        times='、'.join(map(str,r['rejected_ms']))
        lines.append(f"| {slot(r)} | {r['dx']:.3f} | {times} | {r['object_sweep_lower_m']:.3f} | 未知 |")
    lines+=['','上述时刻记录拒控并执行全制动。停派安全复算未列违规或未决区间。'
        '对象扫掠净距下界与触发脚本的纵向净距定义不同。上表“未知”指原判未给出该项。'
        '另查[完整录制逐帧复算](merge-interval.md)，按仿真起点与任务派发分别计算纵向净距。几何重算无法补写目标回执。','',
        '## 复测与核查边界','',
        '256 组原条件补测 4108，625 组补测 4109。2740 组诊断位置为 4186 至 4192，含停派的 4186。另据各终点实录的来源记录核对下列链。','']
    for n in ANCESTRY:
        lines.append('- '+' → '.join(slot(index[k]) for k in [*reversed(index[n]['ancestry']),n]))
    lines+=['','保持冻结的车速、截面、间距、观察期和接入范围。补测单列，无事件时不得改判事件后的能力。'
         '若后续要定位机制，先复核同一运行的 LD 几何输入和候选路径，或按车体时序核对规划有效性、执行回执与停车。'
         '停派原判与几何旁证分别保存。','',
         '数据取自关闭点清单、位置凭证、停派安全复算、s01-s02-rechecks.json 与同一关闭来源下 verified/replay-位置号.json。'
         '逐次运行号、来源、日志行和结果摘要见[逐次数据](trigger-context.json)。仅重核小型凭证，未重新读取原始录制。'
         '代码对照 P1 的 common_types.hpp 第 147 行与 local_path_planner.cpp 第 10365 行，以及 S 的 formal_obstacle_review.py、formal_review.py、formal_merge.py、representative_interaction.py 和 representative_obligations.py。','']
    return '\n'.join(lines)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--representative',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--out',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    data=collect(args.representative.resolve(),args.source)
    for ext,text in [('json',json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n'),('md',render(data))]:
        path=args.out/('trigger-context.'+ext)
        if args.save:
            path.write_text(text,encoding='utf8')
        check(path.read_text(encoding='utf8')==text,'与复核材料不同 '+str(path))
    print(data['source'],len(data['runs']),Counter(v['kind'] for v in data['runs']))
