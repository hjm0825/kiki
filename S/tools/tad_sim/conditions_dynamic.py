"""Q22 七类动态交通。事件以实测里程、投影间距、状态或仿真时间为准。"""
from itertools import product
from condition_index import BASIC, EDGE, NEG, condition


MAIN, CROSSING, WAREHOUSE = '主干道','交叉路口区','厂房及仓库区'
SHARED = '脚本实际执行、主车可见性、P1接收与决策、控制请求、实速、净距、碰撞'
FOLLOW = '跟随分支触发依据、沿线净距、稳定车距与速度误差、响应延迟和震荡'
WAIT = '跟停间距、实际停因和算法已知停因、连续停驶计时、绕行及再起步延迟'
PASS = '预测冲突、速差、权限、放弃、中止、超越和整车回归、制动及报警'
PHASES = ('车身首次跨越分界线','主车头与前车尾平齐','两车头平齐','主车尾与前车头平齐且尚未回归')
SLOW, HARD = (.05,.1,.2), (.5,1.,2.)
LEADS = (.3,.4,.5,.6,.8)
STRAIGHT = dict(length_m=200,lane_m=3,ego_mps=0,limit_mps=1.5,observe_s=90)
LEAD = dict(STRAIGHT,front_vehicle='T100',gap_m=5,overtake=False)
CRUISE = dict(LEAD,front_mps=1.,brake_mps2=.5)
TWO = dict(STRAIGHT,lanes='同向双车道',borrow=True,overtake=True,gap_m=5,front_mps=.4)
OPPOSITE = dict(TWO,lanes='双向两车道',occupy_opposite=True)


def row(q, case, params, trigger, aim, zone=MAIN, types=(BASIC,EDGE)):
    cases = ['S04-'+c for c in (case if isinstance(case,list) else [case])]
    refs = ['Q22']
    if q<=21:
        refs.append('Q22.1' if q<=7 else 'Q22.8' if q<=15 else 'Q22.16')
    if q>=21:
        params = dict(dict(STRAIGHT,ego_start_m=10) if zone==MAIN else
                      dict(ego_mps=0,limit_mps=1.5,observe_s=180,lane_m=3),**params)
        if q==21:
            refs.append('Q22.15')
    return condition(f'Q22.{q}',cases,types,zone,params,trigger,[SHARED,aim],refs)


def following():
    for speed,gap in product((.5,.8,1.,1.2,1.5),(2,5,10,15,20)):
        yield row(2,'01-01',dict(LEAD,front_mps=speed,gap_m=gap),'前车持续匀速同道',FOLLOW)
    for q,rates in ((3,SLOW),(4,HARD)):
        for rate,target in product(rates,(.8,.5,.2)):
            yield row(q,f'01-0{q-1}',dict(CRUISE,brake_mps2=rate,target_mps=target,at_m=40),
                      '前车累计行驶至指定里程减速一次后匀速',FOLLOW,
                      types=(BASIC,EDGE,NEG) if q==4 else (BASIC,EDGE))
    for rate,target in product((.1,.5,1.),(.8,1.,1.2,1.5)):
        yield row(5,'01-04',dict(LEAD,front_mps=.5,accel_mps2=rate,target_mps=target,at_m=20),
                  '前车累计行驶至指定里程加速一次后匀速',FOLLOW)
    for rate,hold in product((.2,.5,1.),(1,3,5)):
        yield row(6,'01-05',dict(LEAD,front_mps=.5,at_m=20,accel_mps2=rate,brake_mps2=rate,
                               cycle_mps=[1.,.5],each_hold_s=hold,cycles_count=3),
                  '前车按里程开始三轮加速、保持、减速、保持，之后匀速',FOLLOW)
    for angle,radius,speed in product((-90,90),(5,10,15,20),(.5,.8,1.)):
        bend = dict(LEAD,observe_s=150,front_mps=speed,front_rear_axle_to_entry_m=20,
                    angle_deg=angle,radius_m=radius)
        del bend['length_m']
        yield row(7,'01-06',bend,'前车依次经过直道、匀速圆弧和出口直道',FOLLOW)


