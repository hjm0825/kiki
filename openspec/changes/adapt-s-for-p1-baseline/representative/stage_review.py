"""跨段复核冻结条件、旧档、原生重开、车次时序与累计预算。只读取指定关闭点以前的记录。"""
import argparse
from collections import Counter
import json

import audit_capture
import audit_native
import wait_retry_4255 as retry_wait
import wait_boundary_4252 as boundary
import wait_order_3801 as order_wait
import wait_retry_4265 as order_retry
import wait_retry_4259 as terminal_retry
from review_index import HERE, EVIDENCE, RUNS, read, check, digest, sha, source_directory, unique


def partition(selection,ready):
    groups=unique(selection['groups'],'first')
    available=unique(ready['records'],'first')
    waiting=unique(ready['blocked'],'first')
    positions=selection['positions']
    initial=set(positions['首段待准入'])
    check(set(available).isdisjoint(waiting) and
          set(available)|set(waiting)=={n for n,g in groups.items() if g['stage']=='待接入'},
          '已接入与待接入分组重复或遗漏')
    by_stage=[set(),set(),set()]
    pending=set()
    for n,g in groups.items():
        category=g['condition']['category']
        k=int(category[1:])
        stage=0 if k<=2 else 1 if k<=4 else 2
        check(digest(g['condition'])==g['cid'] and g['slots'] and 1<=k<=9 and
              (stage==0)==(g['stage']=='首段待准入'),'选样或分段错误')
        if n in waiting:
            w=waiting[n]
            check(w['category']==category and w['slots']==g['slots'] and w['reasons'],'待接入依据缺失')
            pending.update(g['slots'])
        else:
            if stage:
                a=available[n]
                check(a['cid']==g['cid'] and a['category']==category,'接入条件变化')
            by_stage[stage].update(g['slots'])
    blocks=[set(positions[k]) for k in ('实跑','缺口','延期')]+by_stage+[pending]
    check([len(v) for v in blocks]==[100,252,3363,41,105,84,81] and initial==by_stage[0]
          and set().union(*blocks)==set(range(1,4027)) and len(groups)==104
          and sum(len(g['slots']) for g in groups.values())==311
          and set(positions['待接入'])==by_stage[1]|by_stage[2]|pending,'原始计划分区不符')
    return by_stage


def keep_records(old,new,cars):
    prior=unique(old['records'],'slot')
    current=unique(new['records'],'slot')
    added=unique(cars,'slot')
    if new.get('interruptions') or old.get('interruptions'):
        import representative_interruption as inc
        current_cases=inc.check_list(new,expected=True)
        previous_cases=inc.check_list(old,expected=new['source']!=inc.FIRST.SOURCE)
        extra=[inc.CASES[new['source']]] if new['source'] in inc.CASES else []
        check(current_cases==previous_cases+extra,'跨段中断来源或顺序变化')
    check(all(r==current.get(n) for n,r in prior.items()) and set(current)-set(prior)==set(added)
          and all(current[n]['token']==v['token'] and current[n]['source']==new['source']
                  and current[n]['kind']==v['kind'] for n,v in added.items()),'旧档变化或新增实录错位')


def first_stage(d,old,ticket,events):
    original=unique([e['entry'] for e in events if e['event']=='原场景重开'],'frozen_cid')
    check(set(original)==audit_native.executed_groups(old),'首段已执行场景未完整重开')
    migration=None
    if ticket.get('transition'):
        migration=read(d/'S/runs/tad-sim/representative-migration.json')
        check(digest(migration)==ticket['transition'] and migration['checkpoint']==digest(old)
              and migration['scenes'].keys()==original.keys() and migration['count']==len(old['records']),
              '首段场景迁移不符')
    for cid,v in original.items():
        before=v
        if migration:
            one=migration['scenes'][cid]
            check(one['after']==v['checked'],'首段迁移后的场景变化')
            before=dict(v,checked=one['before'],implementation=old['implementation'])
        check(digest(before)==old['bindings'][cid]['seal'],'首段旧场景变化')
    return len(original)


