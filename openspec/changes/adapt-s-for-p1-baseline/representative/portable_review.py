"""生成和核验关闭快照的 Git 副本。只读原件，不调用仿真或回放服务。"""
import argparse
from collections import Counter
import gzip
from html import escape, unescape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit

from review_index import HERE, EVIDENCE, REPORTS, check, digest, read, registries, sha

ROOT = HERE.parents[3]
OUT = HERE / 'portable'
SNAP = EVIDENCE / 'snapshot-R1-4283'
SOURCE = 's-q11-hqhb4u4e'
PROOF = SNAP / 'verification.json'
CLOSE = EVIDENCE / f'checkpoint-R1-{SOURCE}.json'
DESKTOP = HERE / 'desktop-review.json'
TAG = b'@PROJECT_ROOT@'
HOME = os.fsencode(ROOT)
MD = re.compile(r'\[([^\]\n]+)\]\(([^)\s]+)\)')
PIN = {
    PROOF: '9c2f11cae5b7cd0b8eb1eb3e105b65717ff5ebc0b3836c2828cdba7f8229508a',
    CLOSE: '86b5959939132d036e024276f421037d14608b4b71e47afcd265b5f18dd34870',
    DESKTOP: '31b53c9e95670d4c77a9b5833ee3a61308ab29be6fb6304093400cccadb1e674',
    HERE / 'acceptance.md': '3549c60f9b830b54111acfc69cefb9beed9b26a8e483e448633e6e1f4b87a25b',
    HERE / 'review.html': '0de37de84683bfa862fd9a53f740a6e9e17a86f1aeb945a1135e841eea1c1ca1',
    HERE / 'desktop.html': '9b9d8d81e1274eb9d203e9b70e3867785e66d5365bd9910de3486cc1abd9b1cb',
}


def rel(path, base=ROOT):
    return os.path.relpath(path, base)


def local(base, value):
    url = urlsplit(value)
    path = unquote(url.path)
    check(not (url.scheme or url.netloc or url.query or path.startswith('/') or '\\' in path), value)
    result = (base / path).resolve()
    check(result.is_relative_to(ROOT), value)
    return result


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()


def packed(data):
    return gzip.compress(data, compresslevel=7, mtime=0)


def normalized(data):
    check(TAG not in data, '原件含保留的路径标记')
    result = data.replace(HOME, TAG)
    check(b'/home/' not in result and b'/Users/' not in result, '意外的用户目录')
    return result


def db_from(page):
    return json.loads(page.split('id="data">', 1)[1].split('</script>', 1)[0])


def all_links(db):
    paths = set(db['reports'].values())
    for row in db['rows']:
        paths.update(row.get('links', {}).values())
        if row.get('basis'):
            paths.add(row['basis'])
        paths.update(t['link'] for t in row.get('checks', []))
    check(len(paths) == 2415, '逐位置原件链接集合有变')
    return paths


def desktop_files():
    items = read(DESKTOP)['checked']
    result = {k: v for row in items for k, v in row['files'].items()}
    check(len(result) == sum(len(r['files']) for r in items) == 1610, '点验文件重复或缺失')
    return result


def originals():
    # 这些是原件的相对位置和摘要，不在 Git 中复制原件。
    for path, digest in PIN.items():
        check(sha(path.read_bytes()) == digest, rel(path))
    db = db_from((HERE / 'review.html').read_text())
    evidence = {k: sha(local(HERE, k).read_bytes()) for k in all_links(db)}
    for k, expected in desktop_files().items():
        check(sha(local(HERE, k).read_bytes()) == expected, k)
    return db, evidence


def once(src, before, after):
    check(src.count(before) == 1, f'源模板有变 {before}')
    return src.replace(before, after)


def review_page(src, routes):
    # 保持原始位置数据和标签。只有已打包的路径才能生成 a 元素。
    code = """const published = ROUTES
function link(node, text, path) {
  const url = published[path]
  if (!url) {
    elem(node,'span',text+'（采集机）').title = path
    return
  }
  const a = elem(node,'a',text+(url.endsWith('.gz')?' ↓ gzip':''))
  a.href = url""".replace('ROUTES', json.dumps(routes, ensure_ascii=False, sort_keys=True).replace('<', r'\u003c'))
    src = once(src, "function link(node, text, path) {\n  const a = elem(node,'a',text)\n  a.href = path", code)
    return once(src, '<body>', '<body>\n<p><a href="../../README.md">Git 交付说明</a> · '
                '<a href="desktop.html">点验清单</a>　原件仅存于采集机。悬停可查看相对于 representative 的路径。</p>')


