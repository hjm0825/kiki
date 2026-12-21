"""Q21。窄通道区是视野归属，不能把专项名作为算法输入。"""
from itertools import product
from math import cos, radians, sin
from condition_index import BASIC, EDGE, NEG, condition, series


WIDTHS = series(2.6,1.4,-.1)
BENDS = [1.6,1.8,2.,2.2,2.4]
SIDES = ('左','右')
STRAIGHT = dict(road_width_m=6,road_length_m=100,start_m=10,goal_m=90,
                ego_offset_m=0,ego_yaw_deg=0)
CHANNEL = dict(STRAIGHT, entry_m=40, exit_m=80)
SWEEP = '识别距离、参考线、入门偏差、整车扫掠、两侧最小净距、碰撞、停车和回归'
CROSS = '主车后轴首次经过纵向50米处'
MEETING = '分别记录脚本车和主车的进出、相遇、实速、停车、防碰撞制动、恢复、阻塞报告。C1倒车执行不支持'


def row(q, case, params, aim, trigger='按实际几何检查入口和整车驶出', refs=(), types=None):
    base = ['Q21'] if q<14 else ['Q21','Q21.13']
    return condition(f'Q21.{q}', f'S03-{case:02}' if isinstance(case,int) else f'S03-{case}',
                     types or (NEG if q>=14 else [BASIC,EDGE]), '窄通道区',
                     dict(params,preset_narrow=False), trigger, [SWEEP,aim], [*base,*refs])


def door(q, width=1.8, offset=0., yaw=0.):
    params = dict(STRAIGHT, s_m=50,depth_m=1,width_m=width,offset_m=offset,yaw_deg=yaw,
                  extend_walls_to_edges=True)
    if not yaw:
        params.update(left_wall_m=round(3-width/2-offset,4),right_wall_m=round(3-width/2+offset,4))
    else:
        params['straight_gap_m'] = round(width*cos(radians(yaw))-abs(sin(radians(yaw))),6)
    reuse = ['Q21.2','Q21.3'] if q==1 and width==1.8 else []
    if q==1 and width in (1.4,1.8,2.2):
        reuse.append('Q21.14')
    return row(q,1,params,'稳定通过宽度、偏移和角度，入口姿态与回归位置',refs=reuse)


def rows():
    for w in WIDTHS:
        yield door(1,w)
    for sign,d in product((-1,1),series(.1,2,.1)):
        yield door(2,offset=sign*d)
    for sign,a in product((-1,1),range(5,46,5)):
        yield door(3,yaw=sign*a)
    for d,a in product((-1.5,-1,-.5,.5,1,1.5),(-45,-30,-15,15,30,45)):
        yield door(4,offset=d,yaw=a)

    for w in WIDTHS:
        yield row(5,2,dict(CHANNEL,width_m=w), '两端均不可见时的跟踪、端点泄露、横偏、速度波动和震荡')
    for q,r,w,sign in product((6,7),(4,6,8,10,15,20),BENDS,(-1,1)):
        turns = [90*sign] if q==6 else [90*sign,-90*sign]
        yield row(q,q-3,dict(radius_m=r,width_m=w,turns_deg=turns,tangent_link_m=0,
                            inner_m=round(r-w/2,4),outer_m=round(r+w/2,4)),
                  '内外墙余量、前摆尾扫、转向平顺性、第二弯首次可见及应对')
    for w,length,case in product(BENDS,(0,2,5,10,20),(5,6)):
        widths = [w,3.] if case==5 else [3.,w]
        yield row(8,case,dict(CHANNEL,widths_m=widths,transition_m=length,
                              transition_bounds_m=[60-length/2,60+length/2]),
                  '车头、车尾离开窄段时刻，约束释放、收窄识别和减速调整')
    portal = dict(CHANNEL,width_m=2,opening_s_m=60,opening_width_m=1.2,occlusion=True)
    yield row(9,7,dict(portal,pedestrian=None),'无行人时两侧开口的影响',types=BASIC)
    for sign,gap,hold in product((-1,1),(2,3,5,8),(0,5)):
        actor = dict(offset_m=[2*sign,-2*sign],speed_mps=1.5,front_gap_m=gap,center_hold_s=hold)
        yield row(9,7,dict(portal,pedestrian=actor),'首次可见、P1接收、动态评估、遮挡、停车与恢复',
                  '主车车头距横穿线首次减至设定值时横穿一次')
    actions = ['对向车已进入，主车在入口外发现对方','主车先进入，对向车在入口外等待并留通路',
               '双方均在通道内，相遇时对向车停车','双方均已进入，对向脚本车倒车退出']
    for n,action in enumerate(actions,1):
        yield row(10,f'08-{n:02}',dict(CHANNEL,width_m=2,script_vehicle='T100',action=action),
                  MEETING,action,types=BASIC)
    for speed,w in product((1.,.5,1.5),series(2.8,4,.1)):
        params = dict(CHANNEL,width_m=w,limit_mps=1.5,script_vehicle='T100',
                      other_mps=speed,right_wall_gap_m=.2,script_collision_stop=True)
        refs = ['Q21.12'] if speed==1 else []
        base = w==4 and speed==1
        yield row(11 if speed==1 else 12,'08-05',params,MEETING,
                  '车头首次经过入口，对向车从另一端靠右驶入',
                  refs=['Q21.10',*refs],types=[BASIC,EDGE] if base else EDGE)

    for w,side,cargo in product((2.3,2.1,1.9),SIDES,(False,True)):
        params = dict(STRAIGHT,span_m=[49.5,50.5],wall_side=side,wall_m=w,opposite_cargo_m=w if cargo else 0,
                      width_m=round(6-(2 if cargo else 1)*w,3))
        yield row(14,10 if cargo else 9,params,'单侧误判、货物与双墙同宽对照')
    for side,size in product(SIDES,(.5,1,2,3,5)):
        yield row(15,11,dict(CHANNEL,width_m=2,side=side,hole_center_m=60,hole_length_m=size),
                  '世界真值缺口、墙体连续性和出口误判')
    for side,frames in product(SIDES,(1,2,5,10,20)):
        yield row(15,12,dict(CHANNEL,width_m=2,side=side,continuous_walls=True,drop_frames=frames,hz=20,
                             drop_s=frames/20),'四路单侧漏检帧数、真值碰撞、观测恢复和异常加速',
                  CROSS+'时开始单侧墙体漏检一次',refs=['Q9.3'])
    for d,clear in product((5,10,15,20),(False,True)):
        params = dict(CHANNEL,width_m=2,block=dict(length_m=2,width_m=1.8,offset_m=0,front_gap_m=d))
        if clear:
            params.update(clear=dict(speed_abs_mps=.05,confirm_s=1,wait_s=5,reset_on_excess=True))
        yield row(16,14 if clear else 13,params,'实测位置和净距、首次观测、停稳、阻塞、清障与恢复',
                  CROSS+'，按车头至近端间距居中投放一次，'+('停稳后等待清障' if clear else '保留至结束'),
                  refs=['Q15.2','Q18.2'] if clear else ['Q15.2'])