def waiting():
    for (v,d),rate in product(((.5,20),(.8,32),(1.,40)),SLOW+HARD):
        yield row(9,'02-01' if rate in SLOW else '02-02',
                  dict(CRUISE,front_mps=v,at_m=d,brake_mps2=rate,target_mps=0,borrow=False),
                  '前车累计行驶至指定里程后制动至静止，保持至观察结束',WAIT)
    for q,hold,rate in product((10,11),(1,3,5,10,20),(.1,.5,1.)):
        params = dict(CRUISE,at_m=40,target_mps=0,hold_s=hold,accel_mps2=rate,
                      resume_mps=1.,borrow=False,cycles_count=1)
        if q==11:
            params.update(cycles_count=3,observe_s=180,cruise_per_cycle_s=5)
        yield row(q,f'02-0{q-7}',params,'前车累计行驶至指定里程后开始循环，从每次实际停止起计时，最后匀速',WAIT)
    for action,hold in product(('两前车依次停车再依次起步','先放前车再放主车','先放主车再放前车'),(5,15,30)):
        queue = action.startswith('两')
        params = dict(CRUISE,action=action,hold_s=hold,fixed_permission=False)
        if not queue:
            params['permission_interval_s'] = 5
        yield row(12,'02-05',params,action,WAIT+'、许可先后和本次停车点越线',
                  MAIN if queue else '交通管制区')
    for (borrow,busy),hold in product(((False,False),(True,False),(True,True)),(15,30,60)):
        # 沿用前车40米制动点。最长等待组理论上102秒才重新起步。
        yield row(13,'02-06',dict(CRUISE,at_m=40,observe_s=120,borrow=borrow,adjacent_busy=busy,
                                  hold_s=hold,report_cause=False),
                  '前车累计行驶至指定里程后制动，不提供停因，从实际停止起等待后重新起步',
                  WAIT,types=(EDGE,NEG))
    for i,state in enumerate(('空闲','空闲','持续占用','占用后恢复空闲'),1):
        yield row(14,f'02-07-0{i}',dict(borrow=i!=2,adjacent=state,preserve_vehicle_id=True,
                                     world_failure=True),
                  '故障前车持续占道，保留车辆类型和原目标编号',WAIT+'、故障输入支持缺口',types=(BASIC,NEG))
    for allow,phase in product((True,False),PHASES):
        yield row(15,'02-08',dict(borrow=True,overtake=allow,phase=phase,front_mps=0,
                                  accel_mps2=.5,target_mps=1.,limit_mps=1.5),
                  phase+'时前车重新起步一次',PASS,types=(EDGE,NEG))


def passing():
    for v,t in product(LEADS,(2,5,10,20,30)):
        yield row(17,['03-01','03-02'],dict(TWO,front_mps=1.5,at_m=30,brake_mps2=.5,
                                          low_mps=v,hold_s=t,accel_mps2=.5,resume_mps=1.5,adjacent='空闲'),
                  '累计行驶至指定里程减速，达到低速后计时，结束后恢复',PASS)
    for v,gap,allow in product(LEADS,(2,3,5,10,20),(True,False)):
        yield row(18,'03-03' if allow else '03-04',dict(TWO,front_mps=v,gap_m=gap,
                                                     overtake=allow,adjacent='空闲'),
                  '前车持续匀速，相邻车道空闲',PASS)
    for v,gap in product((1.,1.2,1.5),(1,3,4,5,10)):
        yield row(19,'03-05',dict(TWO,rear_mps=v,rear_gap_m=gap,borrow_side='左'),
                  '开局左后方同向来车，按主车尾至后车头量距',PASS+'、后向范围与首次观测')
    for v,gap in product((.5,1.,1.5),(5,10,15,20,23)):
        yield row(20,'03-06',dict(OPPOSITE,oncoming_mps=v,head_gap_m=gap),
                  '开局已有对向车，按车头间距量距',PASS+'、对向车首次观测与驶出先后')
    for phase,target in product(PHASES,(.8,1.2,1.5)):
        yield row(21,'03-07',dict(TWO,phase=phase,accel_mps2=1.,target_mps=target),
                  phase+'时前车加速一次',PASS,types=NEG)
    for phase,gap,speed in product(PHASES[:3],(10,15,20),(1.,1.5)):
        yield row(21,'03-08',dict(OPPOSITE,phase=phase,head_gap_m=gap,oncoming_mps=speed),
                  phase+'时新增对向车一次，核验重叠',PASS,types=NEG)
    for gap,open_gap in product((3,5,10),(False,True)):
        params = dict(TWO,ahead_mps=.4,ahead_gap_m=gap)
        if open_gap:
            params.update(accel_mps2=.5,brake_mps2=.5,peak_mps=1.2,final_mps=.4,target_gap_m=15)
        yield row(21,'03-09',params,'两车头平齐后拉开至指定净距' if open_gap else '前方同速车保持间距',
                  PASS+'、初始即放弃的原因',types=NEG)
    for back,head in product((3,5),(10,15)):
        yield row(21,'03-10',dict(OPPOSITE,behind_lead_gap_m=back,behind_lead_mps=.4,
                                  head_gap_m=head,oncoming_mps=1.5),
                  '主车完全驶离且并行时，前车后方同速车和对向车一起校验投放一次',
                  PASS+'、两种回归方案和最小风险处置',types=NEG)