def desktop_page(src, link):
    def replace(m):
        url, label = m.groups()
        dest = link(unescape(url))
        if dest:
            suffix = ' ↓ gzip' if dest.endswith('.gz') else ''
            return f'<a href="{escape(dest)}">{label}{suffix}</a>'
        if label.startswith('<img '):
            label = re.search(r'alt="([^"]*)"', label)[1]
        return f'<span title="{url}">{label}（采集机）</span>'

    src = re.sub(r'<a href="([^"]+)">(.*?)</a>', replace, src, flags=re.S)
    check('<img ' not in src, '未处理的截图')
    return once(src, '<body>', '<body><p><a href="../../README.md">Git 交付说明</a>　'
                '以下为实机点验清单。截图与逐次回执留在采集机，文件名及摘要见完整点验记录。</p>')


def build():
    check(not OUT.exists() and not OUT.is_symlink(), '拒绝覆盖已有副本')
    db, evidence = originals()
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT)
    available = {ROOT / os.fsdecode(p) for p in tracked.split(b'\0') if p}
    check({CLOSE, DESKTOP, PROOF, HERE.parent / 'README.md'} <= available, '请先核对 Git 暂存范围')
    docs = set(HERE.glob('*.md')) - {HERE / n for n in ['README.md', 'selection.md', 'source-contract.md']}
    for name in ('stopped3943', 'stopped3945', 'stopped4259', 'stopped4276', 'restart3943',
                 'restart3945', 'restart4276', 'terminal4259', 'delivery4283', 'delivery4283/render-1066'):
        docs.update((HERE / name).glob('*.md'))
    docs.discard(HERE / 'delivery4283/before-stage-split.md')
    reports = {SNAP / 'reports' / (n + '.json'): OUT / 'reports' / (n + '.json.gz') for n in REPORTS}
    reports[EVIDENCE / 'checkpoint-103.json'] = OUT / 'checkpoint-103.json.gz'
    pages = {p: OUT / p.relative_to(HERE) for p in docs | {HERE / 'desktop.html', HERE / 'review.html'}}
    mapping = {**reports, **pages}
    inputs, outputs, used = {}, {}, set()

    def route(src, value):
        if value.startswith('#'):
            return value
        target = local(src.parent, value)
        if target in mapping:
            dst = mapping[target]
        elif target in available and target.is_file():
            dst = target
            # 只固定证据文件的摘要。可继续编辑的设计、代码和任务文档独立核对链接。
            if target.suffix in {'.json', '.jsonl', '.gz'}:
                used.add(target)
        else:
            return None
        return rel(dst, mapping[src].parent) + (('#' + value.split('#', 1)[1]) if '#' in value else '')

    def save(src, data):
        inputs[rel(src)] = sha(src.read_bytes())
        outputs[mapping[src]] = data

    for src in reports:
        save(src, packed(normalized(src.read_bytes())))
    for src in sorted(docs):
        def replace(m):
            label, value = m.groups()
            url = route(src, value)
            if url:
                return f'[{label}]({url})'
            return label + '（采集机）'

        title, body = normalized(src.read_bytes()).decode().split('\n', 1)
        note = (f'\n\n> [Git 交付说明]({rel(HERE.parent / "README.md", mapping[src].parent)})。'
                f'本页源自 `{rel(src, HERE)}`。原始摘要、命令和路径以采集机为准，标注“采集机”的材料须在原目录查阅。\n')
        save(src, (title + note + MD.sub(replace, body)).encode())
    src = HERE / 'review.html'
    routes = {p: dest for p in all_links(db) if (dest := route(src, p))}
    save(src, review_page(normalized(src.read_bytes()).decode(), routes).encode())
    src = HERE / 'desktop.html'
    save(src, desktop_page(normalized(src.read_bytes()).decode(), lambda url: route(src, url)).encode())
    outputs[OUT / 'links.json.gz'] = packed(encoded(evidence))
    manifest = dict(snapshot=SNAP.name, source=SOURCE, signed_off=False, marker=TAG.decode(),
                    inputs=inputs, files={rel(p, OUT): sha(b) for p, b in outputs.items()},
                    references={rel(p): sha(p.read_bytes()) for p in used},
                    reports={rel(dst, OUT): dict(source=rel(p), normalized=sha(gzip.decompress(outputs[dst])))
                             for p, dst in reports.items()})
    outputs[OUT / 'manifest.json'] = encoded(manifest)
    for path, data in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    print(f'生成 {len(outputs)} 个文件，{len(routes)} 个索引链接可在 Git 中直接查看')