def check_time(ticket, cars, summary, closures):
    """按每张原票据的时限复算。最后一车可以跨限收尾，但不得再派。"""
    ns=3_600_000_000_000
    limit=24
    if 'time_extension' in ticket:
        proof=read(HERE/'time-extension.json')
        anchor=proof['anchor']
        check(ticket['time_extension']==proof and digest(proof)==summary['time_approval']
              =='e161d46e223f0812edd39587fd980296ed7a5e23c729b74c20fe75db78cca208'
              and (proof['previous_hours'],proof['added_hours'],proof['total_hours'])==(24,4,28)
              and ticket['stage_index']==2 and ticket['selection']==proof['selection']
              and ticket.get('preview_only') is False and ticket['used_ns']>=anchor['used_ns']
              and digest(ticket['scope'])==proof['scope_digest'] and digest(ticket['blocked'])==proof['blocked_digest']
              and (anchor['source'],anchor['budget'],anchor['used_ns']) in closures
              and summary['time_limit_ns']==28*ns,'未核实的实采时限、接入范围或原关闭点')
        limit=28
    else:
        check('time_limit_ns' not in summary and 'time_approval' not in summary,'旧票据误用追加预算')
    spent=ticket['used_ns']
    for car in cars:
        check(type(spent) is int and 0<=spent<limit*ns and type(car['elapsed_ns']) is int
              and car['elapsed_ns']>0, '累计采集到限后派车或起止时刻错误')
        spent+=car['elapsed_ns']
    check(spent==summary['used_ns'],'收尾累计时间与每车复算不符')
    return limit


def budget(lines,parts,head,validations=()):
    # 只留复核票据的预算切片，首车迁移和后续同版单车使用同一核对。
    check_rows = {ticket['budget']:(ticket,ck,capture,summary) for ticket,ck,capture,summary in validations}
    check(len(check_rows)==len(validations),'复核票据预算重复')
    active = None
    slice_rows = []
    previous=sha((EVIDENCE/'checkpoint-103.json').read_bytes())
    closes={}
    pauses=[]
    tens=[]
    for line in lines:
        record=json.loads(line)
        h,r=record['hash'],record['data']
        check(h==digest(r) and previous==r['previous'] and sum(r['allocated'].values())==r['bytes']
              and r['bytes']+r['remaining_bytes']==r['limit']==200*2**30,'累计预算链或额度变化')
        previous=h
        if h in check_rows:
            check(active is None,'复核票据预算区间重叠')
            active = check_rows.pop(h)
            slice_rows = []
        if active:
            slice_rows.append(record)
            if h==active[1]['representative']['budget']:
                if active[1]['source']==terminal_retry.SOURCE:
                    terminal_retry.check_budget(*active,slice_rows)
                elif active[2]['validation'].get('basis')==terminal_retry.SOURCE:
                    terminal_retry.validation_budget(*active,slice_rows)
                else:
                    check('basis' not in active[2]['validation'],'未知单车复核来源')
                    order_retry.validation_budget(*active,slice_rows)
                active = None
        if r['point']=='每十次':
            if r['completed']==340 or r['source']==retry_wait.SOURCE:
                retry_wait.check_forecast(record)
            if r['source']==terminal_retry.SOURCE:
                terminal_retry.check_forecast(record)
            tens.append((r['completed'],r['slot']))
        if r['point']=='收尾':
            if r['stop']=='准入前暂停':
                d=source_directory(r['source'])
                ticket=read(d/'prepare')
                check((d/'pause').is_file() and not (d/'dispatch').exists()
                      and read(d/'before.json')==read(d/'after.json') and not read(d/'after.json')['services']
                      and r['used_ns']==ticket['used_ns']==closes[ticket['source']][1]
                      and r['completed']==closes[ticket['source']][0]
                      and not any(json.loads(v)['event'] in ('开始','回读','归档对账','异常')
                                  for v in (d/'progress.jsonl').read_bytes().splitlines()),
                      '准入前暂停产生车次或累计计时变化')
                pauses.append(r['source'])
            else:
                check(r['source'] not in closes,'重复关闭')
                closes[r['source']]=(r['completed'],r['used_ns'],h)
        if h==head:
            break
    check(not check_rows and active is None,'复核票据未完整收尾')
    check(previous==head and list(closes)==[s['source'] for s in parts],'关闭链与预算顺序不同')
    cars=[]
    for s in parts:
        cars.extend(s['cars']+s.get('interruptions',[]))
        check(closes[s['source']]==(len(cars),s['used_ns'],s['head']),'收尾累计车数或计时错误')
    check(tens==[(i,cars[i-1]['slot']) for i in range(10,len(cars)+1,10)],'整十车预测遗漏或错位')
    return dict(forecasts=len(tens),paused_before_admission=pauses,head=head,
                remaining_bytes=r['remaining_bytes'],used_ns=r['used_ns'],
                **({'time_limit_h':28} if parts[-1].get('time_limit_h')==28 else {}))


