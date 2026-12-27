"""在已启动的正式只读回放副本里，逐项点击现有验收入口。只读操作不启动仿真或发车。"""
import argparse
from collections import Counter
from io import BytesIO
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import time

from review_index import (CATEGORIES, EVIDENCE, HERE, KINDS, REPORTS, RUNS, check, digest, href,
                          load_reports, read, sha, source_directory)

DRIVER = Path('S/tools/tad_sim/desktop/verify.mjs')
NODE = Path('/usr/lib/chatgpt/resources/cua_node/bin/node')
TARGET = Path('S/runs/tad-sim/desktop-verification')
RENDERER = TARGET.parent / 'desktop/application/resources/app/build/electron'


def evidence_detail(row):
    """按能力缺口报告的实际入口复核。缺少判定时刻时只点开原始录制首帧。"""
    slot, u, follow = row['slot'], row['result'], row['verification']
    ms = u['ms']
    check(u['executed'] and u['locked'] and u['audit'] == 'verified' and u.get('run_id')
          and u['reason'].strip() and follow['target'] == '证据复查' and follow['requirement'].strip()
          and (ms is None or type(ms) in (int, float) and 0 <= ms <= u['last_ms'] and ms % 50 == 0),
          f'{slot} 缺证条目缺少实录、说明或有效定位')
    title = f"{row['data']['category']} · 位置 {slot} · {KINDS[row['kind']]} #{row['rep']}"
    if row.get('retest_of'):
        title += f" · 来源位置 {row['retest_of']}"
    title += ' · 证据不足' + (f' · {int(ms)} ms' if ms is not None else '')
    lines = u['reason'].strip().split('\n')
    reason = lines[-1].removeprefix('ValueError: ') if len(lines) > 1 else lines[0]
    return dict(report='能力缺口', heading=title, reason=reason,
                follow='证据复查 · ' + follow['requirement'],
                entry='回放判定帧' if ms is not None else '查看原始录制')


