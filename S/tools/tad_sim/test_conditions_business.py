"""对照原文逐行分母，并抽离生成器计算预期的边界值和组合。"""
from collections import Counter
from itertools import product
import re

from condition_index import ROOT, SOURCE, indexed, source_index
from conditions_business import rows


DATA = list(rows())
SIDES = ['左', '右']


def params(q):
    return [r['params'] for r in DATA if r['clause'] == q]


def values(q, *fields):
    return {tuple(p[k] for k in fields) for p in params(q)}


def test_original_rows_cases_counts_and_types():
    raw = (ROOT/SOURCE).read_bytes()
    actual = list(indexed(rows(), source_index(raw)))
    assert len(actual) == len({r['id'] for r in actual}) == 284
    assert Counter(r['category'] for r in actual) == dict(S05=68, S06=47, S07=53, S08=48, S09=68)
    types = {'基础功能': {'基础功能'}, '边界条件': {'边界条件'}, '异常与反例': {'异常与反例'},
             '异常与边界': {'边界条件', '异常与反例'}, '基础功能与反例': {'基础功能', '异常与反例'},
             '边界条件与反例': {'边界条件', '异常与反例'}}
    counts = {}
    for line_no, line in enumerate(raw.decode().splitlines(), 1):
        if not re.match(r'^\| Q2[3-7]\.\d+ · S0[5-9]-', line):
            continue
        name, kind, _, amount = map(str.strip, line.strip('|').split('|'))
        clause, _, case, *_ = name.split()
        counts[clause] = int(amount.split('=')[-1])
        for row in (r for r in actual if r['clause'] == clause):
            assert row['cases'] == [case] and set(row['types']) == types[kind]
            assert row['source_lines'][clause] == line_no
            assert row['trigger'] and row['evidence']
    assert len(counts) == 42
    assert Counter(r['clause'] for r in actual) == counts


def test_two_entries_signals_visits_and_other_stops():
    traffic = [r for r in DATA if r['category'] == 'S05']
    for entry in ('1', '2'):
        items = [r for r in traffic if r['params']['entry'] == entry]
        assert [sum(r['clause'] == f'Q23.{n}' for r in items) for n in range(1, 9)] == [5, 4, 3, 4, 5, 4, 5, 4]
        for r in items:
            p = r['params']
            assert p['fixed_injection'] is False and p['area_length_m'] == 30
            assert '许可原文' in r['evidence'] and '仅证明编号匹配' in r['evidence']
            if r['clause'] != 'Q23.4':
                assert (p['stop_point'], p['stop_offset_m']) == ('A'+entry, 10)
        visits = [r['params'] for r in items if r['clause'] == 'Q23.5']
        assert {p['permit_sequence'][-1] for p in visits if p['visits'] == ['A', 'B', 'A']} == {
            '不发新许可', '重发首次A原文', '新访问A'}
        assert {tuple(p['permit_sequence']) for p in visits if len(p['visits']) < 3} == {
            ('错区B', '本次A'), ('本次A', '沿用A')}
        assert {r['params']['other_stop'] for r in items if r['clause'] == 'Q23.6'
                and not r['params']['resend']} == {'行人', '导航暂停', '外部停障', '地图等待'}
    assert values('Q23.1', 'event', 'delay_s', 'mode') == {
        ('入区', 0, 'once'), ('入区', 2, 'once'), ('确认停稳', 5, 'once'),
        ('人工放行', None, 'once'), ('始终不放行', None, 'none')}
    assert {(p.get('before_entry_m'), p.get('after_entry_ms')) for p in params('Q23.2')} == {
        (2, None), (0.1, None), (None, 50), (None, 1000)}
    assert values('Q23.3', 'mode', 'send_count', 'interval_ms') == {
        ('periodic', None, 100), ('count', 3, 100), ('reply', None, 100)}
    assert {(p['distance_m'], p['squared_distance_m2'] < p['p1_threshold_m2']) for p in params('Q23.4')
            if 'distance_m' in p and p['stop_offset_m'] is None} == {(1.5, True), (1.6, False)}
    assert {p['fault'] for p in params('Q23.7')} == {'错车', '错误请求', '过期', '旧地图版本', '旧业务配置版本'}
    assert {tuple(m.get('zone', m.get('point_x_code')) for m in p['messages'])
            for p in params('Q23.8')} == {(1,), (1, 'B'), ('B', 1), ('A', 0)}


def test_dock_identity_exact_inputs_and_measured_clearance():
    assert values('Q24.1', 'road_tag', 'area_id') == {
        ('A', None), (None, 'A'), ('A', 'A'), ('A', 'B'), (None, None)}
    assert values('Q24.2', 'clearance_m', 'expected_dock_limit_mps') == {
        (0.049, 0), (0.050, 0), (0.051, 0.1),
        (0.349, 0.1), (0.350, 0.1), (0.351, 0.3),
        (0.499, 0.3), (0.500, 0.3), (0.501, 0.5),
        (0.999, 0.5), (1.000, 0.5), (1.001, None)}
    assert values('Q24.3', 'side', 'clearance_m') == set(product(SIDES, [0.04, 0.2, 0.4, 0.75, 1.2]))
    for p in params('Q24.3'):
        assert p['require_stop'] == (p['clearance_m'] == 0.04)
        assert '整车外轮廓' in p['measurement']
    assert values('Q24.4', 'side', 'profile') == set(product(SIDES, ['逐渐靠近', '逐渐远离', '先靠近再远离']))
    assert values('Q24.5', 'side', 'direction') == set(product(SIDES, ['全方向', '仅左侧', '仅右侧']))
    assert {p['distance_fault'] for p in params('Q24.6')} == {'初始缺测', '运行中断流', '数据过期', '异常负值'}
    assert {p['other_constraint'] for p in params('Q24.7')} == {'道路限速', '天气限速', '行人横穿', 'Traffic 未放行'}


