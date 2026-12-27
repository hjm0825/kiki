"""单独核对 4283 交付所用的原生窗口、回执和 S03 墙面。只读。"""
from collections import Counter
import json
import math
from pathlib import Path
import sys

import representative_s03 as s03
from representative_walls import entity
from desktop_review import EVIDENCE, HERE, RENDERER, RUNS, TARGET, folder, names, receipt, regular, review_id, tasks
from review_index import check, digest, load_reports, read, sha

PRIOR = 's-replay-ub8uava8'
VIEWER = 's-replay-rdmo9v8_'
BINDING = '5bf707bcb513c7984152154ac63762f8286d78dcf432169b84bfd80de3c7dfaa'
SNAPSHOT = EVIDENCE / 'snapshot-R1-4283'
FOOT = HERE / 'delivery4283' / 'render-1066'
FACTORY = b'createRecordedWall:()=>new Mesh(new BoxBufferGeometry(1,1,1),new MeshLambertMaterial({color:0x8f9eae})),'
PINS = {
    'launch.py': '689c16aa7f0eafd43308369c962a6a644e2cc7ba1b077f3e20e3bde6a6b9c977',
    'verify.mjs': '9b50fb01598c23e8a0ee333f67244e63f8507a5b5f61b94f6175ce8690085598',
    'native-replay.js': '0b315b8d487747642ca7ca0f3f33eb61fac26a710156aeb85b466f9236522a09',
}


def verify_installation(v):
    view = folder(VIEWER, v, SNAPSHOT.name, require_review=True)
    check(review_id(view) == BINDING and v['source'] == 's-q11-hqhb4u4e',
          '原生回放快照或副本身份不符')
    before = RUNS / PRIOR
    old, new = [read(regular(p / 'viewer.json')) for p in (before, view)]
    check(old.pop('budget') != new.pop('budget') and old == new and
          read(before / 'before.json') == read(before / 'after.json') == read(view / 'before.json'),
          '两次回放来源、预算或保护库不符')
    for file, pin in PINS.items():
        rel = Path('S/tools/tad_sim/desktop') / file
        check(sha(regular(view / rel).read_bytes()) == pin == sha((RUNS.parents[1] / rel).read_bytes()),
              f'{file} 部署变化')
    installed = RENDERER / 'assets/index-409c2368.js'
    a, b = [regular(p / installed).read_bytes() for p in (before, view)]
    check(sha(a) == '5f5a177feaae7d4a96d1db911182fea99b6355f6b068a99bf8d394c636ff2ac4'
          and sha(b) == 'c4fecfbc7699ea3195ccd7665bdbc602c3dfd5dfb255077860a9d1d54a787f71'
          and b.count(FACTORY) == 1 and b.replace(FACTORY, b'').replace(VIEWER.encode(), PRIOR.encode()) == a,
          '编辑器的变更超出已核对的工厂和隔离路径')
    check(sha(regular(FOOT / 'stopped.json').read_bytes()) ==
          '387a0b8f00a4106a9e28e8fc296dad19486d597e85c7c4d8b8bc6071142ff66b', '中断记录改变')
    stopped = read(FOOT / 'stopped.json')
    check(len(stopped['checked']) == 39 and stopped['viewer'] == PRIOR and stopped['failed']['slot'] == 1066,
          '旧窗口点验中断边界不符')
    for item in stopped['checked']:
        for ref, pin in item['files'].items():
            p = (HERE / ref).resolve(strict=True)
            check(p.parent == before / TARGET and sha(regular(p).read_bytes()) == pin, '原点验资料变化')
    for filename, pin in stopped['diagnostic'].items():
        check(sha(regular(FOOT / filename).read_bytes()) == pin, '中断诊断文件变化')
    route = read(FOOT / '1066-route.json')
    check(route['viewer'] == VIEWER and route['review'] == BINDING and
          route['sha256'] == sha(regular(FOOT / '1066-route.png').read_bytes()) ==
          'a178294a4fb4b4f45de6390bc3e7bfcbeddd988141349b27c16f944776ae83a4'
          and route['before']['zoom'] == route['back']['zoom'], '1066 辅助截图或视角变化')
    for key, mode in [('before', 'follow'), ('route', 'route'), ('back', 'follow')]:
        p = route[key]
        check(p['id'] == stopped['failed']['arg'] and p['at'] == '0' and p['mode'] == mode
              and p['ego'] == 1 and p['walls'] == [['1073741825', 6912, True], ['1073741826', 6912, True]],
              '1066 视角切换期间改变了实录、时刻或墙体')
    return view