def tasks(snapshot, demo):
    verification, ck, reports, _ = load_reports(snapshot)
    plan = []
    rows = {}
    for cat, obj in reports['九类专项'].items():
        for group in obj['groups']:
            for r in group['slots']:
                check(r['slot'] not in rows, f"{r['slot']} 专项位置重复")
                rows[r['slot']] = (cat, group['condition']['cases'], r['kind'], r['result'])
    if demo:
        check(demo['source'] == verification['source'] and demo['snapshot'] == snapshot.name,
              '演示清单来源或快照变化')
        for item in demo['points']:
            slot, ms = item['slot'], item['ms']
            cat, cases, kind, u = rows[slot]
            check(kind == 'original' and u and u.get('executed') and u['locked']
                  and u['audit'] == 'verified' and u['platform'] == '通过'
                  and u.get('triggered') is True and not u.get('drift')
                  and type(ms) is int and ms >= 0 and ms % 50 == 0
                  and u['review']['frames'].get(item.get('event')) == ms
                  and item.get('label') and cat == item['category'], f'{slot} 演示位置或时刻无效')
            plan.append(dict(action='formal-sample', slot=slot, arg=u['run_id'], ms=ms, category=cat,
                             cases=cases, kind=kind, label=item['label'], triggered=u.get('triggered')))
    # 逐个核对有实录的缺证入口。未执行的不支持项按类别和依据各取一个原始位置。
    seen = set()
    expected = {n for n, (_, _, _, v) in rows.items() if v and v['algorithm'] in ('证据不足', '不支持')}
    for gap in reports['能力缺口']:
        slot = gap['slot']
        cat, cases, kind, u = rows[slot]
        check(slot in expected and gap['result'] == u and gap['data']['category'] == cat
              and gap['kind'] == kind, f'{slot} 能力缺口与专项不符')
        expected.remove(slot)
        if u['algorithm'] == '证据不足':
            detail = evidence_detail(gap)
            plan.append(dict(action='formal-evidence', slot=slot, arg=u['run_id'], ms=int(u['ms'] or 0),
                             category=cat, cases=cases, kind=kind, label=detail['entry'], evidence=detail))
            continue
        check(not u['executed'] and not u.get('run_id'), f'{slot} 不支持条目混入实录')
        if (cat, u['basis']) in seen:
            continue
        seen.add((cat, u['basis']))
        plan.append(dict(action='formal-gap', slot=slot, arg=cat, ms=0, category=cat, cases=cases,
                         kind=kind, label=u['basis']))
    check(not expected, '能力缺口遗漏专项位置')
    expected = {n for n, (_, _, _, v) in rows.items()
                if v and v['algorithm'] in ('失败', '场景无效', '执行中断')}
    for failure in reports['失败用例']:
        slot = failure['slot']
        cat, cases, kind, u = rows[slot]
        if u['algorithm'] == '执行中断':
            from representative_interruption import SLOTS,check_list
            inc=SLOTS[slot]
            inc.check_result(u)
            check(slot in expected and u == failure['result'] and slot == inc.SLOT and cat == 'S09'
                  and kind==failure['kind']==inc.KIND and failure['rep']==inc.repetition
                  and failure.get('retest_of')==inc.PARENT and verification['interruptions']==ck['interruptions']
                  and inc in check_list(ck,expected=True)
                  and inc.TOKEN not in verification['records'] and not u.get('completion') and u.get('ms') is None,
                  '中断与回放索引冲突')
            expected.remove(slot)
            plan.append(dict(action='formal-interruption', slot=slot, arg=inc.TOKEN, ms=u['last_ms'],
                             category=cat, cases=cases, kind=kind, label=u['algorithm']))
            continue
        check(slot in expected and u == failure['result'] and u['executed'] and u['locked']
              and type(u.get('ms')) in (int, float) and u['ms'] >= 0 and u['ms'] % 50 == 0,
              f'{slot} 失败缺少判定帧')
        expected.remove(slot)
        plan.append(dict(action='formal-report', slot=slot, arg=u['run_id'], ms=int(u['ms']),
                         category=cat, cases=cases, kind=kind, label=u['algorithm']))
    check(len({(t['action'], t['slot'], t['ms']) for t in plan}) == len(plan), '重复点验')
    check(not expected, '失败用例遗漏专项位置')
    distinct_actions(plan)
    for t in plan:
        if t['action'] in ('formal-gap', 'formal-interruption'):
            continue
        v = verification['records'][t['arg']]
        replay = source_directory(verification['source']) / f"verified/replay-{t['slot']}.json"
        data = read(replay)
        check(v['position'] == t['slot'] and digest(data) == v['replay'] and t['arg'] == data['token']
              and str(t['ms']) in data['samples'], f"{t['slot']} 回放索引不符")
        if t['action'] == 'formal-report':
            check(t['ms'] == data['mapping']['result'], f"{t['slot']} 判定时刻不符")
        if t['action'] == 'formal-evidence':
            decision = rows[t['slot']][3]['ms']
            check(data['algorithm'] == '证据不足' and data['mapping'].get('result') == decision
                  and t['ms'] == data['mapping']['start' if decision is None else 'result'],
                  f"{t['slot']} 缺证回放入口或判定时刻不符")
        t['origin'] = v['source']
        t['recording'] = v['recording']
    if demo and 'actions' in demo:
        check(demo['ledger']==verification['ledger'] and demo['actions']==digest(plan)
              and demo['snapshot']==snapshot.name and not demo['missing'],'已核定演示清单发生变化')
    return verification, plan


def regular(file):
    check(file.resolve(strict=True) == file and file.is_file() and file.stat().st_nlink == 1,
          f'点验副本内须为独立普通文件 {file.name}')
    return file


