"""在 review_index.build 已核对的关闭快照上补查同条件对照与 654 的实收控制。只读。"""
from collections import Counter, defaultdict
from math import hypot, isclose

from lease_context import controls
from review_index import KINDS, check, digest, unique


def window654(row, run, packet):
    check(packet['slot'] == row['slot'] == run['slot'] == 654
          and row['cid'] == packet['condition'] and row['origin'] == packet['source']
          and packet['token'] == row['token'] == run['token'], '654 报文身份不一致')
    result = controls(packet)
    frames = {f['ms']: f for f in packet['frames']}
    check(len(run['motion']) == 1 and len(frames) == 13, '654 需重新划定复核范围')
    span, = run['motion']
    for q in (span['before'], *span['denied'], span['after']):
        frame = frames[q['ms']]
        check(q['task'] == row['token']+'/1' and q['accel'] == frame['acceleration']
              and all(q[k] == frame[k] for k in ('control','speed','x','y','tracker')),
              '654 报文和控制时效检查错位')
    check(result['denied_ms'] == [q['ms'] for q in span['denied']] == [69100,69150,69200]
          and span['denied'][0]['control']['lease_age']['wall_only_expired']
          and all(q['control']['lease_age']['confirming_renewal'] for q in span['denied'][1:])
          and span['before']['speed'] > .05 and all(q['speed'] == 0 for q in span['denied']),
          '654 拒控与速度变化不符')
    applied = []
    for t, f in frames.items():
        c = f['control']
        if c['accepted']:
            pair = packet['requests'][str(c['sequence'])]
            state = pair['tracker']
            check(c['sdk_source_ms'] == pair['command']['stamp_ms']
                  and isclose(state['sim_time']*1000-1000, c['sdk_source_ms'], abs_tol=1e-5),
                  '654 指令和同号跟踪状态来源时刻不一致')
            if t > result['denied_ms'][-1]:
                applied.append((t,c,state))
    accepted = applied[0][0]
    driven = next(t for t,c,_ in applied if c['throttle']>0)
    faster = next(t for t,_,_ in applied if abs(frames[t]['speed'])>.05)
    delayed = [(t,c['sequence'],st['ms']) for t,c,st in applied
               if c['throttle']>0 and frames[t]['tracker']=='no_task_lease'
               and st['reason']=='tracking' and st['ms']>t]
    check((accepted,driven,faster)==(69250,69350,69500)
          and all(c['brake']==1 and c['throttle']==0 for t,c,_ in applied if t<driven)
          and delayed==[(69350,1417,69450),(69400,1420,69450)], '654 需重查接受、给油及状态到账时序')
    check(result['digest']=='780058d6bc93e2ffbfbb1400cab5830433f044e291df9c946c750c38d6bec0bb',
          '654 已复核的独立报文摘录有变化')
    return dict(result,accepted=accepted,driven=driven,faster=faster,delayed=delayed,
                before=span['before']['speed'],age=span['denied'][0]['control']['lease_age'])


def intervals(run):
    motion = run['motion']
    check(run['spans'] >= len(motion), '拒控区间计数有误')
    times = []
    for m in motion:
        points = [m['before'], *m['denied']]
        moving, braked = [], []
        for a,b in zip(points,points[1:]):
            check(b['ms']==a['ms']+50 and not b['control']['accepted'], '拒控区间缺帧或误计')
            if abs(b['speed']) > .05:
                moving.append(b['ms'])
            elif abs(a['speed']) > .05:
                braked.append(dict(ms=b['ms'],travel_m=hypot(b['x']-a['x'],b['y']-a['y'])))
        check((moving or braked) and moving==m['moving'] and braked==m['braked'], '拒控跨速阈值分类有误')
        times.append((points[1]['ms'], points[-1]['ms']))
    stale = [(s['first'],s['last']) for s in run['stale'] if s['moving']]
    return times, stale


