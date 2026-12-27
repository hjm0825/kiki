"""Q28-R1 的追加式空间账。只在派车间隙清点，不读写正在采样的录制流。"""
from collections import Counter, defaultdict
from math import ceil
import json
import os
from pathlib import Path
import shutil
import stat
import time

from formal import BATCH, GIB, digest, require
from formal_archive import ReadLedger
from formal_gate import FIRST
from recording_storage import STORE, index
from release_store import digest_file
from representative import CHECKPOINT, VERSION, read
from representative_guard import BUDGET, TIME_APPROVAL, events, time_limit, time_stop, usage

LIMIT = 200 * GIB
MIB = 1024**2
PROBE = 200 * 128 * 1024
PILOT = '8b659eb9f538b6643227a5deea3b6c99ef11ae4ff33d7ee67a00d37ce898d544'
KINDS = ('original', 'diagnostic', 'retest')
CLASSES = (*KINDS, 'copies', 'monitoring', 'reports')
STATE = Path('S/runs/tad-sim')
STAGES = (('S01', 'S02'), ('S03', 'S04'), ('S05', 'S06', 'S07', 'S08', 'S09'))


def interruption_total(cases):
    """首份按已封存格式核对。后续按批准顺序逐项列示，字节和时间各计一次。"""
    from representative_interruption import ALL
    require(cases and tuple(cases)==ALL[:len(cases)],'中断预算顺序或数量不符')
    first=cases[0]
    if len(cases)==1:
        return dict(slot=first.SLOT,proof=first.PROOF,count=1,bytes=first.SIZE)
    return dict(count=len(cases),bytes=sum(c.SIZE for c in cases),
                items=[dict(slot=c.SLOT,proof=c.PROOF,bytes=c.SIZE,active_ns=c.ACTIVE_NS) for c in cases])


def history(path, required):
    """断点和启动凭证还会固定首尾摘要。缺行、改写、跨批、回退均不续采。"""
    if not path.exists():
        require(not required and not path.is_symlink(), '缺少跨段预算记录')
        return []
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1,
            '预算记录身份异常')
    chain = []
    last = CHECKPOINT
    count = used = 0
    from representative_interruption import ALL
    lost=[]
    for line in path.read_bytes().splitlines(keepends=True):
        require(line.endswith(b'\n'), '预算记录未提交')
        item = json.loads(line)
        data = item['data']
        require(item['hash'] == digest(data) and data['previous'] == last and
                data['version'] == VERSION and data['limit'] == LIMIT and
                data['completed'] >= count and data['used_ns'] >= used and
                sum(data['allocated'].values()) == data['bytes'] and
                set(data['allocated']) == set(CLASSES) and
                all(type(n) is int and n>=0 for n in data['allocated'].values()) and
                (not chain or all(data['allocated'][k]>=chain[-1]['data']['allocated'][k]
                                  for k in CLASSES)), '预算记录错配或回退')
        for case in ALL:
            if last==case.HEAD:
                require(data['point']=='收尾' and data['source']==case.SOURCE
                        and data['slot']==case.RETRY and data['completed']==case.COUNT
                        and data['used_ns']==case.USED_NS and data['stop']==case.REASON
                        and all(data['allocated'][kind]-chain[-1]['data']['allocated'][kind]==
                                (case.SIZE if kind==case.KIND else 0) for kind in KINDS),
                        '中断首笔预算未按原始停派计时或来源不符')
                lost.append(case)
        if lost:
            require(data.get('interruption')==interruption_total(lost)
                    and data['completed']>=lost[-1].COUNT and data['used_ns']>=lost[-1].USED_NS
                    and all(data['allocated'][kind]>=sum(c.SIZE for c in lost if c.KIND==kind)
                            for kind in {c.KIND for c in lost}),
                    '跨段中断计量缺失、重复或回退')
        else:
            require('interruption' not in data,'中断早于实际派发')
        count, used, last = data['completed'], data['used_ns'], item['hash']
        chain.append(item)
    require(chain, '空预算记录')
    return chain