class Targets(HTMLParser):
    def __init__(self, src):
        super().__init__()
        self.urls = []
        self.ids = set()
        self.feed(src)
        self.close()

    def handle_starttag(self, tag, attrs):
        for key, val in attrs:
            if key in ('href', 'src'):
                self.urls.append(val)
            if key == 'id':
                self.ids.add(val)


def check_links(db):
    documents = [HERE.parent / 'README.md', *OUT.rglob('*.md'), *OUT.glob('*.html')]
    pages = {f: Targets(f.read_text()) for f in documents if f.suffix == '.html'}
    slots = {f'slot={r["slot"]}' for r in db['rows']}
    targets = json.loads(re.search(r'^const published = (.+)$', (OUT / 'review.html').read_text(), re.M)[1])
    check(set(targets) <= all_links(db) and set(db['reports'].values()) <= set(targets), '首页文件不全')
    total = 0
    for path in documents:
        urls = pages[path].urls if path in pages else [m[2] for m in MD.finditer(path.read_text())]
        if path == OUT / 'review.html':
            urls.extend(targets.values())
        for url in urls:
            target = path if url.startswith('#') else local(path.parent, url)
            check(target.is_file() and not target.is_relative_to(ROOT / 'S/runs'), f'{rel(path)} → {url}')
            anchor = unquote(urlsplit(url).fragment)
            if anchor and target in pages:
                check(anchor in pages[target].ids or (target.name == 'review.html' and anchor in slots), url)
            total += 1
    return total


def check_first():
    # 只核查可携带的准入回执和冻结文件。原始图像与随车底稿仍由实机入口核对。
    prereq = read(HERE / 'prerequisites.json')
    first = prereq['first']
    receipts = EVIDENCE.parent / 'first' / first['directory'] / 'campaign-evidence'
    checks = read(receipts / 'admission.json')['checks']
    check(len(checks) == 7 and digest(checks) == first['checks_sha256']
          and prereq['signed_off'] is False, '首测准入记录不符')
    seen = set()
    for label, section in checks.items():
        for case, record in section['cases'].items():
            name = record['file']
            file = local(receipts, name)
            data = read(file)
            check(name not in seen and record['sha256'] == first['receipts'][name]['sha256'] == sha(file.read_bytes())
                  and data['case'] == case and data['check'] == label and data['run_id'] == first['runs'][case]
                  and data['result'] == section['result'] == '通过', name)
            seen.add(name)
    check(len(seen) == 19 and seen == set(first['receipts']), '首测回执不全')
    for name, expected in prereq['freeze']['files'].items():
        check(sha(local(EVIDENCE, name).read_bytes()) == expected, name)
    check(sha((EVIDENCE.parent / 'pilot/statistics.json').read_bytes()) == prereq['pilot']['statistics_sha256'],
          '试跑统计有变')


