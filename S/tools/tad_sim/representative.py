"""Q28 代表集 v1。只读位置 103 的关闭库，始终从原始位置推导，不能接受外部派车名单。"""
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from formal import BATCH, PLAN, approved, digest, require
from formal_archive import ReadLedger
from formal_precheck import ledger_positions
from release_store import digest_file
import formal_scene

ROOT = Path(__file__).resolve().parents[2]
CHANGE = ROOT.parent / 'openspec/changes/adapt-s-for-p1-baseline'
EVIDENCE = CHANGE / 'evidence/formal'
SOURCE = ROOT / 'runs/s-q11-dwv8dk5j'
CHECKPOINT = '943c3ba7afb0b7e5e5ee605ef6cba69d6012a5f64eeeb0636a87c731c9edb06f'
VERSION = 'Q28-R1'
# 键为原组的首次位置。首组已有 103，实际新增从 104 开始。
REASONS = {
    103: '补齐零偏移同条件三次',
    244: '禁借时检验停车与边界',
    250: '全宽封路检验等待',
    253: '减速后撤障',
    256: '开始绕行后撤障',
    259: '近距突发考验制停',
    268: '远距突发对照',
    271: '近距连续绕行',
    358: '远距观察是否回正',
    406: '交错障碍间净距',
    484: '连续三障',
    586: '两侧受限时中间净宽',
    607: '下游自始封闭',
    625: '已借道时突增障碍',
    652: '同净宽短门洞',
    973: '直道通行对照',
    1066: '等宽单弯扫掠',
    1246: '同半径反向连弯',
    1426: '短距离变宽',
    1429: '同长度变窄',
    1516: '近距遮挡行人横穿',
    1555: '对向先入',
    1558: '主车先入',
    1561: '通道内僵持',
    1564: '对车倒退后恢复',
    1576: '双车会车余量',
    1696: '单侧贴墙',
    1699: '对侧货物挤压',
    1732: '单侧墙体缺口',
    1762: '单侧墙体短时缺帧',
    1786: '突发封堵持续',
    1789: '同位置移除后恢复',
    1837: '匀速跟车',
    1891: '缓减速',
    1930: '急减速至低速',
    1954: '加速恢复',
    1981: '循环变速',
    2020: '弯道跟车',
    2092: '缓停',
    2119: '急停',
    2149: '单次跟停再起',
    2194: '同参三轮启停',
    2224: '分批放行',
    2251: '无停因持续等待',
    2266: '故障车旁可借',
    2269: '同场景禁借',
    2272: '相邻持续占用',
    2275: '相邻恢复空闲',
    2284: '并行时前车重启',
    2332: '低速短暂',
    2344: '低速持续',
    2443: '近距允许超车',
    2446: '同参禁止超车',
    2551: '后车接近',
    2590: '对向接近',
    2632: '超车初段前车加速',
    2677: '同阶段突遇对向车',
    2713: '前方空间受限',
    2725: '并行时前后受限',
    2740: '小间距切入',
    2812: '切出后露出前车',
    2833: '靠线后回正',
    2983: '行人连续横穿',
    3004: '行人停留时丢帧',
    3040: '车辆遮挡横穿',
    3052: '探行时叉车进入',
    3070: '持续遮挡',
    3088: '探行事件重入',
    3100: '行人占用后解除',
    3118: '强停叠加叉车',
    3136: '主路优先车冲突',
    3154: '红转绿',
    3172: '环路二次进入',
    3181: '停稳后延时许可',
    3193: '临界提前许可',
    3208: '应答停止发送',
    3214: '多候选歧义',
    3226: '跨点沿用许可',
    3238: '行人停因叠加',
    3271: '全局与区域信号优先级',
    3382: '区域缺少道路标识',
    3406: '限速阈值等号',
    3430: '极小净距停车',
    3466: '净距往返跨档',
    3481: '单侧测距',
    3499: '运行中断流',
    3517: 'Traffic 未放行与月台限制叠加',
    3661: '目标换号',
    3676: '实际横穿冲突',
    3682: '局部绕行受限',
    3703: '等待后清障',
    3715: '第二备选可用',
    3799: '暂停时冻结计时',
    3820: '重试耗尽',
    3823: '停车切入室内',
    3850: '切换质量不足',
    3892: '解除时二次侵入',
    3901: '感知短时缺帧',
    3919: '定位持续断流',
    3943: '局部规划重启',
    3964: '接管移位后继续',
    3973: '急停后普通继续',
    4003: '旧轨迹拒绝恢复',
    4021: '控制失联叠加急停',
}
COUNTS = [20, 21, 54, 123, 21, 21, 6, 15, 30]


