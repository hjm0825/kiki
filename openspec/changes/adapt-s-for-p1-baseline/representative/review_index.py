"""从已关闭的 Q28-R1 六份报告构建离线复核入口。只读档案，不启动平台。"""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import os
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent / 'evidence/formal'
RUNS = HERE.parents[3] / 'S/runs'
CATEGORIES = dict(zip((f'S0{i}' for i in range(1, 10)),
                      '单静态障碍物 多静态障碍物 窄通道 动态交通 Traffic区域许可 月台 obs_check 持续阻塞 故障恢复'.split()))
REPORTS = '基线总览 九类专项 失败用例 能力缺口 稳定性 基线版本'.split()
KINDS = {'original': '原始', 'retest': '补测', 'diagnostic': '诊断'}
METRICS = dict(accel='加速度',lat_acc='横向加速度',jerk='加加速度',steer_jitter='转向抖动',
               curvature_change='曲率变化',arrival_error='到达误差',completion='完成率',recovery='恢复成功率',
               boundary='越界',collision='碰撞',clearance='最小净距',unauthorized='违规通行',
               wrong_restart='错误恢复',duration='总耗时',mean_speed='平均速度',detour='绕行距离',
               wait='等待时间',invalid_stop='无效停车',response='响应时间',wrong_decision='错误决策',
               switches='切换次数',cpu_pct='规划 SDK 进程 CPU 峰值',rss_mib='常驻内存')
for family,title in [('planning','规划'),('control','控制')]:
    METRICS.update({family+'.'+k:title+v for k,v in dict(mean='平均耗时',p95='耗时 P95',p99='耗时 P99',
                                                        max='最大耗时',timeout='超时').items()})


def check(ok, message):
    if not ok:
        raise ValueError(message)