def compare(slot, expected, actual):
    check(len(expected) == len(actual) and
          {a['id']: a['kind'] for a in actual} == expected, f'{slot} 墙面实体清单与冻结输入不符')
    for wall in actual:
        parts = {'sector': 192, 'polygon': 1}[wall['kind']]
        check(wall['visible'] is True and wall['parts'] == parts and wall['vertices'] == 36 * parts
              and type(wall['error_m']) in (int, float) and math.isfinite(wall['error_m'])
              and 0 <= wall['error_m'] < .02, f'{slot} 不完整或无效墙面')


def collect(progress=False):
    version, _, reports, _ = load_reports(SNAPSHOT)
    v, plan = tasks(SNAPSHOT, read(HERE / f"demo-{version['source']}.json"))
    check(v == version and len(plan) == 540 and v['signed_off'] is False, '正式点验清单变化')
    view = verify_installation(v)
    path = view / TARGET
    source = {r['slot']: g['condition'] for g in reports['九类专项']['S03']['groups'] for r in g['slots']}
    seen, counts, rows, all_files = [], Counter(), [], set()
    for t in plan:
        file = path / names(t)[0]
        if progress and not file.is_file():
            continue
        proof = read(regular(file))
        check(proof['review'] == BINDING and proof['slot'] == t['slot'], '回执来自不同点验')
        if not progress:
            receipt(view, t, v)
        all_files.update(names(t))
        if t['action'] in ('formal-gap', 'formal-interruption'):
            check('measured' not in proof, '不可回放项不应有画面位置')
            continue
        n = t['slot']
        expected = {}
        if n in source:
            raw = s03.inputs(source[n]).get('s03_walls', [])
            expected = {str(entity(w)['id']): w['kind'] for w in raw}
            check(len(expected) == len(raw), '冻结墙体编号重复')
        data = proof['measured']['walls']
        compare(n, expected, data)
        seen.append(proof['measured']['error_m'])
        if data:
            counts.update(expected.values())
            rows.append(dict(slot=n, run=proof['run'], ms=proof['ms'], walls=data,
                             receipt=file.name, sha256=sha(file.read_bytes())))
    if not progress:
        check(len(all_files) == 1610 and all_files == {f.name for f in path.iterdir()}
              and len(seen) == 530 and len(rows) == 37 and counts == {'sector': 70, 'polygon': 84},
              '点验图档、实录或墙体没有全部核实')
    return dict(source=v['source'], snapshot=SNAPSHOT.name, viewer=VIEWER, review=BINDING,
                ledger=v['ledger'], signed_off=False, plan_sha256=digest(plan), positions=len(seen),
                max_ego_error_m=max(seen), wall_views=len(rows), entities=dict(counts),
                vertices=sum(w['vertices'] for r in rows for w in r['walls']),
                max_vertex_error_m=max(w['error_m'] for r in rows for w in r['walls']), receipts=rows)


if __name__ == '__main__':
    check(sys.argv[1:] in ([], ['--progress'], ['--check']), '仅支持 --progress、--check 或无参数')
    state = collect('--progress' in sys.argv)
    if '--check' in sys.argv:
        check(state == read(FOOT / 'verified.json'), '与点验归档不符')
    if len(sys.argv) == 1:
        print(json.dumps(state, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({k:v for k,v in state.items() if k != 'receipts'}, ensure_ascii=False))