def test_detection_area_filter_and_release():
    assert {p['phase'] for p in params('Q25.1') if not p['invades_path']} == {'区外', '入区', '区内', '离区', '重复进入'}
    assert values('Q25.2', 'shape', 'extent_m', 'inside_detection') == {
        (shape, distance, inside) for shape, distance in [('前', 10), ('后', 3), ('左', 3), ('右', 3),
                                                        ('自定义多边形', None)] for inside in (True, False)}
    assert values('Q25.3', 'side', 'target', 'included') == set(product(SIDES, ['行人', '叉车', '普通车辆'], [True, False]))
    assert values('Q25.4', 'side', 'clearance_m') == set(product(SIDES, [2.95, 3, 3.05]))
    assert values('Q25.5', 'action', 'phase') == set(product(['限速', '停车', '禁止绕障'], ['触发', '解除']))
    for p in params('Q25.5'):
        assert p['require_bypass_space'] == (p['action'] == '禁止绕障')
        assert (p['rule_limit_mps'] == 0.5) == (p['action'] == '限速')
    assert values('Q25.6', 'occupancy_s', 'safe_hold_s', 'reset_on_reentry') == set(product([0.5, 2, 5], [0, 2], [True]))
    assert {p['fault'] for p in params('Q25.7')} == {'短暂漏检', '持续断流', '目标编号变化', '必需规则加载失败'}
    assert {p['overlap'] for p in params('Q25.8')} == {'Traffic 未放行', '外部停障', '月台限速', '目标实际横穿'}


def test_route_access_time_authorization_and_retained_state():
    for p in (r['params'] for r in DATA if r['category'] == 'S08'):
        assert (p['route_a_m'], p['route_b_m'], p['route_c_m']) == (100, 140, 180)
        assert p['reachability_from'] == '实际停车位置' and p['require_legal_entry']
        assert set(p['timer_start']) == {'实际停稳', '确认无法合法局部通行'} and p['persistent_after_s'] == 10
    assert values('Q26.1', 'obstacle', 'local_bypass') == set(product(['可移动货箱', '故障车辆', '施工围挡'], [True, False]))
    assert {p['clear_after_ms'] for p in params('Q26.2')} == {5000, 9950, 10000, 10050, None}
    assert values('Q26.3', 'route_b', 'route_c') == {
        ('可用', '阻塞'), ('阻塞', '可用'), ('可用', '可用'), ('阻塞', '阻塞'), ('禁止', '禁止')}
    assert values('Q26.4', 'user_reply', 'recheck') == {
        ('暂不处理', None), ('拒绝', None), ('同意', True), ('同意', False), ('始终不操作', None)}
    assert {p['invalidation'] for p in params('Q26.5')} == {
        '任务阶段', '原路线', '基础地图', '业务配置', '请求编号', '候选摘要', '授权过期', '重复授权'}
    for p in params('Q26.6'):
        assert p['keep_closure'] == (p['transition'] != '关机重启') and p['keep_history']
    assert {p['situation'] for p in params('Q26.7')} == {'障碍已移除', '障碍仍在', '出现行人', '其他封路仍有效', '原路恢复后旧授权到达'}
    assert {p['wait_reason'] for p in params('Q26.8') if p['freeze_clock']} == {'仿真暂停'}
    assert {p['fault'] for p in params('Q26.9')} == {'备选搜索失败', '候选提交失败', '多模块重复上报', '恢复预算耗尽'}


def test_recovery_simulated_input_and_motion_are_separate():
    for r in (r for r in DATA if r['category'] == 'S09'):
        p = r['params']
        assert (p['max_stopped_abs_speed_mps'], p['stopped_hold_s']) == (0.05, 1)
        assert all(term in r['evidence'] for term in ('模拟输入', '算法回执', '仿真车体实测', '有效新轨迹', '执行权限'))
    modes = ['停车切换', '行驶中切换']
    assert {(p['edge'], p['mode']) for p in params('Q27.1') if 'mode' in p} == set(product(['入区', '离区'], modes))
    assert {p['correct_initial_mode'] for p in params('Q27.1') if p['edge'] == '区内起步'} == {False, True}
    assert values('Q27.2', 'mode', 'failure') == set(product(modes, ['失败', '超时', '位置跳变', '质量不足', '迟到回执', '错误访问回执']))
    assert {p['transition'] for p in params('Q27.3')} == {'橙区退出', '红区退出', '红退橙', '红退黄', '停车前目标离开', '解除期间再次侵入'}
    assert values('Q27.4', 'fault', 'duration_s') == set(product(['感知缺帧', '局部规划求解失败'], [0.1, 0.5, 1, 2]))
    assert values('Q27.5', 'stream', 'duration_s') == set(product(['定位', '感知', '控制反馈'], [5, None]))
    assert values('Q27.6', 'module', 'restart') == set(product(['GP', 'LP', 'C'], [False, True]))
    assert values('Q27.7', 'displaced', 'choice') == set(product([False, True], ['继续执行', '保持暂停', '取消任务']))
    assert values('Q27.8', 'simulated_event', 'action') == set(product(['实体急停', '碰撞', '失控', '独立紧急制动锁定'], ['普通继续', '人工复位']))
    assert {p['invalid'] for p in params('Q27.9')} == {'未停稳', '故障未解除', '旧轨迹', '旧执行权限', '旧确认回执', '任务已变化'}
    assert values('Q27.10', 'first', 'second') == {
        ('定位丢失', '暂停'), ('规划超时', '红区'), ('控制失联', '急停'), ('故障锁定', '切换任务')}