def compact(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(x):
    return sha(compact(x).encode())


def read(path):
    return json.loads(path.read_bytes())


def lines(name):
    return [json.loads(x) for x in (HERE / name).read_bytes().splitlines()]


def href(path):
    check(path.is_file() and path.resolve().is_relative_to(HERE.parents[3]), f'失效或越界的文件 {path}')
    return os.path.relpath(path, HERE)


def unique(rows, key):
    result = {row[key]: row for row in rows}
    check(len(result) == len(rows), f'重复的 {key}')
    return result


def source_directory(name):
    check(re.fullmatch(r's-q11-[a-z0-9_-]+', name), '无效来源')
    return RUNS / name


def load_reports(path):
    verification = read(path / 'verification.json')
    src = source_directory(verification['source'])
    receipt = EVIDENCE / f'checkpoint-R1-{src.name}.json'
    ck = read(receipt)
    db = 'S/runs/tad-sim/batches.sqlite'
    check(verification['signed_off'] is False and ck['source'] == src.name
          and ck['batch'] == verification['batch'] and ck['before_after_equal'] and not ck['services']
          and verification['ledger'] == ck['sha256'][db] == sha((src / db).read_bytes()), '断点、签认状态或关闭库不符')
    check(set(verification['files']) == {name + '.json' for name in REPORTS}, '报告集合不符')
    reports, links = {}, {}
    for name in REPORTS:
        p = path / 'reports' / (name + '.json')
        raw = p.read_bytes()
        check(sha(raw) == verification['files'][p.name], f'{name} 摘要不符')
        envelope = json.loads(raw)
        check(envelope['batch'] == ck['batch'] and envelope['report'] == name, f'{name} 标签不符')
        reports[name] = envelope['data']
        links[name] = href(p)
    check(verification['coverage'] == reports['基线总览']['coverage'], '总览数量不符')
    stops=ck.get('interruptions',[])
    version=reports['基线版本']
    check(stops==verification.get('interruptions',[])==reports['基线总览'].get('interruptions',[])
          ==reports['九类专项']['S09'].get('interruptions',[]) and
          {r['token'] for r in stops}==set(version.get('interruptions',{})), '独立中断的清单不符')
    if stops:
        import representative_interruption as inc
        for incident in inc.check_list(ck,expected=True):
            entry=version['interruptions'][incident.TOKEN]
            check(all(entry[k]==v for k,v in incident.marker().items()) and entry['condition']==incident.CID
                  and incident.TOKEN not in verification['records'] and incident.TOKEN not in version['recordings'],
                  '中断原件身份、场景或完整回放目录错配')
            incident.verified()
    links.update({'逐项核对': href(HERE / 'review-guide.md'), '待接入复核': href(HERE / 'waiting-review.md'),
                  '复算凭证': href(path / 'verification.json'), '关闭断点': href(receipt),
                  '选样': href(HERE / 'selection.md'), '待接入': href(HERE / 'waiting.jsonl'),
                  '延期': href(HERE / 'deferred.jsonl')})
    return verification, ck, reports, links


def verify_waiting(waiting, selected, intake):
    """未执行也要核对选样、重复号与输入，不能只对位置个数和状态。"""
    for n,item in waiting.items():
        group=selected[n]
        first=group['first']
        row=group['condition']
        initial=intake[first]
        check(item['first']==first and group['slots']==initial['slots']==list(range(first,first+3))
              and item['rep']==n-first+1 and item['condition']==row['id']==initial['condition']
              and item['cid']==group['cid']==initial['cid']==digest(row)
              and item['bundle']==initial['bundle'] and item['initial_receipt']==initial['receipt']
              and item['status']=='待接入' and item['checks']
              and all(item[k]==row[k] for k in ('category','clause','cases','params','seed','sensor_seed','trigger')),
              f'{n} 待接入位置与原条件、输入或首次凭证不符')
        for reason in item['checks']:
            path=HERE.parent / reason['reference']
            check(reason['reason'].strip() and reason['verification'].strip() and path.is_file()
                  and path.resolve().is_relative_to(HERE.parent) and path.stat().st_size>0,
                  f'{n} 待接入位置缺核验方法或底稿')


def registries():
    plan = read(HERE / 'selection.json')
    raw = gzip.decompress((EVIDENCE.parent / 'conditions/plan.json.gz').read_bytes())
    check(sha(raw) == plan['plan'], '冻结条件摘要不符')
    deferred = lines('deferred.jsonl')
    check(digest(deferred) == plan['deferred_digest'], '延期摘要不符')
    deferred, waiting = unique(deferred, 'slot'), unique(lines('waiting.jsonl'), 'slot')
    selected = {n: g for g in plan['groups'] for n in g['slots']}
    references = {g['first'] for g in plan['groups']}
    for slot, item in deferred.items():
        related = item['related_group_starts']
        check(related and related == sorted(set(related)) and set(related) <= references
              and item['priority'] in ('P0','P1','P2') and item['retest_trigger'],
              f'{slot} 延期关联、优先级或补测条件不全')
    verify_waiting(waiting,selected,unique(read(HERE / 'intake.json')['records'],'first'))
    local = read(HERE / 'integration-ready.json')
    ready = {g['first'] + j: g for g in local['records'] for j in range(3)}
    check({n: [t['reason'] for t in w['checks']] for n, w in waiting.items()} ==
          {n: g['reasons'] for g in local['blocked'] for n in g['slots']}, '待接入依据不符')
    pos = plan['positions']
    parts = [set(pos['实跑']), set(pos['缺口']), set(selected), set(deferred)]
    check([len(s) for s in parts] == [100, 252, 311, 3363]
          and set.union(*parts) == set(range(1, 4027)) and set(pos['延期']) == set(deferred)
          and set(pos['首段待准入']) | set(pos['待接入']) == set(selected)
          and set(waiting).isdisjoint(ready) and set(waiting) | set(ready) == set(pos['待接入']),
          '选样、待接入、延期清单分区不符')
    return pos, selected, ready, deferred, waiting


def recording(record, result, verification, ck_row):
    slot, token = record['slot'], result['run_id']
    check(result['locked'] is True and result['audit'] == 'verified'
          and re.fullmatch('[0-9a-f]{32}', token), f'{slot} 录制状态')
    evidence = verification['records'][token]
    old = source_directory(evidence['source'])
    current = source_directory(verification['source'])
    manifest = old / 'S/runs/tad-sim/runs' / token / 'manifest.json'
    replay = current / f'verified/replay-{slot}.json'
    archive = read(replay)
    entry = archive['entry']
    check(evidence['position'] == entry['slot'] == slot and token == archive['token'] == ck_row['token']
          and record['kind'] == ck_row['kind'] and old.name == entry['origin'] == ck_row['source']
          and archive['algorithm'] == result['algorithm'] and archive['platform'] == result['platform']
          and entry['manifest'] == ck_row['manifest_sha256'] == evidence['recording'] == sha(manifest.read_bytes())
          and ck_row['result_digest'] == entry['result'] == digest(result)
          and ck_row['archive_digest'] == entry['archive']
          and digest(archive) == evidence['replay'] == ck_row['replay'], f'{slot} 录制或回放绑定')
    # 早期事件没有副本内的位置凭证。以本次回放引用的摘要确定来源。
    proofs = (EVIDENCE / f'position-{slot}.json', old / f'verified/position-{slot}.json',
              current / f'verified/position-{slot}.json')
    proof = next((p for p in proofs if p.is_file() and digest(read(p)) == archive['proof']), None)
    check(proof is not None, f'{slot} 缺失位置凭证')
    receipt = read(proof)
    check(receipt.get('run_id', receipt.get('original')) == token
          and receipt['archive_sha256'] == entry['archive'], f'{slot} 位置凭证')
    moments, samples = archive['mapping'], archive['samples']
    check(len(samples) == evidence['samples'] == ck_row['samples'] and moments['start'] == 0
          and moments['last'] == result['last_ms'] and set(map(str, moments.values())) == set(samples)
          and moments.get('result') == result['ms'], f'{slot} 关键帧集合')
    labels = defaultdict(list)
    for key, ms in moments.items():
        labels[ms].append(key)
    frames = []
    for ms in sorted(labels):
        q = samples[str(ms)]
        frames.append([ms, labels[ms], q['x'], q['y'], q['speed'], q['target_speed'], q['collision']])
    readback = manifest.parent / 'module-readback.json'
    check(sha(readback.read_bytes()) == evidence['readback'], f'{slot} 参数回读摘要')
    received = read(readback)
    check(received['token'] == token and not received['differences'], f'{slot} 运行号或参数回读')
    review = result.get('review') or {}
    event = review.get('obstacle_event') or {}
    brief = {k: review[k] for k in ('mode', 'arrived', 'meters', 'observed', 'issues', 'checks',
                                     'independent_authorization') if k in review}
    if event:
        brief['event'] = {k: event[k] for k in ('status', 'reason', 'planning_input_confirmed',
                                                'sensor_confirmed') if k in event}
    if 'objects' in review and isinstance(review['objects'], dict):
        brief['objects'] = [[key, obj.get('visible'), obj.get('forwarded'),
                             obj.get('clearance_lower_m', {}).get('value'), obj.get('collision')]
                            for key, obj in review['objects'].items() if isinstance(obj, dict)]
    metrics = result.get('metrics', {})
    flags = {k: metrics.get(k, {}) for k, v in result.get('verdicts', {}).items() if v == '失败'}
    return dict(token=token, origin=old.name, platform=result['platform'], triggered=result.get('triggered'),
                drift=bool(result.get('drift')),
                reason=result['reason'], frames=frames, flags=flags, count=result['frame_count'],
                brief=brief, parameters=len(received['parameters']), safety=result.get('actual_failures') or {},
                outcome=result.get('outcome', {}).get('reason'),
                links={'原始清单': href(manifest), '参数回读': href(readback),
                       '位置凭证': href(proof), '回放时刻': href(replay)})


def check_counts(rows, coverage, label):
    for kind in KINDS:
        results = [r['result'] for r in rows if r['kind'] == kind]
        actual = [u for u in results if u and u['executed']]
        valid = [u for u in actual if u['platform'] == '通过' and not u.get('drift')]
        expected = dict(planned=len(results), recorded=sum(u is not None for u in results),
                        executed=len(actual), valid=len(valid),
                        triggered=sum(u.get('triggered') is True for u in actual),
                        rejected=sum(u.get('rejected') is True for u in actual),
                        drift=sum(u.get('drift') is True for u in actual),
                        passed=sum(u['algorithm'] == '通过' for u in valid),
                        unexecuted=sum(bool(u and not u['executed']) for u in results))
        for field in ('algorithm', 'platform'):
            expected[field] = dict(Counter(u[field] if u else '未登记' for u in results))
        for key, count in expected.items():
            check(coverage[kind][key] == count, f'{label} {kind} {key} 复算不符')


def attach_lease_review(ck, rows):
    """逐帧复核可以补充原判未列出的保护动作。原始记录与六份报告均保持不变。"""
    path=HERE/('lease-'+ck['source']+'.json')
    if not path.is_file():
        return
    evidence=read(path)
    findings=unique(evidence['runs'],'slot')
    check(evidence['source']==ck['source'] and evidence['records']==digest(ck['records'])
          and set(findings)=={r['slot'] for r in ck['records']},'控制窗口检查与关闭来源不符')
    for rec in ck['records']:
        n=rec['slot']
        q=findings[n]
        row=rows[n]
        check(q['token']==row['token'] and q['source']==row['origin'] and KINDS[q['kind']]==row['kind']
              and q['result']==rec['result_digest'] and q['archive']==rec['archive_digest']
              and q['frames']==row['count'] and q['platform']==row['platform']
              and q['algorithm']==row['status'],f'{n} 控制记录的来源或原判不符')
        stale=[r for r in q['stale'] if r['moving']]
        if not (q['motion'] or stale):
            continue
        row['links']['控制时效复核']=href(path)
        row['lease_review']=dict(
            halt=bool(q['halt']), stale=stale, spans=[dict(
                start=s['denied'][0]['ms'],end=s['denied'][-1]['ms'],
                before=s['before']['speed'],after=s['denied'][0]['speed'],
                accepted=s['after']['ms'] if s['after'] else None) for s in q['motion']])
        for p in sorted(HERE.glob(f'control-{n}-*-*.json')):
            detail=read(p)
            check(detail['slot']==n and detail['token']==row['token'] and detail['condition']==row['cid']
                  and detail['manifest']==rec['manifest_sha256'],f'{n} 控制报文窗口错配')
            row['links'][f"原始控制报文 {detail['frames'][0]['ms']} ms 起"]=href(p)
    for n in evidence['investigate']:
        row=rows[n]
        check('lease_review' in row and not row['lease_review']['halt'],'独立复核位置与原判冲突')
        row['lease_review']['comparison']=[i for i,q in findings.items() if i!=n and
            rows[i]['cid']==row['cid'] and rows[i]['triggered'] and q['platform']=='通过' and
            not rows[i]['drift'] and
            not q['halt'] and not q['spans'] and not q['stale']]


def build(path):
    verification, ck, reports, links = load_reports(path)
    positions, selected, ready, deferred, waiting = registries()
    checks = unique(ck['records'], 'slot')
    proofs = {}
    for p in (EVIDENCE / 'confirmed-gaps.json', EVIDENCE / 'direction-gaps.json'):
        details = read(p)
        code = digest(details)
        for group in details['groups']:
            for n in group['slots']:
                check(n not in proofs, f'{n} 缺口重叠')
                proofs[n] = (group['cid'], group['basis'], code, href(p))
    check(set(proofs) == set(positions['缺口']), '缺口位置不符')
    sections = reports['九类专项']
    access = reports['基线总览']['representative'].get('access', {})
    locations = {n: k for k, slots in access.get('positions', {}).items() for n in slots}
    if access:
        check(set(locations) == set(selected)
              and sum(map(len, access['positions'].values())) == len(locations)
              and set(access['positions']['待接入']) == set(waiting), '报告的代表位置分区不符')
    failures = unique(reports['失败用例'], 'slot')
    gaps = unique(reports['能力缺口'], 'slot')
    check(set(sections) == set(CATEGORIES), '专项编号')
    conditions, rows, entries, seen = {}, [], [], set()
    for category, section in sections.items():
        part = []
        for group in section['groups']:
            condition = group['condition']
            cid = digest(condition)
            check(category == condition['category'] and cid not in conditions, f'{category} 条件或归类有误')
            conditions[cid] = {k: condition[k] for k in (
                'category', 'name', 'id', 'cases', 'clause', 'trigger', 'seed', 'sensor_seed', 'params')}
            base = [r['slot'] for r in group['slots'] if r['kind'] == 'original']
            check(len(base) == 3 and sorted(base) == list(range(min(base), min(base)+3)), f'{cid} 三次位置')
            for row in group['slots']:
                slot, result, kind = row['slot'], row['result'], row['kind']
                stopped=bool(result and slot in (3943,3945,4276))
                if stopped:
                    from representative_interruption import SLOTS
                    inc=SLOTS[slot]
                    inc.check_result(result)
                    check(inc.marker() in ck['interruptions'] and cid==inc.CID and kind==inc.KIND
                          and row.get('retest_of')==inc.PARENT and row['rep']==inc.repetition and slot not in checks and slot not in gaps,'中断身份或分区冲突')
                check(slot not in seen and row['batch'] == ck['batch'] and row['cid'] == cid
                      and (slot <= 4026) == (kind == 'original') and slot > 0
                      and (not result or stopped or result['condition'] == cid), f'{slot} 位置绑定')
                seen.add(slot)
                part.append(row)
                entry = dict(slot=slot, cid=cid, kind=KINDS[kind], rep=row['rep'], first=min(base))
                if 'retest_of' in row:
                    entry['parent'] = row['retest_of']
                if slot in selected:
                    g = selected[slot]
                    check(g['cid'] == cid and g['condition'] == condition, f'{slot} 选样错配')
                    entry['selection'] = g['reason']
                    if access:
                        check((locations[slot] == '实跑') == bool(result and result['executed']), f'{slot} 接入结果')
                        entry['access'] = locations[slot]
                if slot in ready:
                    check(ready[slot]['cid'] == cid, f'{slot} 接入错配')
                if slot in deferred:
                    z = deferred[slot]
                    check(result is None and z['cid'] == cid and z['rep'] == row['rep'], f'{slot} 延期错配')
                    entry.update(status='延期', reason=z['reason'], priority=z['priority'],
                                 recheck=z['retest_trigger'], related=z['related_group_starts'])
                elif slot in waiting:
                    z = waiting[slot]
                    check(result is None and z['cid'] == cid and z['rep'] == row['rep'] and z['checks'],
                          f'{slot} 缺少接入依据')
                    entry.update(status='待接入', reason='。'.join(t['reason'] for t in z['checks']),
                                 checks=[dict(requirement=t['verification'], link=href(HERE.parent / t['reference']))
                                         for t in z['checks']])
                elif result is None:
                    check(slot in selected or kind != 'original', f'{slot} 未执行无依据')
                    state = locations.get(slot, '尚未执行')
                    entry.update(status='待采集', reason=f'{state}。该关闭断点尚无本位置记录，须经现场准入。')
                elif stopped:
                    raw=source_directory(inc.SOURCE)/inc.STATE/'runs'/inc.TOKEN
                    entry.update(status='执行中断',platform=result['platform'],reason=result['reason'],
                                 origin=inc.SOURCE,interruption=inc.marker(),
                                 links={'原始清单':href(raw/'manifest.json'),'SDK 执行记录':href(raw/'sdk-execution.json'),
                                        '原始错误':href(raw/'worker-error.log'),'中断凭证':href(EVIDENCE/f'interruption-{slot}.json'),
                                        '独立核对':href(HERE/f'stopped{slot}/audit.json'),
                                        '关联补测依据':href(EVIDENCE/f'repair-{slot}.json')})
                    terminal=inc
                    if inc.RETRY in SLOTS:
                        terminal=SLOTS[inc.RETRY]
                        check(terminal.PARENT==slot and terminal.marker() in ck['interruptions'],
                              '未登记的中断补测')
                        entry['links']['后继补测中断']=href(EVIDENCE/f'interruption-{terminal.SLOT}.json')
                    if inc.PARENT:
                        entry['links']['原始中断']=href(EVIDENCE/f'interruption-{inc.PARENT}.json')
                        entry['links']['本次拒绝原件']=href(raw/'lp-rejection.json')
                    if terminal.RETRY in checks:
                        check(terminal.require_vehicle_release(ck),'关联补测未通过独立复核')
                        entry['links']['补测与双观察复核']=href(EVIDENCE/f'lp-recovery-{terminal.RETRY}.json')
                elif result['executed']:
                    check(slot in selected or slot in positions['实跑'] or kind != 'original', f'{slot} 计划外执行')
                    entry.update(status=result['algorithm'], **recording(row, result, verification, checks.pop(slot)))
                else:
                    check(slot in positions['缺口'] and result['algorithm'] == '不支持', f'{slot} 缺口错配')
                    check(proofs[slot][:3] == (cid, result['basis'], result['proof']), f'{slot} 缺口依据不符')
                    entry.update(status=result['algorithm'], reason=result['reason'], proof=result['proof'],
                                 basis=proofs[slot][3])
                if entry['status'] in ('失败', '执行中断', '场景无效'):
                    fail = failures.pop(slot)
                    check(fail['result'] == result and fail['cid'] == cid and fail['data'] == condition
                          and (result.get('ms') is None if stopped else result['ms'] is not None), f'{slot} 失败入口')
                if slot in gaps:
                    gap = gaps.pop(slot)
                    check(result == gap['result'] and cid == gap['cid'] and gap['data'] == condition,
                          f'{slot} 缺口入口')
                    entry['gap'] = gap['verification']
                elif entry['status'] in ('不支持', '证据不足'):
                    raise ValueError(f'{slot} 缺少能力缺口记录')
                entries.append(entry)
        check_counts(part, section['coverage'], category)
        rows.extend(part)
    check_counts(rows, verification['coverage'], '全体')
    check(len(conditions) == 1342 and set(range(1, 4027)) <= seen and not failures and not gaps and not checks
          and {x['token'] for x in entries if 'token' in x} == set(verification['records']), '位置或报告条目遗漏')
    check([e['interruption'] for e in entries if 'interruption' in e]==ck.get('interruptions',[]),
          '逐项索引与独立中断数量不符')
    by_slot = unique(entries, 'slot')
    attach_lease_review(ck,by_slot)
    check(METRICS.keys()==reports['基线版本']['rules']['metrics'].keys(),'核验指标名称或范围改变')
    for e in entries:
        if 'parent' in e:
            check(e['parent'] < e['slot'] and by_slot[e['parent']]['cid'] == e['cid'], f"{e['slot']} 补测关联")
    return dict(batch=verification['batch'], source=verification['source'], snapshot=path.name,
                reports=links, categories=CATEGORIES, counts=verification['coverage'],
                rules=reports['基线版本']['rules']['metrics'],metric_names=METRICS,
                conditions=conditions, rows=sorted(entries, key=lambda e: e['slot']))


def render(payload):
    template = (HERE / 'review_index.template.html').read_text(encoding='utf-8')
    check(template.count('__Q28_DATA__') == 1, '模板缺少唯一数据位置')
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    safe = raw.replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
    return template.replace('__Q28_DATA__', safe)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', help='已关闭的报告目录名，例如 snapshot-R1-627')
    parser.add_argument('--check', action='store_true', help='与已生成页面进行逐字核对')
    args = parser.parse_args()
    check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+', args.snapshot), '须指定 R1 快照目录名')
    data = build(EVIDENCE / args.snapshot)
    html = render(data).encode('utf-8')
    out = HERE / 'review.html'
    if args.check:
        check(out.read_bytes() == html, '页面与快照不一致')
    else:
        out.write_bytes(html)
    print(out, data['snapshot'], data['source'], sha(html), len(data['conditions']), len(data['rows']),
          sum(len(r.get('frames', ())) for r in data['rows']), Counter(r['status'] for r in data['rows']))