def validation_chain(parts, d, old, ck, ticket, segment):
    """核对单车前缀。首车前已合法停派的副本保留在历史链，但不算一次已验证实采。"""
    validation = segment.get('validation')
    incident = d.name==terminal_retry.SOURCE
    if not incident and not validation:
        return False
    if incident:
        check(validation is None and old['source']==terminal_retry.PREVIOUS and ck['last_event']=='异常',
              '4259 异常补封不得算作正常单车票')
    if validation and validation.get('basis')==terminal_retry.SOURCE:
        terminal_retry.check_successor(old,ck,ticket,segment['cars'])
        offset = validation['offset']
        if old['source']==terminal_retry.SOURCE:
            check(offset==0,'4259 后未从第一张单车票开始')
            terminal_retry.check_environment(d,ticket,old,read(d/'S/runs/tad-sim/representative-migration.json'))
        else:
            prior = parts[-1].get('validation')
            check(prior and prior.get('basis')==terminal_retry.SOURCE and prior['limit']==1
                  and len(prior['archived'])==parts[-1]['serial'] and len(prior['archived']) in (0,1)
                  and prior['offset']+len(prior['archived'])==offset and prior['next']==ticket['next']
                  and (not prior['archived'] or prior['origin']=='指定归档次数'
                       and prior['outcomes'][0]['platform']=='通过'),
                  '4259 后单车票前序、空票、独立复核或暂停错误')
    else:
        check(incident or 'basis' not in validation,'未知单车复核来源')
        order_retry.check_successor(old,ck,ticket,segment['cars'])
        if old['source']==order_retry.SOURCE:
            order_retry.check_environment(d,ticket,old,read(d/'S/runs/tad-sim/representative-migration.json'))
        else:
            prior = parts[-1].get('validation')
            check(prior and 'basis' not in prior and prior['limit']==len(prior['archived'])==1
                  and prior['origin']=='指定归档次数' and prior['outcomes'][0]['platform']=='通过'
                  and parts[-1]['serial']==1 and prior['offset']+1==(2 if incident else validation['offset']),
                  '4265 后逐车复核的前序未按单车归档、核实或停派')
    return True