def read(path):
    return json.loads(path.read_bytes())


def check_source(source, checkpoint):
    require(source.parent == ROOT / 'runs' and source.resolve(strict=True) == source
            and checkpoint['source'] == source.name and checkpoint['batch'] == BATCH
            and not checkpoint['pending_attempts'] and not checkpoint['services']
            and (source / 'pause').is_file() and read(source / 'before.json') == read(source / 'after.json'),
            '未关闭的断点')
    from representative_interruption import SOURCE as stopped, STATE, check_list
    ancestors=source/STATE/'prior-archives.json'
    expected=source.name==stopped or (ancestors.is_file() and str(ROOT/'runs'/stopped/STATE) in read(ancestors))
    if expected or 'interruptions' in checkpoint:
        check_list(checkpoint,expected=expected)
    files = checkpoint['sha256']
    require('S/runs/tad-sim/batches.sqlite' in files and len(files) == 6
            and all(digest_file(source / k) == v for k, v in files.items()), '关闭来源变化')


def groups(rows, candidates):
    selected = {}
    for first, reason in REASONS.items():
        require(first % 3 == 1 and 103 <= first <= 4024, '组首位置')
        row = rows[(first - 1) // 3]
        focus = row['cases'][-1 if first in (358, 2344) else 0]
        live = row['category'] in ('S01', 'S02')
        if live:
            require(formal_scene.eligible(row, candidates), '未接入的首段条件')
        selected[first] = dict(first=first, slots=list(range(max(104, first), first+3)),
                               focus=focus, reason=reason, cid=digest(row), condition=row,
                               stage='首段待准入' if live else '待接入')
    return selected


CONTROLS = {
    'S03-c97d5e50c44da33a': (1246, '判读连弯前补齐另一转向单弯'),
    'S03-57f5217667f626a1': (1516, '归因行人横穿前核对无行人对照'),
    'S03-31e684b82b0c8767': (1699, '比较货物与墙体时补同宽门洞'),
}


def defer(row, related):
    # 优先级只决定何时重新评估，追加采集仍须按原位置另行记录依据。
    if '异常与反例' in row['types'] or row['category'] == 'S09' or row['clause'] == 'Q19.4' or any(
            c.startswith(('S03-07', 'S04-05', 'S04-06')) for c in row['cases']):
        priority, trigger = 'P0', '重大安全异常、边界证据缺失或同类未触发时优先复核'
    elif '边界条件' in row['types'] or len(related) > 1:
        priority, trigger = 'P1', 'P2 同功能对照'
    else:
        priority, trigger = 'P2', '发布回归、专项优化或稳定区间抽查'
    if row['id'] in CONTROLS:
        reference, trigger = CONTROLS[row['id']]
        related.add(reference)
        priority = 'P0' if priority == 'P0' else 'P1'
    return dict(priority=priority, retest_trigger=trigger+'。相邻或两端判定不同时补测中间点',
                related_group_starts=sorted(related),
                reason='同编号已安排代表，保留此条款及档位，未验证等效性')


def build():
    path = EVIDENCE / 'checkpoint-103.json'
    require(digest_file(path) == CHECKPOINT, '103 凭证变更')
    checkpoint = read(path)
    check_source(SOURCE, checkpoint)
    state = SOURCE / 'S/runs/tad-sim'
    rows, candidates, _, _ = approved(state)
    slots = json.loads(gzip.decompress((state / 'formal-source.gz').read_bytes()))['slots']
    with ReadLedger(state).transaction() as db:
        ledger_positions(db, slots, BATCH)
        original = {n: json.loads(v) if v else None for n, v in db.execute(
            "SELECT slot,result FROM slots WHERE batch=? AND kind='original'", (BATCH,))}
        extras = dict(db.execute("SELECT kind,count(*) FROM slots WHERE kind!='original' GROUP BY kind"))
    require(extras == dict(diagnostic=56, retest=25) and set(original) == set(range(1, 4027)), '原始位置')
    selected = groups(rows, candidates)
    by_case = defaultdict(set)
    past, gaps, all_cases = set(), set(), set()
    partition = defaultdict(list)
    deferred = []
    for first, item in selected.items():
        for case in item['condition']['cases']:
            by_case[case].add(first)
    for i, row in enumerate(rows):
        first = 1 + 3*i
        cases = set(row['cases'])
        all_cases.update(cases)
        for pos in slots[3*i:3*i+3]:
            n = pos['slot']
            result = original[n]
            require(pos['cid'] == digest(row) and pos['rep'] == n-first+1 and pos['seed'] == row['seed'],
                    '位置、条件或重复次序变化')
            if result is not None:
                require(first not in selected or n == 103, '重复选样')
                status = '实跑' if result['executed'] else '缺口'
                (past if result['executed'] else gaps).update(cases)
            elif first in selected:
                status = selected[first]['stage']
            else:
                status = '延期'
                links = set().union(*(by_case[c] for c in cases))
                require(links, '延期无同编号关联')
                deferred.append(dict(version=VERSION, **pos, cases=row['cases'], clause=row['clause'],
                                     sensor_seed=row['sensor_seed'], params=row['params'], trigger=row['trigger'],
                                     **defer(row, links)))
            partition[status].append(n)
    focus = {v['focus'] for v in selected.values()}
    require(len(all_cases) == 119 and len(past) == 4 and len(gaps - focus - past) == 13
            and len(focus - past) == 102 and all_cases - past - focus <= gaps, '编号覆盖')
    require({k: len(v) for k, v in partition.items()} ==
            {'实跑': 100, '缺口': 252, '首段待准入': 41, '待接入': 270, '延期': 3363}
            and sorted(sum(partition.values(), [])) == list(range(1, 4027)), '位置分区')
    n_by_category = Counter(rows[(n-1)//3]['category'] for n in partition['首段待准入'] + partition['待接入'])
    require([n_by_category[f'S{i:02}'] for i in range(1, 10)] == COUNTS and
            [n for item in selected.values() for n in item['slots']] == partition['首段待准入'] + partition['待接入'],
            '九类选样数量或次序')
    return dict(version=VERSION, checkpoint=CHECKPOINT, plan=PLAN, batch=BATCH, groups=list(selected.values()),
                positions=dict(partition), extras=extras, existing_cases=sorted(past),
                gap_only=sorted(gaps-focus-past), deferred_digest=digest(deferred)), deferred


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def export(directory):
    plan, deferred = build()
    directory.mkdir(parents=True, exist_ok=True)
    lines = ['# Q28-R1 代表性基线选样', '', '依据关闭位置 103。组首 103 已跑一次，仅补 104 和 105。'
             '原编号列按本组重点列示，共用编号与完整条件见 [selection.json](selection.json)。',
             '', '已有原始记录的编号为 ' + '、'.join(plan['existing_cases']) + '。有效性须另判。',
             '', '全组已有缺口依据的编号为 ' + '、'.join(plan['gap_only']) + '。其余 102 个编号各有代表。',
             '', '311 个新增原始位置中，41 个待首段准入，270 个待接入。[延期明细](deferred.jsonl)逐行对应一个原始位置。'
             '关联组号取首个原始位置。各组种子 55，传感器种子 1。', '',
             '|新增位置|重点编号|选取理由|实际参数|', '|---|---|---|---|']
    for item in plan['groups']:
        row = item['condition']
        lo, hi = item['slots'][0], item['slots'][-1]
        lines.append(f"|{lo}–{hi}|{item['focus']}|{item['reason']}|`{encode(row['params'])}`|")
    for name, data in [('selection.json', json.dumps(plan, indent=2, ensure_ascii=False) + '\n'),
                       ('deferred.jsonl', ''.join(encode(v)+'\n' for v in deferred)),
                       ('selection.md', '\n'.join(lines)+'\n')]:
        path = directory / name
        if path.exists():
            require(path.read_bytes() == data.encode(), '既有选样不一致 ' + name)
        else:
            with path.open('x', encoding='utf8') as stream:
                stream.write(data)
    return digest(plan)
