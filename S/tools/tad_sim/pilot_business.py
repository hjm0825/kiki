"""Q24.2 和 Q25.4 的冻结试跑布置，单位为米，直道自西向东。"""
from pathlib import Path

import yaml
from module_binding import digest


def build(row, x, y):
    p = row['params']
    category = {'Q24.2':'S06','Q25.4':'S07'}.get(row['clause'])
    key = digest([row['clause'], row['cases'], p])
    if (not category or row['category'] != category or row['id'] != category+'-'+key[:16]
            or row['input_digest'] != digest([row['zone'],p])):
        raise ValueError('试跑业务条件与冻结编号或输入摘要不一致')
    road = 'pilot_straight'
    spec = yaml.safe_load((Path(__file__).resolve().parents[2]/'vehicle/t100.yaml').read_text())
    left = spec['envelope_m']['left']
    d = p['clearance_m']
    if (p['road_length_m'], p['road_width_m'], p['speed_limit_mps']) != (100, 6, 1.5):
        raise ValueError('试跑道路参数与布置不一致')
    if (row['clause'] == 'Q24.2' and p['measurement'] == '精确输入'
            and p['threshold_mm'] == 350 and p['dock_length_m'] == 30
            and d in (.349, .350, .351) and d == (350+p['offset_mm'])/1000):
        edge = y+left+d
        dock = dict(kind='dock', road=road, mode='exact', distance=d,
                    points=[[x+30, edge], [x+60, edge]])
        return dict(barriers=[], draft=dict(added=dict(q24_dock=dock)))
    if (row['clause'] == 'Q25.4' and p['side'] == '左' and p['extent_m'] == 3
            and p['active_region_length_m'] == 30 and d in (2.95, 3., 3.05)):
        area = dict(kind='obs_check', road=road, mode='left', distance=p['extent_m'], speed=.5,
                    points=[[x+25,y-3], [x+55,y-3], [x+55,y+3], [x+25,y+3]])
        # 在主车到达侧方时才置入，避免提前把行人作为前方障碍。路线不进入感知。
        px, py = x+40, y+left+d+.25
        actor = dict(op='add', kind='pedestrian', id=25, x=px, y=py, yaw=0.,
                     length=.5, width=.5, height=1.7, speed=0., route=[[px,py]])
        event = dict(condition=dict(type='line', points=[[px,y-3], [px,y+3]]),
                     actions=dict(place=dict(command=actor)))
        return dict(barriers=[], draft=dict(added=dict(q25_area=area), events=dict(q25_side=event)))
    raise ValueError('非本轮月台或侧方检测试跑条件')
