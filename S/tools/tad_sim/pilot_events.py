"""冻结试跑条件中的脚本车、区域许可、清障及感知缺帧。坐标为直道起点。"""
from pathlib import Path

import yaml

from module_binding import digest


def _follow(row, x, y):
    p = row['params']
    if (p['front_mps'], p['gap_m']) not in ((.5, 2), (1., 10), (1.5, 20)):
        raise ValueError('跟车速度或间距不在试跑范围')
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / 'vehicle/t100.yaml').read_text())
    shape, body = spec['envelope_m'], spec['dimensions']
    # 脚本对象以包围盒中心定位。后轴沿道路中心线，保留左右不对称的轮廓。
    cx = x + 10 + shape['front'] + p['gap_m'] + body['length_m'] / 2
    cy = y + (shape['left'] - shape['right']) / 2
    cmd = dict(op='add', kind='vehicle', id=22, x=cx, y=cy, yaw=0.,
               length=body['length_m'], width=body['width_m'], height=body['height_m'],
               speed=p['front_mps'], route=[[x + p['length_m'] - 2, cy]])
    event = dict(condition=dict(type='time', ms=0), actions=dict(spawn=dict(command=cmd)))
    return dict(barriers=[], draft=dict(events=dict(q22_follow=event)))


def _permit(row, x, y):
    p = row['params']
    if p['entry'] != '1' or (p['event'], p['mode'], p['delay_s']) not in (
            ('入区', 'once', 0), ('入区', 'once', 2), ('始终不放行', 'none', None)):
        raise ValueError('许可时机或入口不在试跑范围')
    start = x + 30
    end = start + p['area_length_m']
    half = p['lane_width_m'] / 2
    lo, hi = y - half, y + 10 + half
    area = dict(kind='traffic', zone=23, entries=dict(entry1='A1', entry2='A2'),
                points=[[start, lo], [end, lo], [end, hi], [start, hi]])
    elements = dict(A=area)
    for index, center in enumerate((y, y + 10), 1):
        elements[f'entry{index}'] = dict(kind='trigger', points=[[start, center-half], [start, center+half]])
        elements[f'A{index}'] = dict(kind='stop', area='A', points=[[start+p['stop_offset_m'], center]])
    cmd = dict(op='permit', target='A', mode=p['mode'],
               metadata=dict(request=row['id'], vehicle='Ego_001', visit=1))
    event = dict(condition=dict(type='region', target='A', edge='enter'),
                 delay_ms=(p['delay_s'] or 0) * 1000, actions=dict(send=dict(command=cmd)))
    return dict(barriers=[], draft=dict(added=elements, events=dict(q23_entry=event)))


def _blockage(row, x, y):
    p = row['params']
    if p['clear_after_ms'] not in (5000, 10000, 10050) or p['keep_blocked'] or p['road_width_m'] != 6:
        raise ValueError('清障时刻或全幅宽度不在试跑范围')
    # 已核对 A 的 s=54–56 为直线，路界 y±3，位于分岔 s=42 与汇合 s=85 之间。
    # 事件引擎逐步重验同一实体的创建时刻、位姿、尺寸及实测车速。只在两者
    # 同时持续成立时启动等待。P1 是否登记封路须另查算法记录。
    cmd = dict(op='add', id=26, x=x+55, y=y, yaw=0., length=2., width=p['road_width_m'], height=1.)
    trigger = dict(type='state', value=.05, hold_ms=1000,
                   clearance=dict(barrier=cmd, approach_m=25., wait_ms=p['clear_after_ms']))
    event = dict(condition=trigger, actions=dict(remove=dict(command=dict(op='remove', id=26))))
    return dict(barriers=[dict(event='q26_block', at_ms=0, command=cmd)],
                draft=dict(events=dict(q26_clear=event)))


def _gap(row, x, y):
    p = row['params']
    if p['fault'] != '感知缺帧' or p['duration_s'] not in (.1, .5, 2):
        raise ValueError('异常类型或时长不在试跑范围')
    start, end = x+30, x+30+p['switch_region_length_m']
    half = p['road_width_m'] / 2
    area = dict(kind='location', mode='gps', points=[
        [start, y-half], [end, y-half], [end, y+half], [start, y+half]])
    # 在区内另设触发线，避免将定位切换与感知断流施加在同一步。
    trigger = dict(type='line', points=[[x+40, y-half], [x+40, y+half]])
    cmd = dict(op='perception', ego='Ego_001', action='interrupt', frames=round(p['duration_s']*20))
    event = dict(condition=trigger, actions=dict(interrupt=dict(command=cmd)))
    return dict(barriers=[], draft=dict(added=dict(q27_gps=area), events=dict(q27_gap=event)))


def build(row, x, y):
    """仅解析已由专项计划核验的条目。本函数不授予试跑或借道权限。"""
    cases = {'Q22.2': ('S04', _follow), 'Q23.1': ('S05', _permit),
             'Q26.2': ('S08', _blockage), 'Q27.4': ('S09', _gap)}
    category, builder = cases.get(row['clause'], (None, None))
    key = digest([row['clause'], row['cases'], row['params']])
    if (not category or row['category'] != category or row['id'] != category+'-'+key[:16]
            or row['input_digest'] != digest([row['zone'], row['params']])):
        raise ValueError('试跑事件与冻结条件编号或参数摘要不一致')
    return builder(row, x, y)