def inspect(source):
    capture=audit_capture.audit(source)
    selection=read(HERE/'selection.json')
    selected=partition(selection,read(HERE/'integration-ready.json'))
    old=read(EVIDENCE/'checkpoint-103.json')
    initial=old['source']
    frozen={k:old[k] for k in ('approval','plan','batch','admission')}
    version=None
    parts=[]
    done=[set(),set(),set()]
    closures=set()
    validations=[]
    for s in capture['segments']:
        d=source_directory(s['source'])
        ck=read(EVIDENCE/f'checkpoint-R1-{d.name}.json')
        ticket=read(d/'prepare')
        check(ticket['used_ns']==(parts[-1]['used_ns'] if parts else 0), '跨副本累计实采时间不连续')
        hours=check_time(ticket,s['cars']+s.get('interruptions',[]),read(d/'summary.json')['budget'],closures)
        closures.add((d.name,ck['representative']['budget'],s['used_ns']))
        stage=s['stage']
        events=[json.loads(r) for r in (d/'progress.jsonl').read_bytes().splitlines()]
        pre,=[e for e in events if e['event']=='预检通过']
        version=version or pre['version']
        check(all(ck[k]==v for k,v in frozen.items()) and pre['batch']==ck['batch']
              and pre['plan']==ck['plan'] and pre['scope']==ticket['approval']==ck['approval']
              and pre['version']==version and ticket.get('implementation',ck['implementation'])==ck['implementation']
              and ticket['selection']==digest(selection) and not ck['services'] and not ck['pending_attempts']
              and (parts[-1]['stage']<=stage<=parts[-1]['stage']+1 if parts else stage==0)
              and all(c['start_ns']>pre['ns'] for c in s['cars']+s.get('interruptions',[])),'冻结范围、准入顺序或关闭状态不符')
        keep_records(old,ck,s['cars'])
        if old['source']==audit_capture.missing.SOURCE:
            audit_capture.missing.check_successor(old,ck,ticket,s['cars'])
        if old['source']==retry_wait.SOURCE:
            retry_wait.check_successor(old,ck,ticket,s['cars'])
            retry_wait.check_environment(d,ticket,old,read(d/'S/runs/tad-sim/representative-migration.json'))
        if old['source']==boundary.SOURCE:
            boundary.check_successor(old,ck,ticket,s['cars'])
            boundary.check_environment(d,ticket,old,read(d/'S/runs/tad-sim/representative-migration.json'))
        if old['source']==order_wait.SOURCE:
            order_wait.check_successor(old,ck,ticket,s['cars'])
            order_wait.check_environment(d,ticket,old,read(d/'S/runs/tad-sim/representative-migration.json'))
        if validation_chain(parts,d,old,ck,ticket,s):
            validations.append((ticket,ck,s,read(d/'summary.json')['budget']))
        if stage:
            native=audit_native.inspect(d.name)
            reopened=native['old']
            check(native['version']==ck['implementation'] and native['preflight']==pre,'实际派发版本变化')
        else:
            reopened=first_stage(d,old,ticket,events)
        check(reopened==s['reopened']['原场景重开'],'原生重开数量不符')
        originals={c['slot'] for c in s['cars']+s.get('interruptions',[]) if c['kind']=='original'}
        check(originals<=selected[stage] and all(completed==required for completed,required in
              zip(done[:stage],selected[:stage])),'原始位置跨段或遗漏')
        done[stage].update(originals)
        serial=s['independent_reviews']
        margins=[e['margin_ms'] for e in serial['intervals'] if e['next_slot'] is not None] if serial else []
        check(all(m>0 for m in margins),'独立复核与下次准入重叠')
        parts.append(dict(source=d.name,stage=stage,previous=old['source'],implementation=ck['implementation'],
                          **({'time_limit_h':hours} if hours!=24 else {}),
                          **({'validation':s['validation']} if 'validation' in s else {}),
                          head=ck['representative']['budget'],used_ns=s['used_ns'],history=len(old['records']),
                          old=reopened,special=s['reopened'].get('专项重开',0),transition=ticket.get('transition'),
                          counts=dict(Counter(c['kind'] for c in s['cars'])),cars=s['cars'],
                          **(dict(interruptions=s['interruptions']) if s.get('interruptions') else {}),
                          serial=serial['verified'] if serial else 0,completed=serial['completed_before_stop'] if serial else 0,
                          next_checks=len(margins),min_margin_ms=min(margins,default=None),
                          long_steps=sum(c['coordinator']['above_500_ms'] for c in s['cars']),
                          long_cars=sum(c['coordinator']['above_500_ms']>0 for c in s['cars'])))
        old=ck
    with (RUNS/'Q28-R1-budget.jsonl').open('rb') as stream:
        account=budget(stream,parts,old['representative']['budget'],validations)
    for p in parts:
        p['runs']=len(p.pop('cars'))
    return dict(source=source,initial=initial,frozen=frozen,version=version,selection=digest(selection),
                stages=[dict(eligible=len(x),originals=len(y),remaining=sorted(x-y)) for x,y in zip(selected,done)],
                recorded=len(old['records']),frames=capture['frames'],monitoring=capture['monitoring'],
                **(dict(interruptions=old['interruptions']) if old.get('interruptions') else {}),
                budget=account,parts=parts)


def observed_counts(report):
    """完整归档按原栏保留，实发另计原始和补测中断。"""
    by_stage=[Counter() for _ in report['stages']]
    observed=[]
    for r in report['parts']:
        check(r['runs']==sum(r['counts'].values()),'各副本完整实录不符')
        counts=by_stage[r['stage']]
        counts.update(r['counts'])
        for row in r.get('interruptions',[]):
            observed.append((r['source'],row['slot'],row['token'],row['kind'],row['proof']))
            counts[row['kind']]+=1
    closed=report.get('interruptions',[])
    check(observed==[(r['source'],r['slot'],r['token'],r['kind'],r['interruption']) for r in closed]
          and len({row[1] for row in observed})==len({row[2] for row in observed})==len(observed)
          and all(counts['original']==s['originals'] for counts,s in zip(by_stage,report['stages'])),
          '分段原始实发、中断身份或所属副本不符')
    return by_stage


