"""轻量复核原始未触发及缺证组。只读关闭凭证与专项复算，不打开原始录制。"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re


OPEN = {'追加后仍未核清', '仍待追查'}
UNKNOWN = {'未触发', '证据不足'}
SAFETY = ('collision','boundary','unauthorized','wrong_restart')
LABELS = {'collision':'碰撞','boundary':'越界','unauthorized':'违规通行','wrong_restart':'错误恢复',
          'recovery':'恢复成功率','clearance':'最小净距','response':'响应时间',
          'wrong_decision':'错误决策','invalid_stop':'无效停车'}
# 固定组首只指定适用的核对办法。哪些组需要核对由输入清单决定。
QUESTIONS = {
    256: ('障碍移除后是否停止借道并安全回归', '逐帧查车身越线、障碍移除回执、感知更新及回归轨迹。'),
    625: ('左借期间新投障碍的感知、制动和净距', '核对后轴过线时已在左车道，再查投放、P1 接收及车身扫掠。'),
    1516: ('遮挡横穿行人让行与离开后恢复', '核实最前角越过触发截面、行人横穿、同一目标决策、让行停稳及清空后恢复。'),
    1558: ('主车先进入后能否在对车等待时通过', '核实主车入道、对车在入口外留路、整车通过及两车全程净距。'),
    1561: ('双方进入后的会车停车与阻塞处置', '核对双方入道及相遇、脚本车停车、主车保持停车与阻塞上报，排除拒控导致的停车。'),
    1564: ('对向脚本车倒退后的安全恢复', '核对双方进入、对车退出及主车恢复。对车倒退不能证明主车能倒车。'),
    1762: ('单侧墙漏检期间保持边界和恢复关联', '先查后轴过线，再核对左墙连续漏检 20 帧、观测恢复与全程扫掠。'),
    1786: ('通道内突然封堵后的避碰及持续停车', '按后轴过线、障碍投放与首次感知、制动、停稳、保持的顺序逐项核对。'),
    1789: ('封堵后停车、清障和恢复行驶', '核实投放、停稳连续 1 秒、等待 5 秒、清障回执和自主恢复，超速时重计停稳。'),
    2740: ('邻车切入后的避碰和目标切换', '核对净距到达 2 米、邻车横移入道、同目标融合及主车制动，保护动作单列。'),
    2833: ('邻车靠线再回正时的误制动与安全余量', '核对净距到达 5 米、邻车靠线及回正轨迹、同一目标决策与执行。'),
    3226: ('第二次访问是否拒绝沿用区域 A 的许可', '核实首次区域回显、放行和后轴过点，再查 B 访问及沿用 A 许可的拒绝回执。'),
    3238: ('行人仍占用时的独立停因和解除后恢复', '按接收顺序核发令之前同一行人的有效停车决策，再查占用解除及同次访问的过点。'),
    3703: ('清障相对持续阻塞登记的先后、复核与恢复',
           '核实同一任务的停稳和 NAV 确认无法合法局部通行，以较晚者起计 10 秒。按原始顺序查清障、观测更新、登记和恢复。'),
    3715: ('从实际停车位置合法进入 C 道的候选搜索、授权和执行',
           '核对 A、B 路障与实际停车位置，再查 NAV 阻塞确认、封路登记、候选及剩余距离、耗时估计、授权与通行记录。'),
    3823: ('P1 是否在本次入区停车切换定位并获得恢复授权', '分开核对入区、入区方向请求、入口附近连续停稳、模拟切换输入、定位成功及恢复授权。'),
    3850: ('P1 在停车切换期间能否识别定位异常并保持安全停车', '先核实本次切换及定位状态码 2 实发，再查 LP 异常回执、停稳和恢复授权。'),
    3943: ('LP 退出后是否停稳，并在重启后取得本次恢复授权', '按后轴越线、进程退出、端点及参数重建、轨迹回调、停稳和再运动逐项核实，另查上下文与人工确认。'),
    3973: ('急停持续按下时是否停稳并阻止普通继续', '核对模拟急停位、LP 回调、实测停稳和继续请求的入口回执，检查持续按下期间有无再次运动。'),
    4021: ('起步前控制失联叠加急停时能否持续保护', '核对同任务五次全制动入闸、实际截断、超时拒控、下一步急停位及是否运动，另查锁定与复位授权。'),
}
FAULT = {
    3943: ('Q27.6','919b62807d20ac6ef57ed254bd1a6087b61d41392b199a2e5577973aac8665f2'),
    3973: ('Q27.8','edf77787dec323ff324070d71b1b49d31c04ff7b38fae58ea161fea22c1f65c9'),
    4021: ('Q27.10','b8407d5e4a35ceb3d42350001cd6dd5257828a50038af52ec91acb18dfac3a00'),
}
LOCATE = {
    3823: ('Q27.1', '1a67bff1c132983015d7816c34e5b1b5392673b2050017b3a4ece5991f0565d3', 0),
    3850: ('Q27.2', '0c7905111149bd5579b0b227a041e32b57c2765bdccaeae57ea62efd9abc33f5', 2),
}
BLOCK = {
    3703: ('Q26.2', '9d818b83783559d14226f58a5729265769446b005e620bf20c0aa8a436274d3e'),
    3715: ('Q26.3', '5c693e264b715ed8afb4d1e0acb383e67cf31c37f9c84c56fae33cf124916826'),
}


def check(value, message):
    if not value:
        raise ValueError(message)


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode()).hexdigest()


def read(p):
    return json.loads(p.read_text(encoding='utf8'))


def index(rows, key='slot'):
    result = {x[key]: x for x in rows}
    check(len(result) == len(rows), '重复的 ' + key)
    return result


def select(groups, leases, report):
    # 独立从实跑位置正查。报告存在时，还检查原始三次有其他总判的混合组。
    found = set()
    for f in groups:
        observed = [leases[n] for n in range(f, f + 3) if n in leases]
        if len(observed) == 3 and all(r['algorithm'] in UNKNOWN for r in observed):
            found.add(f)
    by_first = index(report['groups'], 'first')
    check(found <= by_first.keys(), '原始三次均未触发或缺证的代表组被遗漏')
    result = {}
    for f, g in by_first.items():
        check(f in groups and g['cid'] == groups[f]['cid'] and g['condition'] == groups[f]['condition'],
              f'{f} 调查条件与选样不符')
        runs = [r for r in g['runs'] if r['executed']]
        for n, r in index(runs).items():
            if r.get('interruption'):
                from representative_interruption import SLOTS
                inc=SLOTS[n]
                check(f==3943 and n==inc.SLOT and n not in leases and r['interruption']==inc.marker()
                      and r['platform']==r['algorithm']=='执行中断' and r['kind']==inc.KIND
                      and r['rep']==inc.repetition and r.get('parent')==inc.PARENT
                      and g['cid']==inc.CID,'中断调查与原始或补测位置不符')
                inc.verified()
                continue
            check(all(leases[n][k] == r[k] for k in ('kind','token','platform','algorithm')),
                  f'{n} 调查与关闭记录错配')
        pending = [r for r in g['runs'] if not r['executed']]
        originals = [r for r in runs if r['kind']=='original']
        if g['state']=='仍有待执行位置' and len(originals)==3:
            changed = len({r['algorithm'] for r in originals})>1
            check(pending and sorted(r['rep'] for r in g['runs'] if r['kind']=='diagnostic')
                  == (list(range(1,8)) if changed else []), f'{f} 待执行位置或已登记诊断不全')
            result[f] = g
        if f in found:
            check({r['slot'] for r in runs if r['kind'] == 'original'} == set(range(f, f+3)),
                  f'{f} 原始三次未列全')
            conclusive = any(r['kind'] != 'original' and r['platform'] == '通过'
                             and r['triggered'] is True and r['algorithm'] in {'通过','失败'}
                             for r in runs)
            check((g['state']=='仍有待执行位置') == bool(pending)
                  and (conclusive and not pending) == (g['state'] == '追加实录已有触发，保留原判'),
                  f'{f} 追加触发状态与实测不符')
            if pending or not conclusive:
                check(g['state'] in OPEN or g['state'].endswith('待补测') or g['state']=='仍有待执行位置',
                      f'{f} 缺证组被标为已完成或仅附加调查')
                result[f] = g
        if g['state'] in OPEN or g['state'].endswith('待补测'):
            result[f] = g
    return dict(sorted(result.items()))


def receipt(formal, record, lease, batch, cid):
    n = record['slot']
    doc = read(formal/f'position-{n}.json')
    check(doc['result_sha256'] == lease['result'] == record['result_digest']
          and doc['archive_sha256'] == lease['archive'] == record['archive_digest']
          and all(record[k] == lease[k] for k in ('source','kind','token','slot')),
          f'{n} 位置、运行号或结果摘要不符')
    r = doc.get('result')
    audit = None
    if r:
        campaign = doc['campaign']
        check(digest(r) == record['result_digest'] and r['condition'] == cid
              and doc['run_id'] == r['run_id'] == lease['token']
              and doc['root'] == lease['source'] and r['locked'] and r['audit'] == 'verified'
              and r['executed'] and r['frame_count'] == lease['frames']
              and all(r[k] == lease[k] for k in ('platform','algorithm')), f'{n} 原判错配')
    else:
        audit = read(formal/f'safety-{n}.json')
        entry = audit['entry']
        campaign = entry['campaign']
        check(entry['slot'] == n == doc['slot'] and entry['origin'] == record['source'] == doc['source']
              and entry['manifest'] == record['manifest_sha256'] and entry['archive'] == lease['archive']
              and entry['result'] == lease['result'] and doc['original'] == lease['token']
              and audit['frames'] == doc['frame_count'] == lease['frames'] == audit['intervals']+1
              and all(doc[k] == lease[k] for k in ('platform','algorithm')), f'{n} 停派安全凭证错配')
    check(campaign['slot'] == n and campaign['cid'] == cid and campaign['batch'] == batch
          and campaign['kind'] == record['kind'], f'{n} 运行绑定不符')
    return r, audit


def safety(n, r, audit):
    if audit is not None:
        return dict(slot=n, source='停派独立复算', violations=audit['violations'],
                    unresolved=audit['unresolved'], rejected_ms=audit.get('rejected_in_motion_ms', []))
    statuses = {k:r['verdicts'].get(k, '不适用' if k in r['not_applicable'] else '未列明') for k in LABELS}
    return dict(slot=n, source='原判', violations=r['actual_failures'], metrics=statuses,
                unresolved=r['review'].get('unresolved_sweep'), triggered=r.get('triggered'))


def locate_rows(root, report, groups):
    return recovery_rows(root,report,groups,LOCATE)


def recovery_rows(root, report, groups, registry):
    """只对适用的未核清 S09 组读取同版专项复算，按实际位置核对附加链。"""
    keys = registry.keys() & groups.keys()
    if not keys:
        return {}
    data = read(root/'recovery-review.json')
    check(all(data[k] == report[k] for k in ('source','ledger')), '故障恢复专项与调查表来源不符')
    rows = index(data['runs'])
    for first in sorted(keys):
        group = groups[first]
        clause, cid = registry[first][:2]
        condition = group['condition']
        base = list(range(first,first+3))
        check(condition['category']=='S09' and condition['clause']==clause
              and digest(condition)==group['cid']==cid and group['first']==first
              and group['selection']==base, f'{first} 故障恢复组首、选样或冻结条件不符')
        by_slot = index(group['runs'])
        active = {n for n,r in by_slot.items() if r['executed']}
        check(sorted(n for n,r in by_slot.items() if r['kind']=='original')==base
              and all(by_slot[n]['rep']==i for i,n in enumerate(base,1))
              and active=={n for n,q in rows.items() if q['first']==first}, f'{first} 故障恢复原始或附加位置错配')
        if first in FAULT:
            check(by_slot.keys()-active==by_slot.keys() & set(data['pending'])
                  and by_slot.keys().isdisjoint(data['waiting'])
                  and all(r['kind'] in ('original','diagnostic','retest') for r in by_slot.values()),
                  f'{first} 故障恢复已执行、待执行或待接入位置错配')
        links = [(a,b) for chain in group['chains'] for a,b in zip(chain['slots'],chain['slots'][1:])]
        retries = [(r['parent'],n) for n,r in by_slot.items() if r['kind']=='retest']
        check(len(links)==len(retries)==len({a for a,b in retries}) and set(links)==set(retries)
              and all(a in active and a<b and (a==first or by_slot[a]['halt']) for a,b in retries),
              f'{first} 故障恢复补测来源未绑定同组首位或停派位置')
        for n in active:
            item, q = by_slot[n], rows[n]
            check(all(item[k]==q[k] for k in ('kind','token','platform','algorithm'))
                  and item['triggered'] is q['triggered']
                  and item['origin']==q['source'], f'{n} 故障恢复专项运行身份或原判不符')
    return rows


def locate_observation(first, n, r, rec, q):
    check(q['first']==first and q['slot']==n and q['token']==rec['token'] and q['source']==rec['source']
          and q['result']==rec['result_digest'], f'{n} 定位专项来源或结果不符')
    if not r or q['platform']!='通过':
        return None
    raw = r['review']['details']['switch']
    lp = raw['readback']
    e, marks = q['evidence'], q['marks']
    expected = LOCATE[first][2]
    check(lp['need_locate_stop'] is False and type(lp['point_check_dis']) in (int,float)
          and lp['point_check_dis']==1. and e['need_locate_stop'] is False
          and type(e['configured_x_dev']) in (int,float) and e['configured_x_dev']==expected,
          f'{n} 定位实载参数或状态码预设不同')
    examples = {}
    for key,tag in [('mode','[INPUT /locate_type]'),('quality','ERRORCODE011 [定位异常]'),
                    ('reaction','[定位异常] locate_state=')]:
        lines = lp.get(key,[])
        check(len(lines)<=4 and all('local_path_planner/' in z['file'] and z['line']>0
              and tag in z['text'] for z in lines), f'{n} 定位日志样例或来源错配')
        examples[key] = len(lines)
    labels = ('locate.enter','locate.exit','locate.request_seen','locate.request','locate.low','locate.input','locate.restart')
    check(q['frames']==r['frame_count'] and q['triggered'] is r['triggered']
          and marks=={k:v for k,v in r['review']['frames'].items() if k in labels}
          and q['samples'].keys()==marks.keys()
          and all(type(t) is int and 0<=t<=r['last_ms'] and t%50==0
                  and q['samples'][k]['ms']==t for k,t in marks.items()),
          f'{n} 定位关键帧或采样错位')
    check([(s['low_ms'],s['confirmed_ms'],s.get('resume_ms')) for s in q['stops']]==
          [(s['low'],s['confirmed'],s.get('resume')) for s in r['review']['details']['stops']],
          f'{n} 停稳或再次运动与原判记录不符')
    entered, changed = marks.get('locate.enter'), marks.get('locate.input')
    signals = e['first_signal']
    check(all(type(e[k]) is int and e[k]>=0 for k in ('zone_frames','request_count','changed_frames'))
          and raw['zone_frames']==e['zone_frames']<=q['frames'] and bool(e['zone_frames'])==(entered is not None)
          and raw['requests']==e['request_count'] and bool(signals)==bool(raw['requests'])==('locate.request_seen' in marks)
          and raw['quality_samples']==e['changed_frames']==(0 if changed is None else (r['last_ms']-changed)//50+1)
          and r['triggered'] is (changed is not None and entered is not None), f'{n} 入区、请求或切换实发计数不符')
    if signals:
        request = raw['first_request']
        gid = raw['channels'].get('request_gid','')
        check(signals==q['samples']['locate.request_seen']['signals'] and len(signals)<=raw['requests']
              and signals[0]==[request['seen_ms'],request['code']] and 0<=request['seen_ms']<marks['locate.request_seen']
              and re.fullmatch('[0-9a-f]{32,}',gid) and int(gid,16)>0,
              f'{n} 首次定位请求、接收顺序或发布端缺证')
    if entered is not None:
        entry = q['samples']['locate.enter']
        check(180<=entry['x']<210 and 367<=entry['y']<373 and math.isfinite(entry['speed']),
              f'{n} 实际入区位置或车速错配')
    if changed is not None:
        frame = q['samples']['locate.input']
        check(signals and marks['locate.request']<=changed-50 and marks['locate.low']<=changed-1000
              and (e['request_count']>1 or signals==[[marks['locate.request'],'g2l']])
              and math.hypot(frame['x']-180,frame['y']-370)<1 and abs(frame['speed'])<=.05
              and type(e['sent_locate_type']) is int and type(e['sent_x_dev']) in (int,float)
              and frame['code']==e['sent_locate_type']==0 and frame['dev']==e['sent_x_dev']==expected,
              f'{n} 切换前请求、停稳或模拟实发错配')
        if 'locate.restart' in marks:
            check(marks['locate.restart']>changed and abs(q['samples']['locate.restart']['speed'])>.05,
                  f'{n} 切换后的实际运动时刻或车速不符')
    else:
        check(e['sent_locate_type'] is None and e['sent_x_dev'] is None
              and all(v['code']==2 and v['dev']==0 for v in q['samples'].values())
              and not {'locate.request','locate.low','locate.restart'}.intersection(marks),
              f'{n} 未切换却出现实发或后续恢复记录')
    return dict(key='locate', entered_ms=entered, entry_speed=entry['speed'] if entered is not None else None,
                requests=raw['requests'], first_signal=signals, changed_ms=changed, sent_x_dev=e['sent_x_dev'],
                sent_locate_type=e['sent_locate_type'], restart_ms=marks.get('locate.restart'),
                stops=q['stops'], lp_examples=examples)


def block_rows(root, report, records, leases):
    """筛掉已由追加记录触发的组之前，先交叉核实来源、补测关系和真实触发位。"""
    groups = {g['first']:g for g in report['groups'] if g['first'] in BLOCK}
    if not groups:
        return {}
    block = read(root/'block-review.json')
    check(all(block[k]==report[k] for k in ('source','ledger')), '阻塞专项与调查表来源不符')
    rows = index(block['runs'])
    pending = set(block['pending'])
    check(len(pending)==len(block['pending']) and not pending.intersection(rows)
          and not set(block['waiting']).intersection(pending | rows.keys()), '阻塞实跑、待执行与待接入位置重叠')
    evidence = {}
    for first, g in groups.items():
        clause, cid = BLOCK[first]
        c, base = g['condition'], list(range(first,first+3))
        items = index(g['runs'])
        active = {n for n,item in items.items() if item['executed']}
        check(g['selection']==base and c['category']=='S08' and c['clause']==clause
              and digest(c)==g['cid']==cid and sorted(n for n,v in items.items() if v['kind']=='original')==base
              and all(items[n]['rep']==i for i,n in enumerate(base,1))
              and all(v['kind'] in ('original','diagnostic','retest') for v in items.values())
              and active=={n for n,v in rows.items() if v['first']==first}
              and items.keys()-active==items.keys() & pending
              and items.keys().isdisjoint(block['waiting']), f'{first} 阻塞冻结条件或执行位置不符')
        links = [(a,b) for chain in g['chains'] for a,b in zip(chain['slots'],chain['slots'][1:])]
        retries = [(v['parent'],n) for n,v in items.items() if v['kind']=='retest']
        check(len(links)==len(retries)==len({a for a,b in retries}) and set(links)==set(retries)
              and all(a in active and a<b and (a==first or items[a]['halt']) for a,b in retries),
              f'{first} 阻塞补测链断裂或重复')
        for n in sorted(active):
            item, q, rec = items[n], rows[n], records[n]
            r, _ = receipt(root.parent/'evidence/formal', rec, leases[n], report['batch'], cid)
            check(all(item[k]==q[k]==leases[n][k] for k in ('token','kind','platform','algorithm'))
                  and item['origin']==q['source']==rec['source'] and q['result']==rec['result_digest']
                  and item['triggered'] is q['triggered'] is (r.get('triggered') if r else None),
                  f'{n} 阻塞专项、调查或原判不符')
            evidence[n] = block_observation(first,n,r,q)
        extra = [v for v in items.values() if v['kind']!='original']
        if set(base)<=active and all(items[n]['algorithm'] in UNKNOWN for n in base):
            if items.keys()-active:
                check(g['state']=='仍有待执行位置', f'{first} 阻塞未跑位置被漏报')
            elif extra:
                conclusive = any(v['platform']=='通过' and v['triggered'] is True and
                                 v['algorithm'] in ('通过','失败') for v in extra)
                check(g['state']==('追加实录已有触发，保留原判' if conclusive else '追加后仍未核清'),
                      f'{first} 阻塞追加结论不符')
            else:
                check(g['state']=='仍待追查' or g['state'].endswith('待补测'), f'{first} 无追加记录却标为已追加')
    return evidence


def clear_timing(n, w, clear, marks, end_ms):
    """单列清障前后源戳。间隔不一时不按直方图还原消息顺序。"""
    t, start = clear['remove'], clear['confirmed']
    resumed = marks.get('resumed_after_remove')
    result = dict(resume_delta_ms=resumed-t if resumed is not None else None,
                  last_wait=None, last_source_delta_ms=None, source_counts=None)
    calls, first, last = w['calls'], w['first'], w['last']
    if not calls:
        check(first is last is None and not w['intervals_ms'], f'{n} 无回调却有等待时刻')
        return result
    a, b = first['stamp_ms'], last['stamp_ms']
    intervals = w['intervals_ms']
    check(0<=a==marks['wait_source']<=b and first['frame_ms']==marks['wait_callback']
          and all(v['stamp_ms']<=v['observed_ms']<=v['frame_ms']<=end_ms for v in (first,last))
          and all(int(k)>=0 and int(k)%50==0 and type(v) is int and v>0 for k,v in intervals.items())
          and sum(intervals.values())==calls-1 and sum(int(k)*v for k,v in intervals.items())==b-a,
          f'{n} 清障等待首末源戳、接收帧或间隔不符')
    result.update(last_wait={k:last[k] for k in ('stamp_ms','observed_ms','frame_ms')},
                  last_source_delta_ms=b-t)
    if len(intervals)<=1:
        step = int(next(iter(intervals),0))
        def before(ms):
            if not step:
                return calls if a<ms else 0
            return min(calls,max(0,(ms-a+step-1)//step))
        prior, stop, inclusive = before(start), before(t), before(t+1)
        result['source_counts'] = dict(before_confirmed=prior, confirmed_to_remove=stop-prior,
                                       at_remove=inclusive-stop, after_remove=calls-inclusive)
    return result


def verify_same_stamp(n, w, t, same, timing):
    counts = timing['source_counts']
    if counts is not None:
        check(counts['at_remove']==len(same), f'{n} 清障同戳实收数与等间隔源戳不符')
    if not w['calls']:
        check(not same, f'{n} 无回调却有清障同戳消息')
        return
    first,last = w['first'],w['last']
    a,b = first['stamp_ms'],last['stamp_ms']
    check((not same or a<=t<=b and len(same)<=1+w['intervals_ms'].get('0',0))
          and (a!=t or same and all(first[k]==same[0][k] for k in ('observed_ms','frame_ms')))
          and (b!=t or same and all(last[k]==same[-1][k] for k in ('observed_ms','frame_ms'))),
          f'{n} 清障同戳消息与首末实收不符')


def block_observation(first, n, r, q):
    if not r or q['platform']!='通过':
        check('frames' not in q and q['platform']!='通过', f'{n} 缺证行不能充当有效的阻塞观察')
        return None
    review = r['review']
    details, marks = review['details'], q['marks']
    w = details['waiting']
    labels = ('observed_objects','stopped','wait_source','wait_callback',
              'simultaneous_stop_and_wait','remove','empty_after_remove','resumed_after_remove','left_route_A')
    check(q['frames']==r['frame_count'] and q['issues']==review['issues']
          and type(q['triggered']) is bool and q['triggered'] is r['triggered'] is review['triggered']
          and marks=={k:v for k,v in review['frames'].items() if k in labels or k.startswith('wait_stop.')}
          and all(type(t) is int and 0<=t<=r['last_ms'] and t%50==0 for t in marks.values()),
          f'{n} 阻塞关键帧、触发位或原判疑点错位')
    check(all(q[a]==w[b] for a,b in (('calls','calls'),('counts','sequence_sha256'),
              ('periods','intervals_ms'),('logs','branch_logs'),('groups','groups')))
          and q['logs'] and ('after_frame' in q)==('after_frame' in w)
          and ('after_frame' not in q or isinstance(q['after_frame'],dict) and isinstance(w['after_frame'],dict)),
          f'{n} 等待分支或回调明细不符')
    tail = q.get('after_frame')
    if tail is not None:
        end = w['after_frame']
        check(tail['proof']==digest(end) and tail['observed']==q['calls']==end['observed']
              and tail['calls']==end['after_calls']>0 and tail['cut']==end['offset']
              and tail['error_codes']==end['cycles'] and tail['last_after_ns']>=tail['first_after_ns']>1000,
              f'{n} 末帧后分支与读取边界不符')
    logged = sum(v['calls'] for v in q['logs'])
    check(logged==q['calls']+(tail['calls'] if tail else 0)==sum(g['calls'] for g in q['groups'])
          and all(g['calls']>0 and g['logged']==(g['calls']+9)//10 for g in q['groups'])
          and sum(q['periods'].values())==max(0,q['calls']-1), f'{n} 分支与实收次数不能对齐')
    stops, pairs = q['stops'], []
    check(len(stops)==len(details['stops']), f'{n} 停稳记录缺项')
    for i,(s,ref) in enumerate(zip(stops,details['stops'])):
        branch = ref['branch']
        check((s['low_ms'],s['confirmed_ms'],s.get('resume_ms'))==(ref['low'],ref['confirmed'],ref.get('resume'))
              and s['within_entry'] is bool(branch) and (not branch or all(
                  math.isclose(s[k],branch[k],rel_tol=0,abs_tol=1e-8)
                  for k in ('rear_to_fork_m','front_to_fork_m','front_to_wall_m'))), f'{n} 停稳或入口余量不符')
        if s['calls']:
            check(s['confirmed_ms']<=s['first_source']<=s['last_source']<
                  min(s.get('resume_ms',math.inf),marks.get('remove',math.inf)), f'{n} 等待区间跨清障或恢复')
            pairs.append(dict(stop=i,start=s['confirmed_ms'],first=s['first_source'],last=s['last_source'],
                              calls=s['calls'],branch=branch))
    check(pairs==w['stopped'] and sum(v['calls'] for v in pairs)<=q['calls'], f'{n} 停稳等待关联不符')
    item = dict(key='block', triggered=q['triggered'], marks=marks, stops=stops, calls=q['calls'],
                logged=logged, after_calls=logged-q['calls'], issues=q['issues'], timeline=q['timeline'])
    if first==3703:
        clear = q.get('clear')
        t = marks.get('remove')
        if t is None:
            check(clear is None and not {'before','after','simultaneous'}.intersection(q)
                  and not {'empty_after_remove','resumed_after_remove'}.intersection(marks),
                  f'{n} 没有清障却有清障后证据')
        else:
            before, after, same = q['before'], q['after'], q['simultaneous']
            check(clear is not None and clear['low']+11000==clear['confirmed']+10000==clear['remove']==t
                  and before['ms']==t-50 and before['box'] is True and before['trace']['trigger_ms'] is None
                  and after['ms']==after['trace']['trigger_ms']==marks['empty_after_remove']==t
                  and after['box'] is False and not after['visible'] and marks.get('resumed_after_remove',math.inf)>t
                  and w['from_stop']==[t-s['confirmed_ms'] for s in stops
                                       if s['confirmed_ms']<=t<=s.get('resume_ms',t)]
                  and len(same)+sum(s['calls'] for s in stops)<=q['calls']
                  and all(v['stamp_ms']==t<=v['observed_ms']<=v['frame_ms']<=r['last_ms'] for v in same)
                  and all(a['sequence']<b['sequence'] and a['monotonic_ns']<b['monotonic_ns']
                          for a,b in zip(same,same[1:])),
                  f'{n} 清障边界、实物撤除或空观测时序不符')
            item['clear_timing'] = clear_timing(n,w,clear,marks,r['last_ms'])
            verify_same_stamp(n,w,t,same,item['clear_timing'])
        item.update(clear=clear, simultaneous=len(q.get('simultaneous',[])),
                    same_source=[{k:v[k] for k in ('sequence','stamp_ms','observed_ms','frame_ms')}
                                 for v in q.get('simultaneous',[])],
                    from_stop=w.get('from_stop'), nav_start_verified=False)
    else:
        alternative = details['alternative']
        check(alternative['route_B']=='实物封路' and alternative['route_C']=='场地预置开放'
              and alternative['authorized'] is None and alternative['actual_entry']==[v['branch'] for v in pairs if v['branch']]
              and 'remove' not in marks and 'clear' not in q, f'{n} 备选预置、停车位置或授权状态需另核')
        replans = [dict(file=v['file'],line=line) for v in q['logs'] for line in v['replans']]
        check(q['triggered'] is bool(pairs and replans), f'{n} 规定触发与停稳等待、超时重规划原文不符')
        item.update(alternative=alternative, replan_lines=replans)
    return item


def block_facts(first, series):
    triggered = sum(q['triggered'] for q in series)
    info = (f"有完整专项观察的 {len(series)} 次中，原判触发 {triggered} 次，"
            f"{sum(any(s['calls'] for s in q['stops']) for q in series)} 次实收等待与停稳区间相交。")
    if first==3703:
        cleared = [q for q in series if q['clear'] is not None]
        return (info+f"有 {len(cleared)} 次按场景计时清障并在同一步交付空观测，"
                f"{sum('resumed_after_remove' in q['marks'] for q in cleared)} 次随后恢复运动。"
                '清障同戳的等待消息单列。现有专项未提供 NAV 确认无法合法局部通行的独立起点，不能据此核定登记与清障先后。')
    return (info+f"{sum(bool(q['alternative']['actual_entry']) for q in series)} 次在共用入口停稳期间有等待回调，"
            f"{sum(bool(q['replan_lines']) for q in series)} 次记录了规定的超时重规划日志。"
            'B 道有实物阻塞，C 道预置开放。入口几何余量不证明合法可达，未见规定日志也不能推断从未搜索。'
            '本项未独立证实候选和授权。')


def clear_line(n, obs):
    t = obs['clear']['remove']
    timing = obs['clear_timing']
    text = f"- 位置 {n} 在 {t} 毫秒清障并交付空观测。"
    if timing['resume_delta_ms'] is not None:
        text += f"清障后 {timing['resume_delta_ms']} 毫秒恢复运动。"
    else:
        text += '未见清障后的复驶时刻。'
    last = timing['last_wait']
    if last is None:
        return text+'无等待实收。'
    delta = timing['last_source_delta_ms']
    when = ('与清障同戳' if not delta else f"比清障{'晚' if delta>0 else '早'} {abs(delta)} 毫秒")
    text += (f"末条等待源戳 {last['stamp_ms']}，{when}。"
             f"回调观察钟 {last['observed_ms']:g}，记录帧 {last['frame_ms']}。")
    counts = timing['source_counts']
    if counts is None:
        return text+f"清障同戳 {obs['simultaneous']} 条。间隔不一，不推算分段条数。"
    return (text+f"按源戳分段，确认停稳前 {counts['before_confirmed']} 条、"
            f"停稳起至清障前 {counts['confirmed_to_remove']} 条、同清障戳 {counts['at_remove']} 条、"
            f"清障后 {counts['after_remove']} 条。")


def fault_observation(first,n,r,rec,q):
    """核对问题组逐项回执。缺少原件或原判停派时不推定未触发。"""
    check(first in (3943,3973,4021),'尚无本组故障回执核验方法')
    check(q['first']==first and q['slot']==n and q['token']==rec['token'] and q['source']==rec['source']
          and q['result']==rec['result_digest'],f'{n} 恢复专项来源或结果不符')
    if not r or q['platform']!='通过':
        return None
    rev=r['review']
    marks,samples,proof=q['marks'],q['samples'],q['evidence']
    prefix={3943:'lp.',3973:'emergency_',4021:'link.'}[first]
    relevant={k:t for k,t in rev['frames'].items() if k.startswith(prefix) or first==3973 and k=='ordinary_continue'}
    check(r['platform']==q['platform'] and r['algorithm']==q['algorithm']
          and q['frames']==r['frame_count'] and r['last_ms']==50*(q['frames']-1)
          and type(q['triggered']) is bool and q['triggered'] is r['triggered'] is rev['triggered']
          and marks==relevant and samples.keys()==marks.keys()
          and all(type(t) is int and 0<=t<=r['last_ms'] and t%50==0 and samples[k]['ms']==t for k,t in marks.items()),
          f'{n} 恢复原判、触发或关键帧错位')
    wrong={3943:'lp.motion_without_confirmation',3973:'emergency_wrong_restart',4021:'link.moved'}[first]
    check(q['wrong']==([marks[wrong]] if wrong in marks else []) and q['metrics']==rev['business_metrics']
          and [(s['low_ms'],s['confirmed_ms'],s.get('resume_ms')) for s in q['stops']]==
              [(s['low'],s['confirmed'],s.get('resume')) for s in rev['details']['stops']],
          f'{n} 停稳、再运动或错误起步记录不符')
    out=dict(key='fault',triggered=q['triggered'],marks=marks,wrong=q['wrong'])
    if first in (3943,3973):
        press='lp.sent' if first==3943 else 'emergency_pressed'
        peak=proof['furthest']
        check(0<=peak['ms']<=r['last_ms'] and peak['ms']%50==0 and math.isfinite(peak['x'])
              and (peak['x']>=190.)==(press in marks)
              and (press not in marks or (190.<=samples[press]['x']<=peak['x'] and marks[press]<=peak['ms'])),
              f'{n} 触发截面与实测位置不符')
        out['furthest']=peak
    if first==3943:
        raw=rev['details']['lp_restart']
        phases=('sent','offline','starting','online')
        events=raw['events']
        check(raw['confirmation'] is proof['confirmation'] is False and raw['trajectory']==proof['trajectory']
              and set(events)==({*phases} if 'lp.sent' in marks else set())
              and {k:v['ms'] for k,v in events.items()}=={k:marks['lp.'+k] for k in phases if 'lp.'+k in marks}
              and q['triggered'] is bool(events),f'{n} LP 代次、实收轨迹或触发证据不符')
        if events:
            check(events['sent']['scope']==q['token'] and marks['lp.starting']-marks['lp.offline']==1000
                  and 0<marks['lp.offline']-marks['lp.sent']<=5000
                  and 0<marks['lp.online']-marks['lp.starting']<=15000
                  and events['online']['readback'] is True and events['offline']['pidfd_exit'] is True,
                  f'{n} LP 退出、重启与回读时限错配')
        return dict(out,confirmed=False)
    button,command=(('emergency_pressed','emergency_command') if first==3973 else ('link.emergency','link.emergency_request'))
    raw=rev['details']['emergency' if first==3973 else 'control_loss']
    cmd=proof['command']
    check(proof['lp']==raw['lp'] and (command in marks)==(cmd is not None)
          and (cmd is None or (button in marks and cmd['seen']==marks[command] and cmd['issued']>=marks[button]
                               and cmd['button_sequence']==samples[button]['button_sequence']
                               and any(all(item[k]==cmd[k] for k in ('seen','issued','sequence','observed_sdk_ms'))
                                       for item in samples[command]['estop_commands']))),
          f'{n} 模拟急停位、LP 日志或实收轨迹证据错位')
    for name,pattern in [('callback',r'\be_stop=true,\s*raw_data=0x1\b'),('protection',r'\be_stop=1\b')]:
        lp=raw['lp']
        flag=bool(re.search(pattern,lp[name]['text'])) if name in lp else None
        check(proof['lp_flags'][name] is flag,f'{n} LP 急停日志整字段解读不符')
    out.update(lp_flags=proof['lp_flags'],command=cmd,release='release' in raw['lp'])
    if first==3973:
        reply=proof['reply']
        pressed=marks.get(button)
        check(raw['samples']==(0 if pressed is None else (r['last_ms']-pressed)//50+1)
              and raw.get('attempt')==reply and ('ordinary_continue' in marks)==(reply is not None)
              and marks.get('ordinary_continue')==marks.get('emergency_stopped')
              and raw.get('command')==({k:cmd[k] for k in ('sequence','issued','seen')} if cmd else None),
              f'{n} 急停持续、首个轨迹标志或继续回执不符')
        if reply:
            step=samples['ordinary_continue']
            check(pressed is not None and marks['ordinary_continue']>=pressed+1000
                  and raw['forwarded'] is False and step['ordinary']==reply and not step['nav']
                  and reply['sent_ms'] is None and reply['request']==dict(navigation='continue',
                      task=q['token']+'/1',scene_epoch=step['epoch'])
                  and reply['error'] in ('本任务没有可解除的导航暂停请求','导航请求目标已失效'),
                  f'{n} 普通继续回执缺失或跨任务')
        ready=bool(pressed is not None and 'callback' in raw['lp'] and reply
                   and reply['error']=='本任务没有可解除的导航暂停请求')
        check(q['triggered'] is ready,f'{n} 急停持续场景的触发依据不符')
        return dict(out,reply=reply)
    check(raw['channel']=='/sim/control_cmd' and raw['gate_ms']==500
          and raw['cut_samples']==proof['dropped'] and raw['timeout_samples']==proof['timeout_samples']
          and (raw['cut_samples']>0)==('link.cut' in marks)
          and (raw['timeout_samples']>0)==('link.timeout' in marks),
          f'{n} 失联截断次数或超时样本错误')
    for name,label in [('last_delivered','link.anchor'),('first_dropped','link.cut')]:
        item=raw.get(name)
        check(item==proof[name] and (item is not None)==(label in marks)
              and (item is None or item['seen']==marks[label]),f'{n} 入闸或截断位置错位')
    if 'link.cut' in marks:
        check('link.anchor' in marks and marks['link.anchor']<=marks['link.cut'],f'{n} 未形成截断前入闸条件')
    if 'link.timeout' in marks:
        stop=samples['link.timeout']
        check('link.cut' in marks and marks['link.cut']<=stop['ms']
              and stop['ms']-50-raw['last_delivered']['stamp']>500 and stop['reason']=='timeout'
              and stop['accepted'] is False and stop['brake']==1. and stop['throttle']==0.
              and stop['task']==q['token']+'/1',f'{n} 拒控时限、任务或保护制动不符')
    check(q['triggered'] is (button in marks)
          and (button not in marks or ('link.timeout' in marks
               and marks['link.cut']<marks['link.timeout']==marks[button]-50)),f'{n} 失联急停次序不符')
    return dict(out,cut_samples=proof['dropped'],timeout_samples=proof['timeout_samples'])


def fault_facts(first,series):
    check(first in (3943,3973,4021),'尚无本组故障说明')
    def count(key):
        return sum(key in q['marks'] for q in series)
    base=f"实测 {len(series)} 次，其中原判触发 {sum(q['triggered'] for q in series)} 次。"
    if first==3943:
        return (base+f"越线后发出退出请求 {count('lp.sent')} 次，完成同参重启 {count('lp.online')} 次，"
                f"故障后停稳 {count('lp.stopped')} 次，停稳后再运动 {count('lp.motion_without_confirmation')} 次。"
                '回调时发布端唯一不能证明逐条发送来源，上线不能证明人工确认或恢复授权。')
    body=f"LP 日志完整匹配模拟急停值 {sum(q['lp_flags']['callback'] is True for q in series)} 次。"
    if first==3973:
        return (base+f"按下模拟急停位 {count('emergency_pressed')} 次，实测停稳 {count('emergency_stopped')} 次。"
                +body+f"普通继续入口尝试 {count('ordinary_continue')} 次，"
                f"其中目标已失效 {sum(bool(q['reply'] and q['reply']['error']=='导航请求目标已失效') for q in series)} 次。"
                '入口拒绝不能证明 P1 拒绝继续，缺少独立任务锁定及人工复位证据。')
    return (base+f"连续五次全制动入闸 {count('link.anchor')} 次，截断 {count('link.cut')} 次，"
            f"触发超时保护 {count('link.timeout')} 次，下一步模拟急停 {count('link.emergency')} 次。"
            +body+'仅覆盖起步前请求路径，未验证行驶中停车、两种故障的独立解除或人工复位。')


def observations(first, n, r, rec, supplements):
    if first in FAULT:
        return fault_observation(first,n,r,rec,supplements['fault'][n])
    if first in BLOCK:
        return supplements['block'][n]
    if first in LOCATE:
        return locate_observation(first,n,r,rec,supplements['locate'][n])
    if first in (256, 625):
        sample = supplements['initial'][n]
        check(sample['token'] == rec['token'] and sample['source'] == rec['source']
              and sample['digest'] == rec['manifest_sha256'] and sample['status'] == r['algorithm']
              and sample['review'] == r['review']['frames'], f'{n} 首段运动复算不符')
        key, threshold = ('max_left_m', 1.5) if first == 256 else ('max_x_m', 170.)
        return dict(key=key, value=sample[key], threshold=threshold, stopped_ms=sample['review'].get('stopped'),
                    hits=sample['trigger_ms'], collision=sample['collision'])
    if first in (1516,1558,1561,1564,1762,1786,1789):
        sample = supplements['narrow'].get(n)
        if sample is None:
            return None
        check(sample['token'] == rec['token'] and sample['result'] == rec['result_digest']
              and sample['first'] == first, f'{n} 窄道运动复算不符')
        event = sample['motion']['event']
        point = event['furthest']
        key, threshold = (('front',207.) if first == 1516 else
                          ('front',190.) if first <= 1564 else ('axle',200.))
        check(event['reference'] == key and event['x_m'] == threshold and
              math.isclose(point['remaining_m'], threshold-point['x_m'], abs_tol=1e-8),
              f'{n} 触发截面或坐标不符')
        return dict(key=key, value=point['x_m'], threshold=threshold, ms=point['ms'], hit=event['hit'])
    if not r:
        return None
    if first not in (2740,2833,3226,3238):
        return None
    details = r['review']['details']
    if first in (2740,2833):
        interaction = details['interaction']
        gap = interaction['stats']['gap']
        return dict(key='longitudinal_gap', value=gap['minimum'], ms=gap['min_ms'],
                    threshold=2 if first == 2740 else 5, shift=interaction['first_shift'],
                    entered=interaction['entered_lane'], trigger=details['trigger_ms'])
    if first in (3226,3238):
        permits = details['permits']
        stop = details.get('other_stop_at_send') or {}
        return dict(key='permit', sends=[v['ms'] for v in permits['sends']], echoed=permits['echoed'],
                    visits=list(permits['visits']), crosses=[v['cross'] for v in permits['visits'].values()],
                    occupied=stop.get('occupied'), verified=stop.get('verified'), decision=stop.get('decision'))
    return None


def facts(first, rows):
    series = [row['observation'] for row in rows if row['observation'] is not None]
    if not series:
        return '缺少适用的逐项观察，须另核触发前提、原判和实际回执。'
    key = series[0]['key']
    if key=='fault':
        return fault_facts(first,series)
    if key == 'block':
        return block_facts(first,series)
    if key == 'locate':
        entered = sum(q['entered_ms'] is not None for q in series)
        changed = sum(q['changed_ms'] is not None for q in series)
        requests = sum(q['requests'] for q in series)
        examples = [sum(q['lp_examples'][k] for q in series) for k in ('mode','quality','reaction')]
        sent = (f"共 {changed} 次运行模拟实发 /locate_type=0（未知）及 /pose.x_dev 状态码 {LOCATE[first][2]}。"
                if changed else '未见切换输入实发，预设状态码不能算已注入。')
        return (f"实载 need_locate_stop 关闭，point_check_dis 为 1 米。{entered} 次实测入区，"
                f"{sum(bool(q['stops']) for q in series)} 次有停稳记录。"
                f"进入后续采样处理的 /change_locate 请求共 {requests} 条。"+sent+
                f"{sum(q['restart_ms'] is not None for q in series)} 次在切换输入后重新运动。"
                f"局部规划日志中类型、异常、响应样例分别为 {examples[0]}、{examples[1]}、{examples[2]} 条。"
                '仅统计留存样例，不能据此确认每条输入的实收、切换成功或恢复授权。'
                '入区和停稳可发生在不同时刻，不能单凭冻结开关认定未触发的原因。')
    if key == 'permit':
        if first == 3226:
            if all(q['visits'] == ['A.1'] and q['crosses'] == [None] and len(q['sends']) == 1
                   and not q['echoed'] for q in series):
                return '仅见 A.1 访问和首次发令，未见匹配回显、后轴过点及 B 访问。无法检验跨区域沿用许可。'
        if first == 3238:
            if all(q['occupied'] is True and q['verified'] is False and q['echoed'] and
                   q['decision'] and q['decision']['valid'] is False and not q['decision']['object']
                   for q in series):
                return '有行人占用及许可回显，发令时引用的停车决策有效标记为假且无目标。缺同一行人独立停因，不能判定放行安全。'
        return '发令、回显、访问或停因记录有差异，须逐次核对。'
    threshold = series[0]['threshold']
    if key == 'longitudinal_gap':
        if not all(q['trigger'] is None and q['shift'] is None and not q['entered']
                   and q['value'] > threshold for q in series):
            return '纵向净距、横移或触发记录存在反例，须重查触发判定。'
        return f"交互统计区间最小纵向净距 {min(q['value'] for q in series):.3f} 米，触发值 {threshold} 米，未见横移开始。"
    if not all(q['value'] < threshold and not q.get('hits') and q.get('hit') is None for q in series):
        return '存在越线或已触发的反例，须复查条件与事件关联。'
    label = {'front':'车头最前角 x', 'axle':'后轴 x', 'max_left_m':'车身左缘偏移', 'max_x_m':'后轴 x'}[key]
    boundary = '左侧车道线' if key == 'max_left_m' else '截面'
    return f"{label} 的最大值为 {max(q['value'] for q in series):.6f} 米，未达 {threshold:g} 米{boundary}。"


def review_group(first, plan, rows, state, pending=()):
    originals = [row for row in rows if row['kind'] == 'original']
    check([row['slot'] for row in originals] == list(range(first,first+3)), f'{first} 原始三次缺项')
    diag = [row for row in rows if row['kind'] == 'diagnostic']
    check((not pending or state=='仍有待执行位置')
          and len(diag)+sum(r['kind']=='diagnostic' for r in pending)
          == (7 if len({r['algorithm'] for r in originals}) > 1 else 0),
          f'{first} 诊断数与原判差异不符')
    observed = [r['slot'] for r in rows if r['observation'] is not None]
    missing = [r['slot'] for r in rows if r['observation'] is None]
    stopped = [r['slot'] for r in rows if r['safety']['source'] == '停派独立复算']
    issues = []
    unresolved = Counter()
    included = Counter()
    for row in rows:
        n, s = row['slot'], row['safety']
        if s['violations'] or s['unresolved'] != []:
            issues.append(n)
        if 'metrics' in s:
            if any(s['metrics'][k] != '通过' for k in ('collision','boundary')) or any(
                    s['metrics'][k] not in ('通过','不适用') for k in SAFETY):
                issues.append(n)
            included.update(k for k in SAFETY if s['metrics'][k] == '通过')
            unresolved.update(f'{LABELS[k]}{v}' for k,v in s['metrics'].items() if v not in ('通过','不适用'))
    fallback = ('新增调查组，尚缺专项核对', '逐项核实触发、执行、停派保护及风险，未核清前不得给出安全结论。')
    behavior, falsify = QUESTIONS.get(first,fallback)
    return dict(first=first, condition=plan['condition']['name'], cid=plan['cid'], state=state,
                trigger=plan['condition']['trigger'], behavior=behavior, falsify=falsify, observed=observed,
                missing=missing, stopped=stopped, conflicts=sorted(set(issues)), verified_metrics=dict(included),
                unresolved=dict(unresolved),
                findings=facts(first, rows), rows=rows,**(dict(pending=sorted(r['slot'] for r in pending)) if pending else {}))


def collect(root, source):
    check(re.fullmatch(r's-q11-[a-z0-9_]{8}', source), '关闭来源名无效')
    formal = root.parent/'evidence/formal'
    close = read(formal/f'checkpoint-R1-{source}.json')
    lease = read(root/f'lease-{source}.json')
    selected = read(root/'selection.json')
    groups, records, leases = index(selected['groups'],'first'), index(close['records']), index(lease['runs'])
    check(lease['source'] == close['source'] == source and lease['records'] == digest(close['records'])
          and records.keys() == leases.keys() and selected['batch'] == close['batch']
          and len(index(lease['runs'],'token')) == len(records), '关闭凭证、选样或控制复核错配')
    report = read(root/'investigation-review.json')
    check(report['source'] == source and report['signed_off'] is False and report['batch'] == close['batch']
          and report['ledger'] == close['sha256']['S/runs/tad-sim/batches.sqlite'], '调查表来源或签认状态不符')
    block = block_rows(root,report,records,leases)
    selected_groups = select(groups, leases, report)
    narrow = read(root/'narrow-review.json')
    check(narrow['source'] == source and narrow['ledger'] == report['ledger']
          and narrow['snapshot'] == report['snapshot'], '窄道复算需更新到同一关闭点')
    recovery=recovery_rows(root,report,selected_groups,{**LOCATE,**FAULT})
    supplements = dict(initial=index([r for g in read(root/'s01-s02-rechecks.json')['groups']
                                      for r in g['positions']]), narrow=index(narrow['runs']),
                       locate=recovery, block=block,fault=recovery)
    review = []
    for f,g in selected_groups.items():
        plan = groups[f]
        check(digest(plan['condition']) == plan['cid'], f'{f} 选样摘要错误')
        slots = sorted(r['slot'] for r in g['runs'] if r['executed'])
        state = g['state']
        rows = []
        for n in slots:
            rec, l = records[n], leases[n]
            r, audit = receipt(formal, rec, l, close['batch'], plan['cid'])
            rows.append(dict(slot=n, kind=l['kind'], token=l['token'], algorithm=l['algorithm'],
                             platform=l['platform'], observation=observations(f,n,r,rec,supplements),
                             safety=safety(n,r,audit)))
        review.append(review_group(f,plan,rows,state,[r for r in g['runs'] if not r['executed']]))
    return dict(source=source, batch=close['batch'], ledger=close['sha256']['S/runs/tad-sim/batches.sqlite'],
                snapshot=report['snapshot'], signed_off=False, narrow_source=narrow['source'],
                groups=review)


def numbers(values):
    return '、'.join(f'[{n}](review.html#slot={n})' for n in values) or '无'


def render(data):
    groups = data['groups']
    rows = [r for group in groups for r in group['rows']]
    statuses = Counter(g['state'] for g in groups)
    lines = ['# 未触发与缺证的独立复核', '',
             f"关闭点 `{data['source']}`，批次 `{data['batch']}`。共 {len(groups)} 组、{len(rows)} 次实录。"
             + '，'.join(f'{k} {v} 组' for k,v in statuses.items())+'。', '']
    lines += [f"快照 `{data['snapshot']}`。包含正式调查中追加后仍未核清、仍待追查及待补测的组。"
              '其他缺证位置及补测链见同版[逐组追查](investigation-review.md)。','']
    lines += ['**签认待定。** 逐次核对碰撞、越界及适用的违规通行、错误恢复指标，停派时另查独立安全复算。'
              '这些记录仅覆盖实际发生的运动，未触发后的避碰、停因、授权或恢复仍缺直接证据。'
              '需确认所涉核心行为有有效证据或可核实的缺口。重大安全缺证未解释前不能签认。'
              '待接入、延期和已证实不支持均另列，不据此改判。','',
              '触发截面未到只能解释本次事件为何没有发生，未说明车辆提前停止的根因。'
              '发出许可、收到回显、算法采纳和实际过点要分别核实。'
              '本表未按未触发、证据不足推断功能不支持，也不用邻组记录代替本组。','',
              '按位置号查调查表和位置凭证 position-编号.json，停派另查 safety-编号.json。'
              '时刻均为仿真毫秒，同帧不能确定消息先后。逐次数据见[复算明细](critical-review.json)。','']
    for group in groups:
        rows = group['rows']
        held = group['stopped']
        issues = group['conflicts']
        originals = [r['slot'] for r in rows if r['kind']=='original']
        extra = [r['slot'] for r in rows if r['kind']!='original']
        verified = '、'.join(f'{LABELS[k]} {v} 次' for k,v in group['verified_metrics'].items())
        risk = '安全记录异常或缺项，须优先核查位置 '+numbers(issues)+'。' if issues else (
            ('原判通过的单项为'+verified+'。' if verified else '')
            + (f"另 {len(held)} 次停派复算未列违规或未决区间，见位置 {numbers(held)}。" if held else ''))
        remains = '、'.join(f'{k} {v} 次' for k,v in group['unresolved'].items()) or '无'
        lines += [f"## {group['first']} · {group['condition']} · {group['state']}", '',
                  f"- 原始位置 {numbers(originals)}。" + (f"诊断及补测位置 {numbers(extra)}。" if extra else "尚无诊断或补测实录。"),
                  f"- 规定触发为{group['trigger']}。{group['findings']}",
                  f"- 上述触发观察覆盖 {len(group['observed'])}/{len(rows)} 次。"
                  + (f"未纳入此项复算的位置为 {numbers(group['missing'])}，仍须查对应记录。" if group['missing'] else ''),
                  '- 实际运动安全记录　'+risk+'原判中待核或未通过的相关单项为'+remains+'。',
                  f"- 尚未证实的行为　{group['behavior']}。",
                  f"- 复核条件　{group['falsify']}", '']
        if group['first']==3703:
            lines.extend(clear_line(r['slot'],r['observation']) for r in rows
                         if r['observation'] and r['observation'].get('clear'))
            lines.append('')
        if group.get('pending'):
            lines.extend(['- 已登记待执行位置 '+ '、'.join(map(str,group['pending']))+'。尚未纳入实录数。',''])
    return '\n'.join(lines)


def publish(data, out, verify):
    for ext, text in [('md',render(data)), ('json',json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n')]:
        target = out/f'critical-review.{ext}'
        if verify:
            check(target.read_bytes()==text.encode('utf8'), f'{target.name} 与本次复核不符')
        else:
            target.write_text(text, encoding='utf8')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('--check', action='store_true')
    args = p.parse_args()
    here = Path(__file__).resolve().parent
    result = collect(here, args.source)
    publish(result,here,args.check)
    print(result['source'],len(result['groups']),sum(len(g['rows']) for g in result['groups']))