def folder(name, v, snapshot=None, *, require_review=False):
    check(re.fullmatch('s-replay-[0-9a-z_]{8}', name), '回放目录名称不符')
    path = RUNS / name
    check(path.resolve() == path and path.is_dir(), '回放目录位置不符')
    proof = read(regular(path / 'viewer.json'))
    check(proof['folder'] == v['source'] and proof['ledger'] == v['ledger']
          and sha((path / 'S/runs/tad-sim/batches.sqlite').read_bytes()) == v['ledger'],
          '回放副本来源或台账不符')
    check(regular(path / DRIVER).read_bytes() == (RUNS.parent.parent / DRIVER).read_bytes(),
          '点验驱动版本不同')
    check(not require_review or 'review' in proof, '正式点验须使用 --snapshot 绑定快照')
    if 'review' in proof:
        bound = proof['review']
        check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+', bound['snapshot'])
              and (snapshot is None or snapshot == bound['snapshot']), '点验快照名不符')
        manifest = EVIDENCE / bound['snapshot'] / 'verification.json'
        check(manifest.resolve(strict=True) == manifest and read(manifest) == v
              and sha(manifest.read_bytes()) == bound['sha256'] and bound['files'] == v['files'],
              '点验快照与副本凭证不符')
        server = DRIVER.parents[1] / 'probes/formal_replay.py'
        check(regular(path / server).read_bytes() == (RUNS.parent.parent / server).read_bytes(), '回放服务代码变化')
        for name in ('batches', 'native-replay', 'entry', 'layers', 'workspace'):
            file = DRIVER.with_name(name + '.js')
            data = (RUNS.parent.parent / file).read_bytes()
            check(regular(path / file).read_bytes() == data, f'点验代码变化 {file}')
            # launch.py 原样复制 native-replay，其余脚本替换本机接口地址。
            if name != 'native-replay':
                data = data.replace(b"'@@API@@'", b'"http://127.0.0.1:8786"')
            deployed = regular(path / RENDERER / ('t100-' + file.name))
            check(deployed.read_bytes() == data, f'实际部署与点验源码不同 {deployed.name}')
    return path


def review_id(view):
    proof = read(regular(view / 'viewer.json'))
    return digest([view.name, proof]) if 'review' in proof else None


def driver_ms(task):
    """保留冻结清单中的数值表示。驱动参数及回执文件名使用同一个精确整数。"""
    ms = task['ms']
    if task['action'] == 'formal-interruption':
        from representative_interruption import SLOTS
        slot = task['slot']
        inc = SLOTS.get(slot) if type(slot) is int else None
        check(inc is not None and task['arg'] == inc.TOKEN and task['kind'] == inc.KIND
              and task['category'] == 'S09' and type(ms) in (int, float)
              and ms == inc.LAST == (inc.FRAMES - 1) * 50, '中断身份或最后实收时刻不符')
        return str(inc.LAST)
    check(type(ms) is int and ms >= 0, '点验时刻须为整数毫秒')
    return str(ms)


def names(t):
    action, slot, ms, cat = t['action'], t['slot'], driver_ms(t), t['category']
    prefix = f"{action}-{t['arg'][:8]}-{ms}-{slot}.json"
    if action == 'formal-interruption':
        return [prefix, f'正式中断-{slot}.png']
    if action == 'formal-gap':
        return [prefix, f'正式缺口-{slot}.png']
    if action == 'formal-sample':
        return [prefix] + [f'专项{kind}-{cat}-{slot}-{ms}.png' for kind in ('报告', '回放')]
    if action == 'formal-evidence':
        return [prefix] + [f'缺证{kind}-{slot}.png' for kind in ('报告', '回放')]
    return [prefix] + [f'正式{kind}-{slot}.png' for kind in ('报告', '回放')]


def distinct_actions(work):
    """同一回执或截图只能对应一次点验。两个不同的入口可各自点开同一帧。"""
    seen = set()
    for task in work:
        files = names(task)
        check(seen.isdisjoint(files), f"{task['slot']} 重复点验或复用其他入口的截图")
        seen.update(files)


