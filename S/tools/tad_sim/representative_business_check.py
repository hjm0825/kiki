"""末段选样和原生文件往返。只读关闭来源，在临时目录生成候选副本。"""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from business_elements import freeze, write
from formal import PLAN, approved, digest, require
from formal_gate import PILOT, REVIEWS
from formal_native_inputs import frozen_car, verify_straight
from formal_scene import BUNDLE, MAP, XODR, name
from history import read_run
from map_scenes import scene_documents
from map_store import MapStore
from native_scene import scene_task, traffic_inputs
from release_store import digest_file
from representative import BATCH, CHANGE, CHECKPOINT, EVIDENCE, ROOT, SOURCE, VERSION, check_source, read
from site_map import SiteMap
import representative_business as scene


INDEX = '92ba04d943c2d6f6294b174334ea2c05cf2e37dccf3aabc2b053948eaac6308b'
FROZEN = '3d86b308cdeebe31c345f238554550e222101767cf2b441db92ed238cacc6ce0'
COUNT = dict(S05=21, S06=21, S07=6, S08=15, S09=30)


def selected():
    selection = CHANGE / 'representative/selection.json'
    prev = EVIDENCE / 's05-s09-index-4092.json'
    closed = EVIDENCE / 'checkpoint-103.json'
    require(digest_file(selection) == FROZEN and digest_file(prev) == INDEX
            and digest_file(closed) == CHECKPOINT, '代表清单、业务索引或关闭来源变化')
    check_source(SOURCE, read(closed))
    rows, candidates, config, _ = approved(SOURCE / 'S/runs/tad-sim')
    index, plan = read(prev), read(selection)
    require(index['plan'] == plan['plan'] == PLAN and plan['version'] == VERSION
            and plan['batch'] == BATCH and plan['checkpoint'] == CHECKPOINT, '计划或批次')
    for stem, expected in index['evidence'].items():
        require(digest_file(EVIDENCE / (stem+'.json')) == expected, '原业务材料变化 ' + stem)
    old = {item['cid']: item for item in index['records']}
    groups = []
    counts = Counter()
    for item in plan['groups']:
        row = item['condition']
        if row['category'] not in COUNT:
            continue
        n, cid = item['first'], item['cid']
        source = old[cid]
        require(row == rows[(n-1)//3] and scene.matches(row) and cid == digest(row) and cid not in candidates
                and item['slots'] == source['positions'] == [n, n+1, n+2] and source['condition'] == row['id']
                and source['clause'] == row['clause'] and source['kind'] != '已核缺口'
                and set(item['slots']) <= set(plan['positions']['待接入']), '原始位置、历史缺口或方向范围')
        groups.append((item, source['source']))
        counts[row['category']] += len(item['slots'])
    require(counts == COUNT and tuple(g['first'] for g, _ in groups) == scene.FIRST, '末段数量与顺序')
    return groups, config


def private(tmp, site, row, config, number):
    """同一 S 生成器、冻结参数与 MapStore，新文件和台账仅在临时目录中存在。"""
    tmp.mkdir()
    store = MapStore(tmp)
    data = scene.inputs(row)
    obj = SimpleNamespace(scene_id=number, name=name(row), map_path=tmp/site.name,
                          scenario_path=tmp/'task.sim', traffic_path=tmp/'task_traffic.xml')
    obj.map_path.write_bytes(site.bundle.xodr_path.read_bytes())
    docs = scene_documents(site, obj.name, scene.positions(row), obj.traffic_path.name)
    for path, doc in zip((obj.scenario_path, obj.traffic_path), docs):
        doc.write(path, encoding='utf-8')
    if data['draft']:
        with store.transaction() as db:
            write(db, number, 0, BUNDLE, data['draft'])
    snapshot = dict(scene_task(obj, site, frozen_car()), **traffic_inputs(obj), **site.snapshot_fields,
                    scene_name=obj.name, scene_id=number, step_ms=config['step_ms'], bundle_id=BUNDLE,
                    map_sha256=MAP, xodr_sha256=XODR, model_sha256=config['simulation']['model_sha256'],
                    barriers=data['barriers'], **freeze(store, number, site, []))
    binding = dict(config['modules'], **config['defaults_environment'],
                   scene_id=number, ego='Ego_001', barriers=data['barriers'])
    return obj, snapshot, binding


def inspect_files(tmp, site, row, config, n):
    obj, snapshot, binding = private(tmp, site, row, config, n)
    scene.native_site(site, obj, row)
    verify_straight(site, obj, row, scene.positions(row), snapshot, binding, walls=scene.inputs(row)['barriers'])
    # 再从落盘业务库和原生 XML 还原，不能只用第一次生成的内存对象自证。
    saved = freeze(MapStore(tmp), n, site, [])
    require(saved == {k: snapshot[k] for k in ('business', 'business_sha256') if k in snapshot}, '重开业务配置')
    meta = scene.validate_candidate(snapshot, binding, row)
    if scene.blockers(row):
        try:
            scene.validate(snapshot, binding, row)
        except ValueError as error:
            require('缺少专项执行入口' in str(error), '非预期阻断')
        else:
            raise ValueError('无故障入口却允许准备')
    else:
        require(scene.validate(snapshot, binding, row) == meta, '正式快照核对结果')
    projection, expected = scene.project(row, site.bundle.effective_path, tmp, saved.get('business', {}).get('elements', {}))
    return dict(inputs=meta['business_inputs'], scenario=digest_file(obj.scenario_path), traffic=digest_file(obj.traffic_path),
                business=snapshot.get('business_sha256'), projection=digest(read(projection)), readback_expected=expected,
                roads=meta['roads'], start=snapshot['start_pose'], goal=snapshot['goal_pose'])


def pilot_receipts():
    """每类仅取一份已核试跑，核实真实回执的可见范围。"""
    reviews = {p.stem: read(p) for p in (EVIDENCE.parent/'pilot/reviews').glob('*.json')}
    require(digest(reviews) == REVIEWS, '试跑复核内容变化')
    records = []
    for slot, times in [(14, [27150, 36900]), (17, [24350, 33000]), (28, [35150, 35200]),
                        (23, [41200, 51150, 51200, 51900]), (29, [35200, 37150, 37200])]:
        token, = [t for t, r in reviews.items() if r['slot'] == slot]
        root = ROOT.parent / PILOT / 'runs'
        review = reviews[token]
        require(not any((root/token/('history.db'+ext)).exists() for ext in ('-wal', '-journal')), '活动试跑档案')
        run = read_run(root, token)
        m = run.manifest
        require(m['mode'] == 'pilot' and m['recording'] == 'locked' and m['pilot'] == review['config']
                and run.status == 'complete' and run.locked and review['audit'] == 'verified'
                and not review['gaps'] and m['request_id'] == review['run_id'] == token, '试跑身份或审计')
        samples = []
        for ms in times:
            data = run.at(ms, observed=True)
            require(data['status'] == 'ok' and not data['gaps'] and data['sample_ms'] == ms, '试跑关键帧不可读')
            frame = data['frame']
            control = frame['control']
            require(frame['world']['token'] == token and frame['sim_ms'] == ms == frame['sdk_ms']
                    and not frame['manual_requests'] and not frame['fixed_inputs']
                    and frame['outputs']['applied_task'] == token+'/1', '任务或时刻不符')
            sample = dict(ms=ms, speed=frame['speed'], target=frame['target_speed'],
                          control_sequence=control['sequence'], accepted=control['accepted'],
                          reason=frame['tracker_reason'], ld=(frame['outputs'].get('ld') or {}).get('reason'))
            if slot == 14:
                permit = frame['world']['permits']
                if ms == 27150:
                    require(permit['sends'] == review['sends'] and permit['replies'] == review['replies']
                            and permit['replies'][0]['seq'] == 1, '区域回显来源')
                sample.update(replies=[r['seq'] for r in permit['replies']],
                              wait=(frame['navigation']['last_check'] or {}).get('kind'))
            elif slot == 17:
                dock = frame['pilot_business']
                require(dock['parallel'] and dock['input_m'] == .35 and dock['sent_ms'] == ms, '月台实发值')
                sample.update(input_m=dock['input_m'], measured_m=dock['measured_m'])
            elif slot == 28:
                side = frame['pilot_business']
                require(side['target'] == 3758096409 and side['occupied'] and side['algorithm_ack'] is None,
                        '侧方目标或虚假规则应答')
                sample.update(target_id=side['target'], occupied=side['occupied'], rule_ack=side['algorithm_ack'])
            elif slot == 23:
                clock = frame['world']['clearances']['q26_clear']
                require(clock['confirmed_ms'] == 41200 and clock['trigger_ms'] == (51200 if ms >= 51200 else None)
                        and len(frame['world']['entities']) == int(ms < 51200), '清障次序')
                sample.update(clear_ms=clock['trigger_ms'], observation=frame['observation']['state'])
            elif slot == 29:
                obs = frame['observation']
                require((obs['state'] == 'interrupted') == (ms < 37200) and
                        obs.get('recovered_delivery_ms') == (37200 if ms == 37200 else None), '中断或恢复时刻')
                sample.update(observation=obs['state'], delivered_ms=obs['delivered_ms'])
            samples.append(sample)
        records.append(dict(slot=slot, token=token, review=digest(review), cid=m['pilot']['condition_sha256'],
                            manifest=digest_file(run.path/'manifest.json'), samples=samples))
    return records


def check():
    groups, config = selected()
    pilots = pilot_receipts()
    records = []
    with TemporaryDirectory() as temp:
        root = Path(temp)
        site = SiteMap.publish(root, scene.model(groups[0][0]['condition']))
        for item, source in groups:
            row = item['condition']
            n = item['first']
            files = inspect_files(root/str(n), site, row, config, n)
            records.append(dict(category=row['category'], clause=row['clause'], condition=row['id'], cid=item['cid'],
                                slots=item['slots'], source=source, blockers=list(scene.blockers(row)), files=files,
                                same_pilot=[r['slot'] for r in pilots if r['cid'] == item['cid']]))
    require([(r['slots'][0], r['same_pilot']) for r in records if r['same_pilot']] == [(3406, [17]), (3703, [23])],
            '原始与试跑条件对应')
    return dict(version=VERSION, plan=PLAN, batch=BATCH, bundle=BUNDLE, selection=FROZEN, source=SOURCE.name,
                checkpoint=CHECKPOINT, prior_index=INDEX, counts=COUNT, pilot=pilots, records=records, formal_executed=0,
                scope='离线原生文件、冻结业务、预期投影及既有试跑关键帧。尚无末段正式实测或准入。')


if __name__ == '__main__':
    print(json.dumps(check(), indent=2, ensure_ascii=False, allow_nan=False))