def compare(data, lease):
    rows = unique([r for r in data['rows'] if 'token' in r], 'slot')
    runs = unique(lease['runs'], 'slot')
    check(data['source']==lease['source'] and rows.keys()==runs.keys()
          and lease['frames']==sum(q['frames'] for q in runs.values())
          and lease['kinds']==dict(Counter(q['kind'] for q in runs.values())), '关闭来源或位置计数有误')
    groups = defaultdict(list)
    affected = {}
    for n,q in runs.items():
        r = rows[n]
        check(q['source']==r['origin'] and q['token']==r['token'] and KINDS[q['kind']]==r['kind']
              and q['frames']==r['count'] and q['platform']==r['platform']
              and q['algorithm']==r['status'], f'{n} 原判或来源变化')
        groups[r['cid']].append(n)
        times, stale = intervals(q)
        if times or stale:
            affected[n] = dict(first=r['first'], halt=bool(q['halt']), denied=times, stale=stale)
    for key,flag in (('moving', lambda n: any(m['moving'] for m in runs[n]['motion'])),
                     ('braked', lambda n: any(m['braked'] for m in runs[n]['motion'])),
                     ('stale_motion', lambda n: affected[n]['stale']),
                     ('investigate', lambda n: not affected[n]['halt'])):
        check(sorted(lease[key])==sorted(n for n in affected if flag(n)), f'{key} 位置清单不完整')
    for n,record in affected.items():
        row=rows[n]
        valid=[i for i in groups[row['cid']] if i!=n and runs[i]['platform']=='通过'
               and not rows[i]['drift'] and not runs[i]['halt']]
        clean=[i for i in valid if not runs[i]['spans'] and not runs[i]['stale']]
        record.update(comparison=sorted(i for i in clean if rows[i]['triggered'] is True),
                      untriggered=sorted(i for i in clean if rows[i]['triggered'] is False),
                      valid=len(valid), triggered=sum(rows[i]['triggered'] is True for i in valid))
        if not record['halt']:
            check(record['comparison']==sorted(row['lease_review']['comparison']),
                  f'{n} 与复核入口的对照不一致')
    return affected


def render(data,lease,packet):
    affected = compare(data,lease)
    row = next(r for r in data['rows'] if r['slot']==654)
    case = window654(row,next(q for q in lease['runs'] if q['slot']==654),packet)
    check(654 in affected and not affected[654]['halt'], '654 需重查停派身份')
    missing = {n:r for n,r in affected.items() if not r['comparison']}
    def refs(nums):
        return '、'.join(f'[{k}](review.html#slot={k})' for k in nums) or '无'
    def spans(r):
        return '，'.join(f'{label} {a}–{b}' for label,items in [('拒控',r['denied']),('状态过期',r['stale'])]
                        for a,b in items)
    kinds = {r['slot']:r['kind'] for r in data['rows']}
    by_kind = '，'.join(k+' '+refs(nums) for k in KINDS.values()
                        if (nums:=[n for n in affected[654]['comparison'] if kinds[n]==k]))
    out = [
        '## 运动相关控制时效与同条件对照','',
        f"按[关闭来源 {lease['source']}](lease-{lease['source']}.json)核查 {len(lease['runs'])} 次实跑。"
        f"{len(affected)} 次涉及运动中的拒控或帧末状态过期，其中 {sum(r['halt'] for r in affected.values())} 次已停派。"
        f"拒控共 {sum(len(r['denied']) for r in affected.values())} 段，状态过期共 {sum(len(r['stale']) for r in affected.values())} 段，两类时段可重合。"
        '同条件对照需平台有效、无漂移、未停派、实际触发，整次无已记录的拒控时段和状态过期。保留原判与原始、补测、诊断身份。','',
        f"[654](review.html#slot=654) 的[控制报文](control-654-68900-69500.json)显示，69.100–69.200 秒连续三步拒控，首步授权墙钟年龄为 {case['age']['wall_ms']:.3f} 毫秒，"
        f"仿真年龄为 {case['age']['sim_ms']:.0f} 毫秒。车速从 {case['before']:.5f} 米/秒降至零，三步共移动 {case['denied_displacement_m']*1000:.3f} 毫米。"
        '69.250 秒恢复接受控制，连续两步全制动。69.350、69.400 秒已给油，帧末摘要仍为 no_task_lease。'
        '对应的 1417、1420 号跟踪状态在 69.450 秒才收到，均为 tracking。69.500 秒车速才超过 0.05 米/秒。'
        '此次连续低速仅覆盖 69.100–69.450 秒，不满一秒。[窄道复算](narrow-review.md)所列首次停稳在 67.400 秒，早于本次拒控。'
        '这段保护动作不能证明 P1 自主停车、恢复或未授权驱动，也不足以解释整次超时。'
        f"同条件对照为 {by_kind or '无'}。",'',
        f"无合格已触发对照的记录涉及 {len(set(r['first'] for r in missing.values()))} 组、{len(missing)} 个位置。"
        '未触发记录仅用于核对触发条件，不能验证触发后的表现。','',
        '| 组首 | 位置 | 已停派 | 受影响区间（毫秒） | 其他有效记录中已触发 / 全部 | 无上述异常的有效未触发记录 |',
        '|---|---|---|---|---|---|']
    for n,r in sorted(missing.items(),key=lambda x:(x[1]['first'],x[0])):
        out.append(f"| {r['first']} | {refs([n])} | {'是' if r['halt'] else '否'} | {spans(r)} | "
                   f"{r['triggered']} / {r['valid']} | {refs(r['untriggered'])} |")
    return '\n'.join(out)+'\n'