def check_package(with_source):
    check_first()
    m = read(OUT / 'manifest.json')
    verification, close, proof = map(read, [PROOF, CLOSE, DESKTOP])
    for p in (PROOF, CLOSE, DESKTOP):
        check(sha(p.read_bytes()) == PIN[p], rel(p))
    check(all(v['source'] == SOURCE for v in (verification, close, proof, m))
          and verification['batch'] == close['batch'] == proof['batch']
          and verification['ledger'] == proof['ledger'] and verification['files'] == proof['report_files']
          and all(v['signed_off'] is False for v in (m, proof, verification))
          and close['before_after_equal'] and close['services'] == [] and close['pending_attempts'] == 0,
          '封存状态或来源不符')
    check(m['snapshot'] == SNAP.name and m['marker'] == TAG.decode(), '副本标识有变')
    for base, field in ((OUT, 'files'), (ROOT, 'references')):
        for name, expected in m[field].items():
            file = local(base, name)
            check(file.is_relative_to(base) and sha(file.read_bytes()) == expected, name)
    hashes = {rel(SNAP / 'reports' / k): v for k, v in verification['files'].items()}
    hashes[rel(EVIDENCE / 'checkpoint-103.json')] = read(HERE / 'selection.json')['checkpoint']
    check(len(m['reports']) == len(hashes) == 7 and
          {v['source'] for v in m['reports'].values()} == set(hashes), '报告或选样起点不全')
    for name, data in m['reports'].items():
        raw = gzip.decompress(local(OUT, name).read_bytes())
        check(sha(raw) == data['normalized'] and m['inputs'][data['source']] == hashes[data['source']]
              and b'/home/' not in raw and b'/Users/' not in raw, name)
        json.loads(raw)
        if with_source:
            check(sha(raw.replace(TAG, HOME)) == hashes[data['source']], name)
    db = db_from((OUT / 'review.html').read_text())
    links = json.loads(gzip.decompress((OUT / 'links.json.gz').read_bytes()))
    check(set(links) == all_links(db) and db['counts'] == verification['coverage']
          and db['source'] == SOURCE and db['snapshot'] == SNAP.name, '索引与快照不符')
    for f, h in verification['files'].items():
        check(links[rel(SNAP / 'reports' / f, HERE)] == h, f)
    check(len(desktop_files()) == 1610 and Counter(x['action'] for x in proof['checked']) == {
        'formal-sample': 26, 'formal-report': 440, 'formal-evidence': 64, 'formal-gap': 7,
        'formal-interruption': 3}, '点验条目不符')
    _, _, _, deferred, waiting = registries()
    rows = {r['slot']: r for r in db['rows']}
    check(len(rows) == len(db['rows']) == 4283 and set(rows) == set(range(1, 4284))
          and Counter(r['kind'] for r in rows.values()) == {'原始': 4026, '诊断': 175, '补测': 82}
          and Counter(r['status'] for r in rows.values()) == {
              '失败': 440, '未触发': 80, '证据不足': 64, '执行中断': 3, '不支持': 252, '延期': 3363, '待接入': 81},
          '分母、状态或位置有变')
    for records, label in ((deferred, '延期'), (waiting, '待接入')):
        check(set(records) == {n for n, r in rows.items() if r['status'] == label}, label)
    records = verification['records']
    check(len(records) == len(close['records']) == 584
          and {r['token'] for r in close['records']} == set(records), '完整记录不符')
    for record in close['records']:
        token, slot = record['token'], record['slot']
        check(records[token]['position'] == slot and rows[slot]['token'] == token
              and records[token]['recording'] == record['manifest_sha256']
              and records[token]['source'] == record['source'] == rows[slot]['origin'], str(slot))
    check(verification['interruptions'] == close['interruptions']
          and [r['slot'] for r in close['interruptions']] == [3943, 3945, 4276]
          and all(rows[b]['parent'] == a for a, b in [(3943, 4268), (3945, 4276), (4276, 4277)]),
          '中断记录或关联链有变')
    for item in close['interruptions']:
        row = rows[item['slot']]
        check(row['interruption']['token'] == item['token'] and not row.get('token'), str(item['slot']))
    print(f'Git 核验通过。6 份报告，{len(rows)} 个位置，584 份完整实录摘要，3 份中断，'
          f'540 条点验记录，{check_links(db)} 处可用文件链接。未签认。')
    if with_source:
        for name, expected in m['inputs'].items():
            check(sha(local(ROOT, name).read_bytes()) == expected, name)
        raw_db, evidence = originals()
        check(links == evidence and db == json.loads(normalized(encoded(raw_db))), '索引或原件摘要有变')
        print('采集机核验通过。已核对 2,415 个索引文件和 1,610 个点验文件，路径还原后六表与选样起点逐字节一致。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--build', action='store_true', help='仅限原件和 Git 暂存范围均已确认且输出目录不存在时')
    mode.add_argument('--check', action='store_true', help='默认，仅需 Git 交付内容')
    mode.add_argument('--check-source', action='store_true', help='同时核验采集机原件')
    args = parser.parse_args()
    if args.build:
        build()
    check_package(args.check_source or args.build)
