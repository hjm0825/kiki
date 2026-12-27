"""按冻结条款组装 S05–S09 输入。所有附加布置由同一输入摘要绑定。"""
from copy import deepcopy
import math

from formal import require
from formal_blockage import WALL, prepare as blockage
from formal_dock import line
from formal_dock_input import DockInput
from formal_native_inputs import frozen_car
from formal_perception_gap import gap_draft
from formal_permit_scene import draft as single_visit, elements
from formal_visit import program as visits


# 无法用现有场景或 S 发送端完成的实际刺激。不能因为有占位道路就进入运行。
BLOCKERS = {
    'Q26.9': ('恢复预算耗尽注入及计次回读',),
    'Q27.3': ('保护区侵入和解除期间的二次侵入触发',),
    'Q27.7': ('接管移位、重新定位与用户本次选择',),
}

# 固定 pilot_b3 的中心。geometry 在实际导出的分支上独立核对。
BLOCK_B = dict(WALL, id=27, x=213.5, y=537.7217460130578)


def _person(key, x, y, speed=0., end=None):
    return dict(op='add', kind='pedestrian', id=key, x=x, y=y, yaw=0., length=.5, width=.5, height=1.7,
                speed=speed, route=[[x, y if end is None else end]])


def _traffic(row):
    clause = row['clause']
    if clause in ('Q23.1', 'Q23.2', 'Q23.3'):
        return single_visit(row)
    cfg = visits(row, elements())
    events = cfg['events']
    if clause == 'Q23.6':
        # 先在 A1 前出现行人，再等车在区内停稳。许可只发一次，五秒后行人离开。
        # 真实行人停因仍需 LD/LP 输出支持，不能由事件成功推断。
        person = _person(23, 189., 420.)
        events = dict(person=dict(condition=dict(type='region', target='A', edge='enter'),
                                  actions=dict(place=dict(command=person))),
                      one=dict(requires=['person'], condition=dict(type='all', hold_ms=1000, items=[
                          dict(type='state', value=.05), dict(type='region', target='A', edge='inside')]),
                          actions=dict(send=events['one']['actions']['send'],
                                       leave=dict(wait=['send'], delay_ms=5000,
                                                  command=dict(op='script', kind='pedestrian', id=23,
                                                               speed=1., route=[[189., 415.]])))))
    return dict(added=cfg['elements'], events=events)


def _dock(row, shape):
    clause = row['clause']
    if clause in ('Q24.2', 'Q24.3'):
        return DockInput(row).draft()
    if clause == 'Q24.4':
        # 固定月台，主车按原生路线行驶。两段各长 15 m，零速档可能使远离段无法触发。
        outer = 370.+shape['left']+1.225
        inner = 370.+shape['left']+.04
        span = math.sqrt(15.**2-(outer-inner)**2)
        edge = [[195.-span, outer], [195., inner], [195.+span, outer]]
    else:
        edge = line('左', .4, shape)
    dock = dict(kind='dock', road='pilot_straight', mode='geometry', points=edge)
    draft = dict(added=dict(q24_dock=dock))
    if clause == 'Q24.7':
        # 将未放行停车点布置在月台平行段，停稳后 5 s 才发本次许可。
        draft['added'].update(A=dict(kind='traffic', zone=23, entries=dict(entry1='A1'),
            points=[[180., 367.], [210., 367.], [210., 373.], [180., 373.]]),
            entry1=dict(kind='trigger', points=[[180., 367.], [180., 373.]]),
            A1=dict(kind='stop', area='A', points=[[190., 370.]]))
        cmd = dict(op='permit', mode='once', target='A',
                   metadata=dict(request=row['id'], vehicle='Ego_001', visit=1))
        cond = dict(type='all', hold_ms=1000, items=[dict(type='region', target='A', edge='inside'),
                                                    dict(type='state', value=.05)])
        draft['events'] = dict(q24_release=dict(condition=cond, delay_ms=5000, actions=dict(send=dict(command=cmd))))
    return draft


def _obs(row, shape):
    area = dict(kind='obs_check', road='pilot_straight', mode='left', distance=3., speed=.5,
                points=[[175., 367.], [205., 367.], [205., 373.], [175., 373.]])
    # 脚本真值始终为 25。换号只作用于交付的检测样本，不能删除并重建世界对象。
    crossing = row['clause'] == 'Q25.8'
    y = 370.+shape['left']+2.95+.25
    actor = _person(25, 190., y, 1., 365.) if crossing else _person(25, 190., y)
    x = 186. if crossing else 190.
    event = dict(condition=dict(type='line', points=[[x, 367.], [x, 373.]]),
                 actions=dict(place=dict(command=actor)))
    return dict(added=dict(q25_area=area), events=dict(q25_side=event))


def _block(row):
    if row['clause'] == 'Q26.2':
        walls, plan = blockage(row)
        return dict(barriers=walls, draft=dict(events=plan['events']))
    label = 'q26_cargo' if row['clause'] == 'Q26.1' else 'q26_block'
    walls = [dict(event=label, at_ms=0, command=dict(WALL))]
    if row['clause'] == 'Q26.3':
        walls.append(dict(event='q26_block_b', at_ms=0, command=dict(BLOCK_B)))
    return dict(barriers=walls, draft={})


def _recovery(row):
    if row['clause'] == 'Q27.4':
        return gap_draft(row)
    if row['clause'] in ('Q27.1', 'Q27.2'):
        # P1 的 GPS 区为 11。中央 30 m 为非 GPS 区，非 GPS 不能证明室内定位成功。
        def gps(x, end):
            return dict(kind='location', mode='gps', points=[[x, 367.], [end, 367.], [end, 373.], [x, 373.]])
        return dict(added=dict(q27_west=gps(150., 180.), q27_east=gps(210., 250.)))
    return dict(added=dict(q27_gps=dict(kind='location', mode='gps',
                points=[[180., 367.], [210., 367.], [210., 373.], [180., 373.]])))


def build(row):
    category = row['category']
    if category == 'S08':
        return _block(row)
    if category == 'S05':
        draft = _traffic(row)
    elif category == 'S09':
        draft = _recovery(row)
    else:
        require(category in ('S06', 'S07'), '末段专项类别')
        shape = frozen_car()['envelope_m']
        draft = (_dock if category == 'S06' else _obs)(row, shape)
    return dict(barriers=[], draft=deepcopy(draft))