def time_record(ticket, chain):
    """只有在原预算链上续采才可使用追加时长，不能从新建账本起算。"""
    limit = time_limit(ticket)
    if limit == BUDGET:
        return {}
    anchor = ticket['time_extension']['anchor']
    require(any(item['hash'] == anchor['budget'] and item['data']['source'] == anchor['source']
                and item['data']['point'] == '收尾' and item['data']['used_ns'] == anchor['used_ns']
                for item in chain), '追加采集时限缺少原关闭预算')
    return dict(time_approval=TIME_APPROVAL, time_limit_ns=limit)


def reconcile_budget(chain, ticket, log, *, closing, supplement=None):
    """对照服务的独立日志检查整行截断、每车和每十次核算。历史版本按原断点单独核验。"""
    anchor, = [i for i,r in enumerate(chain) if r['hash']==ticket['budget']]
    initial = chain[anchor]['data']
    require(initial['point']=='副本前' and initial['source']==ticket['source']
            and initial['used_ns']==ticket['used_ns'], '副本前预算错配')
    receipts = chain[anchor+1:]
    policy = time_record(ticket, chain[:anchor])
    check_rows = [initial]
    if not closing:
        stop = next(i for i,r in enumerate(receipts) if r['data']['point']=='收尾')
        check_rows.append(receipts[stop]['data'])
        receipts = receipts[:stop]
    for row in check_rows + [r['data'] for r in receipts]:
        actual = {k:row[k] for k in ('time_approval','time_limit_ns') if k in row}
        require(actual == policy, '票据与逐次实采时限不符')
        if policy and row['point'] in ('副本前','派发前'):
            require(not time_stop(row['used_ns'], ticket), '超出累计时限后创建副本或派车')
    require(all(r['data']['source']==ticket['out'] for r in receipts), '预算副本错配')
    if ticket.get('budget_format')!=2:
        require(ticket['revision']=='1b138a9521eb8127a428b514a920827fe0d054801be18e902b47c863c304a645'
                and ticket['source']=='s-q11-dwv8dk5j' and ticket['pause_after']==1 and
                [r['data']['slot'] for r in receipts if r['data']['point']=='派发前']
                ==[e['slot'] for e in log if e['event']=='开始'], '旧版首次暂停预算')
        return
    import representative_renewal as renewal
    from representative_wait_recovery import CASES as wait_cases
    recovered=[]
    if ticket.get('out')==renewal.CUT_IN_RETRY.SOURCE:
        renewal.verify_forecast_210(ticket,log,receipts)
        recovered=[receipts[-1]['data']['completed']]
    elif ticket.get('out')=='s-q11-a_2ivsov':
        from representative_capacity_recovery import verify_forecast_340
        require(ticket['out'] in wait_cases, '未登记第 340 次等待停派')
        verify_forecast_340(ticket,log,receipts,supplement,wait_cases[ticket['out']])
        recovered=[340]
        if not closing:
            final=check_rows[-1]
            require(final['source']==ticket['out'] and final['previous']==receipts[-1]['hash']
                    and final['completed']==340 and final['used_ns']==receipts[-1]['data']['used_ns'],
                    '第 340 次收尾与补算记录不符')
    elif ticket.get('out')=='s-q11-qiys2knz':
        from representative_capacity_recovery import verify_forecast_360
        require(ticket['out'] in wait_cases, '未登记第 360 次等待停派')
        fault=wait_cases[ticket['out']]
        verify_forecast_360(ticket,log,receipts,supplement,fault)
        recovered=[360]
        if not closing:
            final=check_rows[-1]
            require(final['source']==ticket['out'] and final['previous']==receipts[-1]['hash']
                    and final['completed']==360 and final['slot']==fault.RETRY==4267
                    and final['used_ns']==receipts[-1]['data']['used_ns']
                    and final['wall_ns']>receipts[-1]['data']['wall_ns'],
                    '第 360 次收尾、补测位置或累计时间与补算记录不符')
    indexes = [i for i,e in enumerate(log) if e['event'] in ('派发预算','容量预测')]
    markers = [log[i] for i in indexes]
    logged=receipts[:-1] if recovered else receipts
    require([e['head'] for e in markers]==[r['hash'] for r in logged], '派发预算日志缺失')
    for index, event, item in zip(indexes,markers,logged):
        data = item['data']
        if policy:
            require(data['used_ns']==usage(log[:index],ticket['used_ns']), '逐车预算与已归档耗时不符')
        require(data['completed']==event['completed'] and
                (event['event']=='派发预算' and data['point']=='派发前' and data['slot']==event['slot']
                 or event['event']=='容量预测' and data['point']=='每十次' and event['forecast']==data['forecast']),
                '预算摘要与进度不符')
    starts = [e['slot'] for e in log if e['event']=='开始']
    before = [e['slot'] for e in markers if e['event']=='派发预算']
    initial_count = initial['completed']
    multiples = [n for n in range(initial_count+1,initial_count+len(starts)+1) if n%10==0]
    import representative_lease_recovery as lease
    import representative_ld_recovery as ld
    import representative_interruption as interrupted
    if ticket.get('out') in interrupted.CASES:
        case=interrupted.CASES[ticket['out']]
        require(digest(ticket)==case.TICKET and digest(log)==case.LOG
                and supplement is None and initial_count==case.COUNT-len(case.ORDER) and not multiples
                and tuple(before)==tuple(starts)==case.ORDER
                and receipts[-1]['data']['completed']==case.COUNT-1
                and receipts[-1]['data']['used_ns']==case.BEFORE_NS
                and log[-2]['ns']-log[-4]['ns']==case.ACTIVE_NS,'中断前预算或计时错配')
        end=case.HEAD
        if not closing:
            final=check_rows[-1]
            require(final['source']==case.SOURCE and final['previous']==end
                    and final['slot']==case.RETRY and final['completed']==case.COUNT
                    and final['used_ns']==case.USED_NS and final['stop']==case.REASON
                    and final['interruption']==interruption_total(interrupted.ALL[:case.NUMBER]),
                    '中断收尾或补测优先级错配')
    elif ticket.get('out') in wait_cases:
        wait=wait_cases[ticket['out']]
        # 3801 之前本副本已正常完成第 350 次容量核算。保留原始预测，
        # 不为第 356 次补算，也不能把此前第 340 次的补算移至此处。
        regular=[]
        if ticket['out']=='s-q11-q4tdl6zz':
            regular=[350]
            require(not recovered and initial_count==344 and len(starts)==12
                    and [(m['completed'],m['head']) for m in markers if m['event']=='容量预测']
                    ==[(350,'794cdf6656e875b2d9ee901c40078d7f20c867afbecf63d82f8656f656a96924')],
                    '3801 关闭点的第 350 次正常容量预测缺失或发生变化')
            if not closing:
                final=check_rows[-1]
                require(final['source']==ticket['out'] and final['previous']==wait.HEAD
                        and final['completed']==356 and final['slot']==wait.RETRY==4265
                        and final['used_ns']==wait.BEFORE_NS+wait.ACTIVE_NS+wait.EXTRA_NS,
                        '3801 关闭点的预算头、补封计时或补测位置不符')
        require(digest(ticket)==wait.TICKET and digest(log)==wait.LOG and digest(supplement)==wait.SEAL
                and tuple(starts)==wait.ORDER and before==starts and initial_count==wait.RECORDS-181-len(starts)
                and multiples==regular+recovered and log[-1]['event']=='异常'
                and supplement['head']==wait.HEAD==logged[-1]['hash'] and logged[-1]['data']['used_ns']==wait.BEFORE_NS,
                '等待复核补封、派发前用时或预算错配')
        end=wait.CAPACITY_HEAD if recovered else wait.HEAD
    elif ticket.get('out')==ld.SOURCE:
        require(digest(ticket)==ld.TICKET and digest(log)==ld.LOG and digest(supplement)==ld.SEAL
                and tuple(starts)==ld.ORDER and before==starts and initial_count==307
                and multiples==[310,320] and log[-1]['event']=='异常'
                and supplement['head']==ld.HEAD and receipts[-1]['data']['used_ns']==ld.BEFORE_NS,
                '4238 补封、派发前用时或两次容量预测不符')
        end=ld.HEAD
    elif supplement is not None:
        import representative_motion_recovery as fault
        require(digest(supplement)==fault.SEAL and ticket['out']==fault.SOURCE
                and log[-1]['event']=='异常' and starts==[652] and initial_count==43,
                '补封与原始派发预算不符')
        end=supplement['head']
    elif ticket.get('out')==lease.SOURCE:
        require(digest(ticket)==lease.TICKET and digest(log)==lease.LOG and starts==[4117,973]
                and initial_count==56 and log[-1]['event']=='异常','973 停派预算或原日志变化')
        end=lease.HEAD
    elif ticket.get('out') in renewal.CASES:
        case=renewal.CASES[ticket['out']]
        require(digest(ticket)==case.TICKET and digest(log)==case.LOG and starts==list(case.STARTS)
                and initial_count==case.records-181-len(starts) and log[-1]['event']=='异常',
                '续租停派预算或原日志变化')
        end=case.HEAD
    else:
        end=log[-1]['budget']
    require(before[:len(starts)]==starts and len(before)-len(starts) in (0,1)
            and [e['completed'] for e in markers if e['event']=='容量预测']+recovered==multiples
            and end==(receipts[-1]['hash'] if receipts else ticket['budget']),
            '启动次数、每十次预测或收尾交接不符')


