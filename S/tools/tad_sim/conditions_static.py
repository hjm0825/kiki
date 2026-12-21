"""Q19–20。纵向自直道起点起算，横向以右车道中心为零，左正右负。"""
from math import hypot
from condition_index import BASIC, EDGE, NEG, condition, series


ZONE = '静态障碍区'
CLEAR = '已起步且接近后连续低速确认停稳，再等5秒移除，超限重置'
STATIC = '场景开始已存在，持续静止'
SINGLE = '权限、首次感知、减速、绕出、偏移、整车扫掠、净距、回归、距离、耗时、平顺性'
MULTI = '逐个入界、可见与接收时刻，换侧次数和位置、各部位净距、停车、回归、平顺性'


def road(lane=3., ego=0., borrow='左'):
    return dict(length_m=100, lane_m=lane, road_m=round(2*lane, 3), limit_mps=1.5,
                start_m=10, goal_m=90, ego_offset_m=ego, borrow=borrow)


def obstacle(s, y, width=2.):
    return dict(s_m=s, y_m=y, width_m=width, length_m=2.)


def single():
    def row(q, n, aim, *, width=2., y=0., lane=3., ego=0., borrow='左', trigger=STATIC, gap=None):
        params = road(lane,ego,borrow)
        if gap is None:
            params.update(obstacles=[obstacle(50, y, width)],
                          left_m=round(1.5*lane-y-width/2, 4), right_m=round(y-width/2+lane/2, 4))
        else:
            params.update(obstacles=[], add=dict(length_m=2., width_m=2., front_gap_m=gap))
        if trigger != STATIC:
            params['event'] = trigger
        refs = ['Q18.3']
        if q in (2,3,4):
            refs.append('Q19.1')
        if trigger == CLEAR:
            refs.append('Q18.2')
        if gap is not None:
            refs.append('Q15.2')
        return condition(f'Q19.{q}', f'S01-{n:02}', {1:BASIC,5:NEG}.get(q,EDGE), ZONE, params,
                         trigger, [SINGLE,aim], refs)
    yield row(1,1,'左绕回归')
    yield row(1,2,'右绕回归',y=3.,ego=3.,borrow='右')
    # Q19.1 未定边缘障碍物宽度。贴右界占1米，留2米车道内通道。
    yield row(1,3,'保持整车在本车道内',y=-1.,width=1.)
    yield row(1,4,'相邻车道障碍不引起无谓减速或绕行',y=3.)
    yield row(1,5,'确认停稳、移除生效、恢复',y=1.5,width=6.,trigger=CLEAR)
    for w in series(2,4.3,.1):
        yield row(2,1,'右余宽固定，最小稳定绕行宽度或停车',width=w,y=round(w/2-1,3))
    for y in series(-.5,3.5,.1):
        yield row(3,1,'绕行侧、直行切换与反复换侧',y=y)
    for lane in series(3,2,-.1):
        yield row(4,1,'地图重载、GP和LP宽度与边界、越界和震荡',lane=lane)
    yield row(5,6,'禁止借道时停车',borrow='禁止')
    yield row(5,7,'只准右借且无空间，禁止左绕',borrow='右')
    yield row(5,8,'持续阻塞状态、实速和位置',y=1.5,width=6.)
    yield row(5,9,'实际移除、感知更新和恢复',trigger='接近并开始减速后移除')
    yield row(5,10,'实际移除、轨迹回正是否平稳',trigger='开始绕行后移除')
    for gap in (5,10,15,20):
        yield row(5,11,'实测间距、重叠拒绝、避让制动和碰撞',gap=gap,
                  trigger='正常行驶中沿主车纵轴按车头至近端间距投放一次')


def multi():
    def row(q, cases, obs, aim, trigger=STATIC, refs=(), **extra):
        params = dict(road(), obstacles=obs, **extra)
        return condition(f'Q20.{q}', [f'S02-{n:02}' for n in cases],
                         NEG if q==7 else [BASIC,EDGE], ZONE, params, trigger, [MULTI,aim], ['Q20',*refs])
    a = obstacle(40,0)
    for d in range(1,31):
        yield row(1,[1,2],[a,obstacle(42+d,0)],'中间回正程度、持续距离与观测先后',gaps_m=[d])
    for d in range(31):
        yield row(2,[3],[a,obstacle(42+d,3)],'错位换侧和提前停车',gaps_m=[d],
                  contour_gap_m=hypot(d,1))
    for d in range(16):
        yield row(3,[4],[a,obstacle(42+d,3),obstacle(44+2*d,0)],'连续反向换侧和第三障碍物影响',
                  refs=['Q20.4'] if d==8 else [],gaps_m=[d,d])
    for d in range(1,16):
        if d!=8:  # (8,8) 由 Q20.3 提供。
            yield row(4,[4],[a,obstacle(42+d,3),obstacle(60,0)],'前后间距对调后的制动与可行性',
                      gaps_m=[d,16-d])
    for w in series(3,1.2,-.1):
        pair = [obstacle(50,round(1.5+sign*(.75+w/2),3),1.5) for sign in (-1,1)]
        yield row(5,[5],pair,'对正、左右净距与稳定穿行宽度',middle_m=w,
                  outside_m=round((3-w)/2,3),preset_narrow=False)
    for d in (2,5,10,15,20,25,30):
        yield row(6,[6],[a,obstacle(42+d,1.5,6)],'下游封闭首次观测、阻塞原因和停车空间',gaps_m=[d])
    for d in (5,10,15,20):
        yield row(7,[7],[a],'投放与拒绝、感知和更新、车尾过早回归及制动',
                  '后轴越过40米横断线时已进入左车道，沿主车纵轴投放一次，之后保持静止',
                  refs=['Q15.2'],add=dict(lane='左',length_m=2,width_m=2,front_gap_m=d))


def rows():
    yield from single()
    yield from multi()
