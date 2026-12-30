"""Native read-only cross-check of timeouts, queue receipts and selected SDK control frames."""
from P2.tests.native_review import q
from .contract import ensure
from .verify import append, picture

AREA = '#product-module-evidence .p2-storage'

LEASE = AREA+' .p2-lease-windows'


def lease_view(w, record, slot, entry):
    """Read all cells on both surfaces, including the expandable ordinary waits."""
    collapse = LEASE+' > details'
    extra = w.js('!!'+q(collapse))
    if extra:
        w.click(q(collapse+' > summary'))
        w.wait(q(collapse)+'.open')
    fields = w.js("""(area=>({
      count:area.querySelector('[data-lease-count]')?.dataset.leaseCount??null,
      missing:area.textContent.includes('缺证'),
      rows:[...area.querySelectorAll('[data-lease-row]')].map(tr=>
        [tr.dataset.leaseRow, [...tr.cells].map(c=>c.textContent),
         tr.querySelector('[data-lease-start-at]')?.dataset.leaseStartAt??null,
         tr.querySelector('[data-lease-next-at]')?.dataset.leaseNextAt??null]),
      fits:area.scrollWidth<=area.clientWidth+1&&area.closest('section').scrollWidth<=area.closest('section').clientWidth+1
    }))("""+q(LEASE)+')')
    ensure(fields['fits'], '相邻回执表横向裁切')
    if extra:
        w.click(q(collapse+' > summary'))
        w.wait('!'+q(collapse)+'.open')
    w.js(q(LEASE)+'.scrollIntoView({block:"center"})')
    picture(w,'modules-'+str(slot)+'-lease-'+entry,run_id=record.run_id)
    return fields