def append(path, data, expected):
    chain = history(path, expected != CHECKPOINT)
    require((chain[-1]['hash'] if chain else CHECKPOINT) == expected, '预算记录已变化')
    record = dict(data, version=VERSION, limit=LIMIT, previous=expected, wall_ns=time.time_ns())
    item = dict(hash=digest(record), data=record)
    with path.open('ab' if chain else 'xb') as f:
        f.write(json.dumps(item, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()+b'\n')
        f.flush()
        os.fsync(f.fileno())
    return item['hash']


def measure(root, seen, *, volatile=False):
    """按实际分配块计字节。硬链接去重，目录和链接只计自身，绝不遍历链接目标。"""
    try:
        st = root.lstat()
    except FileNotFoundError:
        if volatile:
            return 0
        raise
    key = (st.st_dev, st.st_ino)
    if key in seen:
        return 0
    seen.add(key)
    size = st.st_blocks * 512
    if stat.S_ISDIR(st.st_mode):
        try:
            for p in root.iterdir():
                size += measure(p, seen, volatile=volatile)
        except FileNotFoundError:
            if not volatile:
                raise
    return size


def inventory(copies, reports, records):
    """先按实录分摊，再统计副本其余内容，先前 103 的来源只作预测样本。"""
    seen = set()
    totals = dict.fromkeys(CLASSES, 0)
    samples = []
    import representative_interruption as interrupted
    for out, token, slot, kind, category in records:
        path = out/STATE/'runs'/token
        require(out in copies and kind in KINDS and path.resolve(strict=True) == path
                and not (path/STORE).is_symlink(), '本批实录路径异常')
        case=interrupted.matching(slot,token)
        if case:
            require(out.name==case.SOURCE and kind==case.KIND and category=='S09','中断位置或预算分类错配')
            case.raw(path,out.parents[1])
            size=measure(path,seen)
            require(size==case.SIZE,'未压缩前缀实际分配块变化或重复分摊')
            totals[kind]+=size
            samples.append(dict(slot=slot,kind=kind,category=category,size=size,interrupted=True))
            continue
        archive = index(path/STORE)
        require(archive['run'] == token and archive['manifest'] == digest_file(path/'manifest.json')
                and archive['source_bytes'] > 0, '锁定档案身份或容量不符')
        size = measure(path, seen)
        require(size > 0, '重复归档或缺少原件')
        totals[kind] += size
        samples.append(dict(slot=slot, kind=kind, category=category, size=size,
                            source=archive['source_bytes']))
    for out in copies:
        require(out.resolve(strict=True) == out, '预算副本路径异常')
        for k in ('native-waits', 'pressure', 'timing', 'verified', 'progress.jsonl',
                  'watch.json', 'desktop.log', 'pressure.log', 'native.log', 'post.log', 'audit.log'):
            totals['monitoring'] += measure(out/k, seen, volatile=True)
        for k in ('summary.json', 'deployment.json'):
            totals['reports'] += measure(out/k, seen, volatile=True)
        totals['copies'] += measure(out, seen, volatile=True)
    for path in reports:
        totals['reports'] += measure(path, seen, volatile=True)
    return totals, samples


def predict(pilot, recent, samples, selected, pending, allocated, copy_size, creating, *, stage=0):
    """按专项样本均值预测，另报按最近长窗样本估计的压力情形。"""
    remaining = Counter(selected.values())
    new = Counter()
    sizes = defaultdict(list)
    peaks = []
    for row in pilot:
        sizes[row['category']].append(row['bytes_after'])
        peaks.append(row['bytes_before'] + row['source_bytes']*102//100 + MIB)
    require(len(sizes) == 9 and all(len(v) == 3 and min(v) > 0 for v in sizes.values())
            and len(recent) == 36 and min(recent) > 0, '容量参考样本缺失')
    observed=[r for r in samples if not r.get('interrupted')]
    interrupted=[r for r in samples if r.get('interrupted')]
    from representative_interruption import ALL
    require(interrupted==[dict(slot=c.SLOT,kind=c.KIND,category='S09',size=c.SIZE,interrupted=True)
                          for c in ALL[:len(interrupted)]],'未核准或重复的容量中断样本')
    for r in observed:
        new[r['kind']] += 1
        sizes[r['category']].append(r['size'])
        peaks.append(r['size'] + r['source'] + r['source']*102//100 + MIB)
    for r in samples:
        if r['kind'] == 'original':
            require(selected.get(r['slot']) == r['category'], '实录与选样错配')
            remaining[r['category']] -= 1
    require(min(remaining.values()) >= 0, '重复原始位置')
    details = {}
    for cat, values in sorted(sizes.items()):
        details[cat] = dict(pilot=3, archived=len(values)-3, remaining=remaining[cat],
                            mean_bytes=ceil(sum(values)/len(values)))
    original = sum(r['remaining']*r['mean_bytes'] for r in details.values())
    count = sum(remaining.values())
    # 同一附加任务只计一次。已明确须执行的诊断和补测优先保留。
    extra = {k: max(pending.get(k, 0), ceil(count*(old+new[k])/(100+new['original'])))
             for k, old in (('diagnostic', 56), ('retest', 25))}
    long = recent + [s['size'] for s in observed]
    per_extra = ceil(sum(long)/len(long))
    future = {i for i,segment in enumerate(STAGES) if any(remaining[c] for c in segment)}
    if sum(pending.values()):
        future.add(stage)
    if not creating:
        future.discard(stage)
    copies = len(future)
    report_cost = max(2*MIB, ceil(allocated['monitoring']/max(1,len(observed))))
    overhead = copies*copy_size + (count+sum(extra.values()))*report_cost
    temporary = max([0] + [s['source'] for s in observed])
    archive = max(GIB, max(peaks)) + 16*MIB
    additional = sum(extra.values())*per_extra
    total = sum(allocated.values())
    normal = total + original + additional + overhead + archive
    stress = total + max(original, count*per_extra) + additional + overhead + archive
    if interrupted:
        details['S09']['interrupted']=len(interrupted)
    return dict(by_category=details, remaining=count, original_bytes=original,
                added_runs=extra, added_bytes=additional, pending=dict(pending),
                reference=dict(original=100+new['original'], diagnostic=56+new['diagnostic'],
                               retest=25+new['retest'], long_samples=len(long), mean_bytes=per_extra),
                copies=copies, copy_bytes=copy_size, monitoring_per_run=report_cost,
                overhead_bytes=overhead, peak_increment=archive, temporary_peak=temporary,
                writer_probe_bytes=PROBE, archive_temporary_reserve=max(peaks),
                projected_bytes=normal, shortfall=max(0, normal-LIMIT), stress_bytes=stress,
                stress_shortfall=max(0, stress-LIMIT), warning=stress>LIMIT)


def decision(used_ns, used, free, required, *, first=False, ticket=None):
    require(all(type(v) is int and v >= 0 for v in (used_ns, used, free, required)), '预算字段无效')
    stop = time_stop(used_ns, ticket)
    if stop:
        return stop
    if used + required > LIMIT:
        return '本批新增占用和下一步峰值将超过 200 GiB'
    if free < 50*GIB + max(GIB, required):
        return '下一步峰值或归档临时空间不足'
    if first and free < 80*GIB:
        return '首次派发前磁盘非正常状态'


def new_copies(root):
    """按 103 的祖先清单划界，按副本前预算凭证排序。备份重写 mtime 不影响计数。"""
    runs=root/'runs'
    source=runs/'s-q11-dwv8dk5j'
    require((source/'after.json').is_file(),'原始断点缺失')
    previous=source/STATE/'prior-archives.json'
    old={source}
    for name in read(previous) if previous.is_file() else []:
        stage=Path(name).parents[2]
        require(stage.parent==runs and stage/STATE==Path(name),'原始断点祖先路径')
        old.add(stage)
    # 103 之前的准入失败副本，见 collection.md 的 2s20q74q。它未发车也非来源祖先。
    rejected=runs/'s-q11-2s20q74q'
    if (rejected/'before.json').is_file():
        require((rejected/'after.json').is_file() and not (rejected/'prepare').exists()
                and not (rejected/'dispatch').exists(),'旧准入失败副本有新增操作')
        old.add(rejected)
    copies={p.parent for p in runs.glob('s-q11-*/before.json')}-old
    chain=history(runs/'Q28-R1-budget.jsonl',bool(copies))
    order={e['hash']:i for i,e in enumerate(chain) if e['data']['point']=='副本前'}
    ranked={}
    for folder in copies:
        require((folder/'prepare').is_file(),'未完成准备的副本，先复核')
        key=read(folder/'prepare')['budget']
        require(key in order and order[key] not in ranked,'副本创建时间链缺失或重用')
        ranked[order[key]]=folder
    return [ranked[i] for i in sorted(ranked)]


def review_copies(root, copies):
    names = {folder.name for folder in copies}
    return [p.parent for p in (root/'runs').glob('s-replay-*/viewer.json')
            if read(p)['folder'] in names]


def count_records(source, copies, selected):
    import representative_interruption as interrupted
    rows = {}
    todo = Counter()
    with ReadLedger(source/STATE).transaction() as db:
        for r in db.execute("""SELECT s.slot,s.kind,s.result,json_extract(c.data,'$.category') AS cat
               FROM slots s JOIN batches b ON s.batch=b.id
               JOIN conditions c ON c.config=b.config AND c.cid=s.cid
               WHERE s.batch=? AND (s.slot<=4026 OR s.slot>4107)""",(BATCH,)):
            n, kind = r['slot'], r['kind']
            if kind == 'original' and n not in selected:
                continue
            if r['result'] is None:
                if kind != 'original':
                    todo[kind] += 1
                continue
            v = json.loads(r['result'])
            case=interrupted.matching(n,v.get('run_id'))
            if case:
                require(kind==case.KIND and r['cat']=='S09','中断预算身份不符')
                case.check_result(v)
                case.stopped(db)
            else:
                require(v['executed'] and v['locked'] and v['audit']=='verified', '未封存位置不能核算预算')
            rows[n] = (v['run_id'], kind, r['cat'])
    records = []
    for out in copies:
        for e in events(out):
            if e['event'] == '开始':
                n = e['slot']
                require(n in rows and rows[n][0] == e['token'], '起车和预算位置不符')
                records.append((out, e['token'], n, *rows.pop(n)[1:]))
    require(not rows, '无法定位新增实录')
    return records, todo


class Capacity:
    """单实例锁内追加。部署前、每车前、每十车、段尾共用一条跨副本记录。"""
    def __init__(self, root, ticket, out=None):
        self.root, self.ticket, self.out = root, ticket, out
        self.copies = new_copies(root)
        if out:
            require(self.copies[-1:] == [out] and (out/'prepare').is_file()
                    and read(out/'prepare') == ticket, '预算与活动副本不符')
        self.source = out or root/'runs'/ticket['source']
        self.path = root/'runs/Q28-R1-budget.jsonl'
        chain = history(self.path, bool(self.copies) or ticket['used_ns'] > 0)
        self.time_record = time_record(ticket, chain)
        self.last = chain[-1]['hash'] if chain else CHECKPOINT
        self.previous = chain[-1]['data'] if chain else {}
        if out:
            require(ticket['budget'] in {i['hash'] for i in chain} and
                    any(i['hash']==ticket['budget'] and i['data']['point']=='副本前'
                        and i['data']['source']==ticket['source'] for i in chain), '副本前预算未核验')
        else:
            require([i['data']['source'] for i in chain if i['data']['point']=='收尾'] ==
                    [c.name for c in self.copies] and
                    self.previous.get('used_ns',0)==ticket['used_ns'], '上段预算不完整')
        change = root.parent/'openspec/changes/adapt-s-for-p1-baseline'
        self.evidence = change/'evidence/formal'
        self.docs = change/'representative'
        plan = read(self.docs/'selection.json')
        require(digest(plan) == ticket['selection'], '预算选样变化')
        self.selected = {n:g['condition']['category'] for g in plan['groups'] for n in g['slots']}
        pilot = self.evidence.parent/'pilot/storage.json'
        require(digest_file(pilot) == PILOT, '试跑容量凭证变化')
        self.pilot = read(pilot)['runs']
        self.recent = [measure(root/'runs'/r['source']/STATE/'runs'/r['token'], set())
                       for r in read(self.evidence/'checkpoint-103.json')['records'] if 68<=r['slot']<=103]
        # 副本中模块、地图、桌面索引及用户资料均独立。先按实际来源加启动余量预留。
        parts = [root/k for k in ('tools','adapter','maps','vehicle','vendor/tad-python-sdk-1.0.0',
                 'runs/tad-sim/modules/P1_Planning','runs/tad-sim/modules/C1_Control','release.json')]
        parts += [root/'runs'/ticket['source']/STATE/k for k in ('maps','sites','scene-snapshots',
                  'map-workspace','batches.sqlite','ego-config.sqlite','desktop','native-profile')]
        self.copy_size = sum(measure(p,set()) for p in parts) + 256*MIB
        self.admission_peak = sum(measure(root.parent/FIRST/k,set()) for k in
            ('runs','maps','sites','campaign-evidence','scene-snapshots'))

    def check(self, point, used_ns, slot=None, *, save=True, first=False, stop=None):
        creating = self.out is None
        records, pending = count_records(self.source, self.copies, self.selected)
        if not self.out and self.ticket.get('new_rechecks'):
            pending['retest']+=len(self.ticket['new_rechecks'])
        from representative_motion_recovery import SOURCE as motion_source
        from representative_lease_recovery import SOURCE as lease_source
        from representative_ld_recovery import SOURCE as clock_source
        from representative_wait_recovery import CASES as wait_cases
        from representative_renewal import CASES
        import representative_interruption as interrupted
        if self.source.name in (*interrupted.CASES,motion_source,lease_source,clock_source,*wait_cases,*CASES) and (point=='收尾' or not self.out):
            pending['retest']+=1
        base = (self.evidence/'checkpoint-103.json').stat().st_mtime_ns
        measured={v[2] for v in records}
        def changed(p):
            name=p.name
            if name.startswith(('snapshot-R1-','checkpoint-R1-','migration-R1-')):
                return True
            if name.startswith(('position-','log-receipt-','safety-','repair-')):
                suffix=p.stem.rsplit('-',1)[-1]
                if suffix.isdecimal() and int(suffix) in measured:
                    return True
            return p.lstat().st_mtime_ns > base
        reports = [self.path,self.docs,*filter(changed,self.evidence.iterdir())]
        viewers = review_copies(self.root, self.copies)
        allocated, samples = inventory([*self.copies,*viewers], reports, records)
        old = self.previous
        require(len(samples) >= old.get('completed',0) and used_ns >= old.get('used_ns',0),
                '已用预算回退')
        for k in CLASSES:
            # 文件轮转、清理或其它应用释放的空间均不能给本轮增加配额。
            allocated[k] = max(allocated[k], old.get('allocated',{}).get(k,0))
        forecast = predict(self.pilot, self.recent, samples, self.selected, pending,
                           allocated, self.copy_size, creating or point=='收尾',
                           stage=self.ticket.get('stage_index',0))
        forecast.update(admission_temporary_bytes=self.admission_peak, replay_copies=len(viewers))
        # 临时首测复查副本在发车前退出，与录制峰值取大值。
        if forecast['copies']:
            extra = max(0,self.admission_peak - forecast['peak_increment'])
            for key in ('projected_bytes','stress_bytes'):
                forecast[key] += extra
            forecast.update(shortfall=max(0,forecast['projected_bytes']-LIMIT),
                            stress_shortfall=max(0,forecast['stress_bytes']-LIMIT),
                            warning=forecast['stress_bytes']>LIMIT)
        count = len(samples)
        used = sum(allocated.values())
        required = forecast['peak_increment']
        if creating:
            required = self.copy_size + max(required,self.admission_peak)
        if point=='回放副本前':
            required = self.copy_size + GIB
        free = shutil.disk_usage(self.root).free
        replay = point in ('回放副本前','回放收尾')
        no_dispatch = point == '预览' and not save and self.ticket.get('next') is None
        reason = stop or decision(0 if replay or no_dispatch else used_ns, used, free, required,
                                  first=first or (creating and not replay), ticket=self.ticket)
        data = dict(point=point, source=self.source.name, slot=slot, completed=count,
                    used_ns=used_ns, allocated=allocated, bytes=used, remaining_bytes=max(0,LIMIT-used),
                    free_bytes=free, required_bytes=required, shortage_bytes=max(0,used+required-LIMIT),
                    disk_shortage_bytes=max(0,50*GIB+required-free), forecast=forecast, stop=reason,
                    **self.time_record)
        lost=[s for s in samples if s.get('interrupted')]
        expected=old.get('interruption',{}).get('count',0)+sum(self.last==c.HEAD for c in interrupted.ALL)
        cases=interrupted.ALL[:expected]
        require(len(lost)==expected and [s['slot'] for s in lost]==[c.SLOT for c in cases],
                '中断原件与跨段预算出现时点不符')
        if lost:
            data['interruption']=interruption_total(cases)
        if save:
            self.last = append(self.path, data, self.last)
            self.previous = data
        return data

    def verify(self):
        require(history(self.path, True)[-1]['hash'] == self.last, '预算记录丢失或漂移')