def verify_png(data, meta):
    from PIL import Image
    check(data.endswith(bytes.fromhex('0000000049454e44ae426082')), '截图截断或尾部异常')
    try:
        with Image.open(BytesIO(data), formats=['PNG']) as image:
            check(image.size == (meta['width'], meta['height']), '截图实际尺寸不同')
            image.verify()
        with Image.open(BytesIO(data), formats=['PNG']) as image:
            image.load()
    except (OSError, SyntaxError, struct.error) as exc:
        raise ValueError('截图完整性或像素解码失败') from exc


def receipt(view, task, v):
    files = [view / TARGET / n for n in names(task)]
    check(all(file.parent == view / TARGET for file in files), '点验文件越界')
    raw = regular(files[0]).read_bytes()
    proof = json.loads(raw)
    digests = {href(files[0]): sha(raw)}
    slot = task['slot']
    review = review_id(view)
    check(proof.get('review') == review and proof['slot'] == slot and proof['batch'] == v['batch']
          and sorted(proof['types']) == sorted(REPORTS) and f'位置 {slot} · ' in proof['description'],
          f'{slot} 点验副本、报告标题、位置或批次不符')
    extra = {}
    if review:
        check(type(proof.get('reused')) is bool, '缺少本机报告复用记录')
        check(set(proof['screenshots']) == {f.name for f in files[1:]}, f'{slot} 截图清单不符')
        extra.update(reused=proof['reused'], heap_bytes=proof.get('heapBytes'))
    if task['action'] == 'formal-interruption':
        from representative_interruption import SLOTS
        inc=SLOTS[slot]
        label=f"{KINDS[inc.KIND]} #{inc.repetition}"
        if inc.PARENT:
            label+=f" · 来源位置 {inc.PARENT}"
        check(task['kind']==inc.KIND and slot == inc.SLOT and proof['interruption'] == inc.TOKEN == task['arg']
              and proof['lastMs'] == task['ms'] == inc.LAST and inc.marker() in v['interruptions']
              and f'S09 · 位置 {slot} · {label} · 执行中断' in proof['description']
              and f'锁定中断前缀 · {inc.FRAMES} 帧 · 0–{inc.LAST} ms · 缺失 {inc.LAST+50} ms 末帧 · 无完整回放' in proof['description']
              and not {'measured','egoCount','observed','run','ms'}.intersection(proof),
              '中断凭证不能含回放帧、定位或完成依据')
        extra.update(interruption=inc.PROOF)
    elif task['action'] == 'formal-gap':
        check(proof['category'] == task['category'] and '未执行' in proof['description']
              and '不支持' in proof['description'], f'{slot} 缺口缺少说明')
    else:
        g = proof['measured']
        if review:
            check(proof['observed'] == dict(identity=task['arg'], status='ok', layers=task['arg'], readonly=True),
                  f'{slot} 历史视图运行号、状态或图层不符')
        check(proof['run'] == task['arg'] and proof['ms'] == g['sample'] == task['ms']
              and type(proof['ms']) is type(g['sample']) is int
              and type(proof['egoCount']) is int and proof['egoCount'] == 1
              and type(g['error_m']) in (int,float) and 0 <= g['error_m'] < .02
              and all(isinstance(g[key],list) and len(g[key])>=2
                      and all(type(x) in (int,float) and math.isfinite(x) for x in g[key][:2])
                      for key in ('position','expected')), f'{slot} 定位或主车数量')
        distance = math.dist(g['position'][:2], g['expected'][:2])
        check(distance < .02 and math.isclose(g['error_m'],distance,abs_tol=1e-9),
              f'{slot} 画面与原始位置的偏差不符')
        if task['action'] == 'formal-sample':
            check(proof['section'] == task['category'], f'{slot} 专项错误')
        if task['action'] == 'formal-evidence':
            detail = proof.get('evidence') or {}
            check(review and all(' '.join(detail.get(key, '').split()) == ' '.join(text.split())
                                 and (key == 'report' or detail[key] in proof['description'])
                                 for key, text in task['evidence'].items()),
                  f'{slot} 缺证标题、原判原因、复核要求或回放入口不符')
        extra.update(error_m=g['error_m'], ego=proof['egoCount'], actors=len(g.get('actors', [])))
    for file in files[1:]:
        data = regular(file).read_bytes()
        checksum = sha(data)
        digests[href(file)] = checksum
        check(len(data) >= 24 and data[:8] == b'\x89PNG\r\n\x1a\n' and min(struct.unpack('>II', data[16:24])) > 0,
              f'{slot} 截图无效')
        if review:
            meta = proof['screenshots'][file.name]
            check(meta['sha256'] == checksum, f'{slot} 截图摘要不同 {file.name}')
            verify_png(data, meta)
    return dict(task, viewer=view.name, files=digests, **extra)