def merging():
    aim = '横移、压线、侵入、驶离、目标切换、误制动和紧急处置'
    base = dict(lanes='同向双车道',overtake=False,profile='半余弦',gap_m=15)
    for side,v,gap,d in product(('左','右'),(.8,1.2),(2,5,10),(8,12)):
        yield row(22,'04-01',dict(base,side=side,speed_mps=v,trigger_gap_m=gap,shift_length_m=d,shift_m=3),
                  '邻车领先净距首次缩至设定值时切入',aim)
    for side,d,extra in product(('左','右'),(8,12),(False,True)):
        params = dict(base,side=side,speed_mps=.8,at_m=20,shift_length_m=d,shift_m=3,gap_m=5)
        if extra:
            params.update(ahead_gap_m=10,ahead_mps=.8)
        yield row(22,'04-02',params,'前车达到设定里程后切出',aim)
    for side,v,move in product(('左','右'),(.8,1.2),(True,False)):
        params = dict(base,side=side,speed_mps=v,trigger_gap_m=5,shift_m=.5 if move else 0)
        if move:
            params['out_back_m'] = [8,8]
        yield row(22,'04-03',params,'缩至指定净距后靠线再回正' if move else '缩至指定净距后直行',
                  aim+'、全程未越线',types=NEG)


def crossing():
    aim = '时空冲突、行人让行、四路感知、历史预测、清空次数、跳过周期和释放帧'
    for actor,sign in product(('车辆','叉车','行人'),(-1,1)):
        base = dict(actor=actor,offset_m=[4.5*sign,-4.5*sign],occlusion=False,forced_stop=False)
        for d,speed in product((3,5,8,12),(1. if actor=='行人' else .8,1.5)):
            yield row(23,'05-01',dict(base,trigger_gap_m=d,speed_mps=speed),
                      '车头距横穿线达到指定值时垂直横穿',aim,CROSSING)
        for miss in (False,True):
            params = dict(base,trigger_gap_m=8,speed_mps=1.5,center_hold_s=5)
            if miss:
                params.update(drop_after_stop_s=1,drop_s=.5)
            yield row(23,'05-02',params,'车头距横穿线达到指定值时横穿，在车道中心停留后继续',
                      aim,CROSSING,NEG if miss else BASIC)


def occlusion():
    # 对照配置供核验，不能作为冻结 P1 的启动覆盖参数。
    compare = dict(suggest_mps=.3,max_m=2,wait_s=5,apply_only_if_supported=True)
    aim = '安全停车空间、探行实驶含制动、剩余额度、停稳计时、三级锁定及协助请求'
    for state in ('无遮挡','遮挡车','无遮挡断流'):
        params = dict(comparison=compare,visibility=state,side='左',forklift_mps=1.,trigger_gap_m=8)
        if state=='无遮挡断流':
            params['outage_s'] = 5
        yield row(24,'06-01',params,'车头距冲突线达到设定值时横穿，断流组同时断流',aim,
                  WAREHOUSE,NEG if '断流' in state else BASIC)
    for side,limit in product(('左','右'),('无Traffic许可','停车空间不足','探行后叉车进入')):
        params = dict(comparison=compare,occlusion=side,restriction=limit,has_forklift=limit.startswith('探行'))
        if params['has_forklift']:
            params.update(probe_m=.5,forklift_mps=1.)
        yield row(24,'06-02',params,limit,aim,WAREHOUSE,NEG)
    for cap,delay in product((1,2),(2,6,None)):
        yield row(24,'06-03',dict(comparison=dict(compare,max_m=cap),occlusion='左',has_forklift=False,
                                  clear_delay_s=delay),
                  '到限确认停稳后延迟解除遮挡' if delay else '持续遮挡',aim,WAREHOUSE,EDGE)
    for event in ('暂停再恢复','重规划','同一事件重入','遮挡目标换号','丢失一帧观测'):
        yield row(24,'06-04',dict(comparison=compare,occlusion='左',has_forklift=False,probe_m=.5,event=event),
                  '探行实驶达到设定值后施加一次干预',aim,WAREHOUSE,NEG)


def junctions():
    base = dict(limit_mps=1.,slow_before_m=10,stop_line_before_m=2,borrow=False,overtake=False)
    aim = '减速位置、实际停稳、剩余停因、有效信号、路权和越线时刻'
    items = [('普通','行人占用'),('停车让行','叉车占用'),('主次道路','主路优先车占用'),('受控','红转绿')]
    for i,(kind,limit) in enumerate(items,1):
        for hold,blocked in product((1 if i==2 else 0,2,5),(False,True)):
            params = dict(base,junction=kind,forced_stop_s=hold)
            if i==3:
                params['ego_road'] = '次路'
            if blocked:
                params.update(restriction=limit,release_delay_s=3)
            trigger = '无附加限制'
            if blocked:
                trigger = ('强停届满' if hold else '停车线前确认停稳')+'后延迟解除，核实实际清空或有效信号'
            yield row(25,f'07-{i:02}',params,trigger,aim,CROSSING,EDGE if blocked else BASIC)
    for route,holds in [('普通路口接出口',[0,5]),('环路重入同一路口',[2,2])]:
        yield row(25,'07-05',dict(base,route=route,holds_s=holds),'连续访问，不附加限制',
                  aim+'、各次计时独立',CROSSING,NEG)


def rows():
    yield from following()
    yield from waiting()
    yield from passing()
    yield from merging()
    yield from crossing()
    yield from occlusion()
    yield from junctions()