def render(report):
    b=report['budget']
    limit=b.get('time_limit_h',24)
    grant=(' [追加授权](time-extension.json)仅限第三段已接入条件及其诊断、补测，'
           '累计上限从 24 小时调整为 28 小时，保留此前全部实耗。' if limit==28 else '')
    rows=report['parts']
    totals=Counter()
    for r in rows:
        totals.update(r['counts'])
    total=sum(totals.values())
    serial=sum(v['serial'] for v in rows)
    linked=sum(v['next_checks'] for v in rows)
    sent=observed_counts(report)
    stopped=report.get('interruptions',[])
    lost=Counter(x['kind'] for x in stopped)
    split=(f"本轮实发 {total+len(stopped)} 次，完整实录之外，另存原始中断 {lost['original']} 次、"
           f"补测中断 {lost['retest']} 次，共 {sum(i['frames'] for i in stopped):,} 帧锁定前缀。"
           "下表各栏按实发统计，完整录制与中断分别列于副本表。" if stopped else '')
    text=['# 分段采集与性能采样核对','',
          f"从[起点 103](../evidence/formal/checkpoint-103.json)到[关闭点 {report['source']}]"
          f"(../evidence/formal/checkpoint-R1-{report['source']}.json)，"
          f"新增 {total} 份完整实录，含 {totals['original']} 次原始、{totals['diagnostic']} 次诊断、"
          f"{totals['retest']} 次补测。连同起点共 {report['recorded']} 份实录。"
          '每次核对条件版本、原生重开、既有运行号、锁定录制和回放摘要，以及本次新增位置。'
          '完整摘要见[核对明细](stage-review.json)。'+split,'',
          '原始分母 4,026，含起点实跑 100、原有缺口 252、选中新增 311 和延期 3,363。'
          '选中新增内 230 个有接入条件，[待接入](waiting-review.md) 81 个。'
          '接入只描述条件准备情况，实跑另计。','',
          '| 专项 | 可接入原始位置 | 新增原始实跑 | 可接入未跑 | 诊断 | 补测 |',
          '|---|---:|---:|---:|---:|---:|']
    for k,(name,s) in enumerate(zip(('S01–02','S03–04','S05–09'),report['stages'])):
        both=sent[k]
        text.append(f"| {name} | {s['eligible']} | {s['originals']} | {len(s['remaining'])} | "
                    f"{both['diagnostic']} | {both['retest']} |")
    text.extend(['','## 性能采样与逐车复核','',
        f"新增完整实录共核对 {report['frames']:,} 帧。按单调时钟比较每次启动、封存、下一次启动。"
        '重启前后以开机标识和时序界限衔接。未发现两车重叠。'
        f"其中 {serial} 车有独立就绪凭证，{linked} 次完成回执后接续下车预算检查。"
        f"早期 {total-serial} 车没有相同格式的独立就绪凭证，保留原有双流回读、归档和监测结果。"
        '停派末车可在停派后完成独立核对，不计作下车准入。','',
        f"协调器常规步超过 500 毫秒的有 {sum(r['long_cars'] for r in rows)} 车、"
        f"{sum(r['long_steps'] for r in rows)} 步。"
        f"整机压力相邻采样最大间隔 {report['monitoring']['pressure']['max_interval_ms']:.3f} 毫秒，"
        f"原生等待采样最大间隔 {report['monitoring']['native']['max_interval_ms']:.3f} 毫秒。"
        '按约定，编译、批量测试和重回放避开正式性能采样。'
        '早期 48 对相邻实采中，前车的内置复核与后车采样有时间交叠的迹象，详见[逐对核对](sampling-review.md)。'
        '现有监测不能判断其他并行作业对测值的影响，也不能排除同机负载、采样空窗或共享资源的影响。'
        '所有实测值保留，长耗时与控制保护的对应时刻见[失败与时序](failure-review.md)。','',
        '## 预算与各副本依据','',
        f"已核对 {b['forecasts']} 次整十车预测和 {len(rows)} 个派发副本的收尾计时。"
        f"另有 {len(b['paused_before_admission'])} 个准入前暂停的副本。"
        f"本批实采 {b['used_ns']/3.6e12:.3f} 小时，剩余 {max(0,limit-b['used_ns']/3.6e12):.3f} 小时。{grant}"
        f"新增空间额度剩余 {b['remaining_bytes']/2**30:.2f} GiB。预算原件见[逐次记录](../../../../S/runs/Q28-R1-budget.jsonl)。"
        f"各次预检的规则版本均为 `{report['version']}`。重开按每个副本独立计数，可重复覆盖相同场景。"
        '首段禁借场地重开不计入专项列。'
        f"本轮实跑涉及 {len({r['implementation'] for r in rows if r['runs'] or r.get('interruptions')})} 个不同的 S 实现摘要。"
        '下表按实际派发顺序列出各副本。实现摘要可跨段沿用，同一段也可发生变更。'
        '规划与控制版本仍为 P1.0.0 和 C1.0.0。对照性能应先按运行号核对来源、实现与环境摘要，'
        '再看条件、触发和控制保护。位置编号不代表执行先后。'
        '下表的最短间隔取独立回执至本副本下一次派发预算的时间。','',
        '| 副本与原日志 | 段 | S 实现摘要前缀 | 历史实录 | 原场景重开 | 专项重开 | 完整录制 | 中断次数 | 就绪凭证 | 最短间隔 / ms | 常规步超过 500 ms |',
        '|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|'])
    if any(r['source']==retry_wait.SOURCE for r in rows):
        at=text.index('## 预算与各副本依据')+2
        text[at:at]=[
            '[4255 补测](../evidence/formal/position-4255.json)是该副本首车，归档对账后停派。'
            '服务原日志仅有派发前预算。[第 340 次容量补算](../evidence/formal/capacity-recovery-340.json)'
            '在补封后、收尾前追加，保留原派发记录。累计时间计入实采 245.836965723 秒和实际补封耗时各一次，'
            '停派等待与离线复核不计入。平台和算法原判均为证据不足。'
            '[4256 同条件补测](../evidence/formal/repair-4255.json)单列。','',
            '[4255 时序](../../../../S/runs/s-q11-a_2ivsov/timing/4255.json)有 3,646 个常规步，'
            '协调器峰值为 372 毫秒。结束包代码为 900，其总值 183,050 毫秒不计作单步长等待。'
            '同一包中两条规划记录分别为 44 毫秒与 0 毫秒。应查原始反馈标志，按模块名覆盖会丢失执行耗时。','',
            '4255 后的[收尾变更](../evidence/formal/migration-R1-s-q11-a_2ivsov.json)只对正式 Q26.1 中派车满 180 秒、'
            '尚未完成且未失败的末帧增加一次零超时回调收取。此操作计入 SDK 实测开销。'
            '对照[末帧复核](README.md#terminal-wait)中的收取区间、末帧资源和此前峰值。'
            '该区间是单调时钟时长，不能当作 CPU 时间从原始指标中扣除，也不能单凭版本前后差值归因。','']
    if any(r['source']=='s-q11-pqel1gul' for r in rows):
        at=text.index('## 预算与各副本依据')+2
        text[at:at]=[
            '第 210 车留档后发生异常，服务原日志没有例行预测。'
            '[第 210 次容量补算](../evidence/formal/capacity-recovery-210.json)在服务关闭后、收尾前按实算时间追加，'
            '独立核验原四次派发前计量、原日志与补算时间。','']
    if any(r['source']==boundary.SOURCE for r in rows):
        at=text.index('## 性能采样与逐车复核')+2
        text[at:at]=[
            '[4255 的关联补测 4256](../evidence/formal/repair-4255.json)先于诊断 4250、4251 和 4252 执行。'
            '前三次平台通过，算法失败。第 344 次实采为[诊断 4252](../evidence/formal/position-4252.json)，'
            '末帧与附加等待日志的时序未通过原核验。平台、算法均保留证据不足。'
            '本次只计原始实采和实际补封用时，没有新增整十次预测。'
            '[关联补测 4257](../evidence/formal/repair-4252.json)单列，当时剩余的两次诊断沿用 4253 和 4254。','']
    if any(r['source']==order_wait.SOURCE for r in rows):
        at=text.index('## 性能采样与逐车复核')+2
        text[at:at]=[
            '补测 4257、诊断 4253 和 4254 依次完成，三次平台均通过，算法均失败。'
            '3703 和 3715 两组各三次均未触发，3705 结束后正常记录了第 350 次容量预测。'
            '3799、3800 平台通过，算法失败。发车前 3801 首次写盘检查峰值 391.567 毫秒，'
            '原地两轮复核峰值 2.928、2.764 毫秒，末检峰值 7.868 毫秒，均通过后才发车。'
            '第 356 次实采[原始运行 3801](../evidence/formal/position-3801.json)的等待回调先于错误码，'
            '保留双项证据不足，计入全部原实采和一次实际补封用时。'
            '[补测 4265](../evidence/formal/repair-3801.json)与 3799 组追加的七次诊断 4258–4264 单列。','']
    if any(r['source']==order_retry.SOURCE for r in rows):
        at=text.index('## 性能采样与逐车复核')+2
        text[at:at]=[order_retry.STAGE_NOTE,'']
        for part in reversed(rows):
            if part['source']==terminal_retry.SOURCE:
                text[at+2:at+2]=[terminal_retry.STAGE_NOTE,'']
            v=part.get('validation')
            if v:
                actual='、'.join(map(str,v['archived']))
                archived=f'归档位置为 {actual}。' if actual else '未发车。'
                before=f"位置 {v['unstarted']} 已做派发预算，未发车。" if v['unstarted'] is not None else ''
                forecast='已核对第 360 次容量预测。' if v['forecast'] else ''
                label='4259 后的同版单车复核。' if v.get('basis')==terminal_retry.SOURCE else ''
                text[at+2:at+2]=[
                    f"{label}副本 {part['source']} 限 {v['limit']} 次，{archived}"
                    f"停派原因为「{v['reason']}」，首次请求来源为「{v['origin']}」。{before}{forecast}"
                    f"当时下一待执行位置为 {v['next']}，完整队列仍保留 S09 的 24 个原始位置。",'']
    if any(r['source']==audit_capture.missing.SOURCE for r in rows):
        at=text.index('## 性能采样与逐车复核')+2
        text[at:at]=[
            '[3682 组的第 2 次诊断（4249）](../evidence/formal/position-4249.json)在末帧前已读到相关日志。'
            '实收错误码和等待回调各比日志少一条。平台与算法原判均为证据不足。'
            '采集计时包括实际补封耗时，停派后等待复核的间隔不计入。'
            '[4255 为同条件关联补测](../evidence/formal/repair-4249.json)，保留 4248–4254 的七个诊断编号。','']
    if any(r['source']=='s-q11-joloof6i' for r in rows):
        at=text.index('## 性能采样与逐车复核')+2
        text[at:at]=[
            '在 [4213 的首次写盘超限](../../../../S/runs/s-q11-joloof6i/progress.jsonl)后，'
            '监测心跳超时发生在第一轮复检前。最后一次心跳仍列四项监测，无法判定超时原因。'
            '前八次实录均已归档并完成旁路复核。'
            '[关闭凭证](../evidence/formal/checkpoint-R1-s-q11-joloof6i.json)保留异常，'
            '未发车的 4213 不计入该副本的实采时间。'
            '[独立冷却复查](writer-s-q11-joloof6i-recheck.json)不计作发车检查。','']
    for r in rows:
        name=r['source']
        margin='—' if r['min_margin_ms'] is None else f"{r['min_margin_ms']:.3f}"
        text.append(f"| [{name}](../../../../S/runs/{name}/progress.jsonl) | {r['stage']+1} | "
                    f"`{r['implementation'][:12]}` | {r['history']} | {r['old']} | {r['special']} | "
                    f"{r['runs']} | {len(r.get('interruptions',[]))} | {r['serial']} | {margin} | {r['long_steps']} |")
    return '\n'.join(text)+'\n'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    result=inspect(args.source)
    for suffix,body in [('json',json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n'),
                        ('md',render(result))]:
        path=HERE/('stage-review.'+suffix)
        if args.save:
            path.write_text(body,encoding='utf-8')
        check(path.read_text()==body,'分段核对结果变化 '+path.name)
    print(args.source,len(result['parts']),result['recorded'],result['frames'],result['budget']['forecasts'])