def operate(view, work, v, limit):
    distinct_actions(work)
    check(not (view / 'after.json').exists(), '回放副本已经关闭')
    review = review_id(view)
    check(review, '正式点验须使用 --snapshot 绑定快照')
    done = 0
    for i, task in enumerate(work, 1):
        if (view / TARGET / names(task)[0]).exists():
            receipt(view, task, v)
            continue
        start = time.monotonic()
        args = [str(NODE), str(DRIVER), task['action'], task['arg'], driver_ms(task), str(task['slot'])]
        args.extend(['8791', review])
        call = subprocess.run(args, cwd=view, timeout=270, capture_output=True, text=True)
        if call.returncode:
            raise RuntimeError(f"{task['action']} {task['slot']} {task['ms']} 点验失败\n"
                               + (call.stdout + call.stderr)[-2200:])
        proof = receipt(view, task, v)
        done += 1
        print(i, len(work), task['action'], task['slot'], task['ms'], proof.get('error_m'),
              round(time.monotonic()-start, 2), flush=True)
        if limit and done >= limit:
            break


def finalize(view, work, v):
    distinct_actions(work)
    before = read(view / 'before.json')
    check(before == read(view / 'after.json') and not before['services'], '回放尚未完成保护检查')
    checked = [receipt(view, t, v) for t in work]
    categories = {t['category'] for t in checked if t['action'] == 'formal-sample' and t['triggered']}
    check(categories == set(CATEGORIES), f'缺少有效触发演示 {set(CATEGORIES)-categories}')
    result = dict(source=v['source'], batch=v['batch'], ledger=v['ledger'], viewer=view.name,
                  viewer_check=sha((view/'after.json').read_bytes()), report_files=v['files'],
                  checked=checked, signed_off=False)
    if review := review_id(view):
        result.update(review=review, snapshot=read(view / 'viewer.json')['review']['snapshot'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot')
    parser.add_argument('--viewer')
    parser.add_argument('--demo', type=Path)
    parser.add_argument('--action', choices=('list', 'open', 'finish'), default='list')
    parser.add_argument('--limit', type=int, default=0)
    args = parser.parse_args()
    check(re.fullmatch('snapshot-R1-[a-zA-Z0-9_-]+', args.snapshot), '快照名不符')
    v, work = tasks(EVIDENCE / args.snapshot, read(args.demo) if args.demo else None)
    print(v['source'], Counter(t['action'] for t in work), flush=True)
    if args.action == 'list':
        return
    view = folder(args.viewer or '', v, args.snapshot, require_review=True)
    if args.action == 'open':
        operate(view, work, v, args.limit)
    else:
        proof = finalize(view, work, v)
        (HERE / 'desktop-review.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2)+'\n',
                                                  encoding='utf-8')


if __name__ == '__main__':
    main()