def _lease_check(record, data, view):
    """Independently reconstruct the bounds from logged planner windows and C1 samples."""
    import hashlib
    import json
    import math
    from fractions import Fraction

    def edge(seconds, direction):
        raw = Fraction(math.nextafter(seconds, direction))*10**9
        return math.floor(raw) if direction<0 else math.ceil(raw)

    source = data['control']['leases']
    if 'unavailable' in source:
        ensure(view['missing'] and view['count'] is None and not view['rows'], '续期缺证时不可定位')
        return None
    session = record.path.parents[1]/'sessions'/record.run_id

    def receipt(name):
        file = name+'.json'
        raw = (session/file).read_bytes()
        ensure(hashlib.sha256(raw).hexdigest()==data['sha256'][file], '续期复核期间原件变化')
        obj = json.loads(raw)
        ensure(obj['token']==record.run_id, '续期时间线跨运行')
        return obj
    planning = receipt('planning-deadlines')
    control = receipt('control-deadlines')
    dispatch = receipt('dispatch-deadlines')
    writes = receipt('planning-archive-writes')
    ensure(source['scope']=='c1_adjacent_receipts' and source['boundary_ns']==500_000_000 and
           source['run_id']==record.run_id and source['clock']==planning['clock']==control['clock']==dispatch['clock']
           and dispatch['coordinator_time_ns']==source['clock']['namespace'] and writes['clock']=='monotonic_ns'
           and source['controller_pid']==control['pid'], '续期时间线来源不符')
    events = [w for w in writes['steps'] if w['blocked_after']>w['blocked_before']]
    rows = source['rows']
    ensure([x['ms'] for x in rows]==[v['sdk_ms'] for v in events] and len(view['rows'])==len(events),
           '帧内等待定位数量或顺序不符')
    lookup = {key:(cells,a,b) for key,cells,a,b in view['rows']}
    points = {}
    for p in source['receipts']:
        ms = p['ms']
        f = record.at(ms)['frame']
        c = f['p2']['control']
        a = f['p2']['decision']['permission']
        z = c['diagnostics']
        t = planning['steps'][ms//50]['timer']
        ensure(f['sim_ms']==f['sdk_ms']==ms and c['receipt']['accepted'] is p['accepted'] and
               f['p2']['planner_pid']==p['planner_pid'] and z['controller_pid']==source['controller_pid']
               and z['service']==source['service'] and z['lease_received'] is True and z['lease_reason']=='accepted'
               and t['arm_done_ns']<=edge(p['lease_receive_s'],-math.inf)
               and edge(p['lease_receive_s'],math.inf)<=f['resources']['wall_ns']<=writes['steps'][ms//50]['before_ns']
               and p['move'] is a['move'] and p['grant']==a['grant']==c['receipt']['grant'] and
               p['seq']==z['request_seq']==z['measurement_sequence']==ms//50+1 and p['reason']==c['reason']
               and p['wall_ns']==str(f['resources']['wall_ns']) and
               all(p[k]==str(t[k]) for k in ('arm_ns','arm_done_ns','read_before_ns')) and
               all(p[k]==z[k] for k in ('lease_receive_s','lease_gap_s','lease_received','lease_reason',
                      'lease_enabled','lease_closed','tracker_executed','authority_phase')),
               '相邻回执、授权或规划时钟与原始帧不符')
        points[ms]=p
    first = None
    hits = 0
    for x,w in zip(rows,events):
        ms = x['ms']
        prev,nxt = points[ms],points.get(ms+50)
        start,end = w['before_ns'],w['after_ns']
        wait = w['blocked_us_after']-w['blocked_us_before']
        ensure(w['blocked_after']==w['blocked_before']+1 and x['before_ns']==str(start)
               and x['after_ns']==str(end) and x['wait_us']==wait, '累计等待与单次追加窗口不同')
        cells,a,b = lookup[str(ms)]
        ensure(a==str(ms) and b==(str(ms+50) if nxt else None), '实收定位时刻不符')
        prior = '已关闭' if prev['lease_closed'] else '已使能' if prev['lease_enabled'] else '未使能'
        want=[f'{ms/1000:.3f} s',prior,f'{wait/1000:.3f}']
        if nxt is None:
            ensure(ms==record.manifest['last_ms'] and x['boundary']=='last' and x['remainder_upper_ns'] is None
                   and cells==want+['缺后拍','缺证','无后拍','缺证','缺证'], '末拍不得推断后续实收')
            continue
        low = edge(prev['lease_receive_s'], -math.inf)
        hi = edge(prev['lease_receive_s'], math.inf)
        ensure(nxt['lease_gap_s']==nxt['lease_receive_s']-prev['lease_receive_s'] and
               hi<=start<end<edge(nxt['lease_receive_s'],-math.inf) and 0<=1000*wait<=end-start,
               '入队等待不在同一对实收之间')
        rest = edge(nxt['lease_receive_s'],math.inf)-low-1000*wait
        # The latest possible start and earliest possible end must straddle
        # both endpoints of the conservative boundary enclosure.
        if end-1000*wait < low+500_000_000 and start+1000*wait > hi+500_000_000:
            label,boundary = '已跨过','crossed'
            hits+=1
            if first is None or not nxt['accepted']:
                first=ms
        elif end<low+500_000_000 or start>hi+500_000_000:
            label,boundary = '未跨过','outside'
        else:
            label,boundary = '未证','uncertain'
        lease = '已收 / '+('使能' if nxt['lease_enabled'] else '未使能')+' / '+('已关闭' if nxt['lease_closed'] else '未关闭')
        state = ('接受' if nxt['accepted'] else '拒绝')+' / '+('执行' if nxt['tracker_executed'] else '未执行')
        ensure(nxt['lease_received'] and x['boundary']==boundary and x['remainder_upper_ns']==rest and
               cells==want+[label,f'{(rest+999)//1000/1000:.3f}',f'{(ms+50)/1000:.3f} s',lease,state],
               '续期边界、其余时间上界或实际控制状态不同')
    ensure(view['count']==str(hits) and view['missing']==any(x['boundary']=='last' for x in rows),
           '跨 500 ms 的等待总数或尾帧状态不符')
    return first


def expand(w, record, proof, raw, slot):
    data = proof['storage']
    w.click(q(AREA+' > summary'))
    w.wait(q(AREA)+'.open')
    if 'unavailable' in data:
        ensure('缺证' in w.js(q(AREA+' > summary')+'.textContent') and
               not w.js('!!'+q(AREA+' button')), '计时缺证时不可定位')
        return None
    run = record.run_id
    ensure(w.js(q(AREA)+'.dataset.storageRun') == run and data['run_id'] == run and raw(w, 'storage') == data,
           '时间线原件、运行号或载入证据不一致')
    table = w.js("""(area=>{
      const entries=tag=>[...area.querySelectorAll('tr[data-storage-'+tag+']')].map(row=>
        [row.getAttribute('data-storage-'+tag),[...row.cells].map(c=>c.textContent)])
      return {counts:entries('queue'),ticks:entries('sample'),heads:entries('head'),
        peak:Number(area.querySelector('[data-storage-peak]').dataset.storagePeak),
        marks:[...area.querySelectorAll('[data-backlog-at]')].map(b=>
          [Number(b.dataset.backlogAt),b.textContent,b.classList.contains('p2-backlog-peak')]),
        head_links:[...area.querySelectorAll('[data-head-at]')].map(b=>Number(b.dataset.headAt)),
        fits:area.scrollWidth<=area.clientWidth+1&&area.closest('section').scrollWidth<=area.closest('section').clientWidth+1,
        panel:[area.clientWidth,area.scrollWidth,window.innerWidth,window.innerHeight],
        crossings:area.querySelector('[data-storage-crossings]').dataset.storageCrossings,
        links:[...area.querySelectorAll('[data-storage-at]')].map(b=>Number(b.dataset.storageAt))}
    })("""+q(AREA)+')')
    ensure(table['fits'], '计时表格横向裁切 · '+str(table['panel']))
    crossings = data['waits']['proven_crossings_ms']
    ensure(table['links'] == data['control']['sampled_ms'] and table['crossings'] == str(len(crossings))
           and len(table['counts']) == 2 and len(table['ticks']) == len(table['links']), '控制样本或等待计时遗漏')
    for key, cells in table['counts']:
        r = data[key+'_queue']
        ensure(cells[1:] == [f"{r['peak_items']} / {r['max_items']}",f"{r['committed']} / {r['received']}",
                             str(r['blocked']),f"{r['blocked_us']/1000:.3f}",f"{r['drain_us']/1000:.3f}"],
               '队列显示值与接收统计不符')
    backlog = data['backlog']
    peak = backlog['peak']['ms']
    ensure(table['peak'] == peak and table['marks'] == [
        [x['ms'], f"{x['ms']/1000:.3f} s · ≥ {x['pending_frames_min']} 帧", x['ms'] == peak]
        for x in backlog['checkpoints']], '积压时刻、下界或标记不符')
    heads = backlog['crossings']
    ensure(len(heads) == len(table['heads']) and table['head_links'] == [x['head_ms'] for x in heads],
           '跨限时的 SDK 队头索引缺失')
    for (key, cells), x in zip(table['heads'], heads):
        kind = '事件' if x['kind'] == 'event' else '帧'
        ensure(key == str(x['ms']) and cells == [
            f"{x['ms']/1000:.3f} s", f"{x['head_ms']/1000:.3f} s", f"{kind} #{x['block']}",
            f"{(x['elapsed_min_ns']//1_000_000)/1000:.3f} s", f"{x['diagnostics_pending_min']} 条"],
            '队头、下界或时间取整不符')
    focus = heads[0]['head_ms'] if heads else peak
    field = 'head' if heads else 'backlog'
    ensure(record.at(focus)['frame']['sim_ms'] == focus, '下界定位缺少原始帧')
    expired = data['clocks']['expirations_ms']
    steps = {e['ms']:e for e in data['waits']['spans']}
    for (key, cells), point in zip(table['ticks'], data['control']['samples']):
        ms = int(key)
        frame = record.at(ms)['frame']
        state = frame['p2']['control']
        receipt, diag = state['receipt'], state['diagnostics']
        ensure(frame['sim_ms'] == point['ms'] == ms and point['reason'] == state['reason']
               and all(point[k] is receipt[k] for k in ('accepted','stopped'))
               and all(point[k] == diag[k] for k in ('lease_received','lease_enabled','lease_closed','lease_gap_s',
                                                     'tracker_executed','authority_phase','stationary_ms')),
               '回读与原始执行反馈不同')
        step = steps.get(ms)
        wait = '无' if not step or not step['count'] else f"{step['wait_us']/1000:.3f}"+(' · 跨限' if ms in crossings else '')
        timeout = '、'.join(v for k,v in [('planning','规划'),('control','控制')] if ms in expired[k]) or '无'
        yes = lambda v:'是' if v else '否'
        ensure(cells == [f'{ms/1000:.3f} s',wait,timeout,yes(diag['lease_received'])+' / '+yes(diag['lease_enabled']),
                         '首拍' if ms == 0 else f"{diag['lease_gap_s']*1000:.3f}",'接受' if receipt['accepted'] else '拒绝',
                         '执行' if diag['tracker_executed'] else '未执行',diag['authority_phase']+' / '+yes(receipt['stopped'])],
               '归档时限、租约使能、控制接受或执行的显示值不同')
    first = data['control']['first_rejected']
    tick = first['ms'] if first else record.manifest['last_ms']
    ensure(tick in table['links'], '关键实收帧无法定位')
    w.js(q(AREA)+'.scrollIntoView({block:"start"})')
    picture(w,'modules-'+str(slot)+'-storage',run_id=run)
    evidence = q(AREA+' .p2-backlog')
    w.js(evidence+'.scrollIntoView({block:"center"})')
    picture(w,'modules-'+str(slot)+'-queue',run_id=run,ms=focus)
    table['leases'] = lease_view(w,record,slot,'report')
    start = _lease_check(record,data,table['leases'])
    button = q(AREA+' [data-storage-at="'+str(tick)+'"]')
    w.js(button+'.scrollIntoView({block:"center"})')
    ensure(w.js("""(b=>{const r=b.getBoundingClientRect()
      return document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)===b
    })("""+button+')'), '计时定位按钮不可见')
    picture(w,'modules-'+str(slot)+'-receipt',run_id=run,ms=tick)
    if start is not None:
        field,focus,tick='lease-start',start,start+50
    append(w.work,'module-storage.jsonl',dict(run_id=run,tick=tick,table=table,timing=data,
                                               primary=field,focus=focus))
    return tick, field, focus, table['leases']
