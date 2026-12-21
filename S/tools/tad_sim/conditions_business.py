"""Q23–Q27 的离线测试条件。只描述应构造和应观测的内容，不写入运行或判定结果。"""
from copy import deepcopy
from itertools import product

from condition_index import BASIC, EDGE, NEG as ERROR, condition


SIDES = ('左', '右')
STRAIGHT = dict(road_length_m=100, road_width_m=6, speed_limit_mps=1.5)


def _group(q, zone, base, evidence):
    def emit(n, types, trigger, check, **params):
        return condition(f'Q{q}.{n}', f'S{q-18:02}-{n:02}', types, zone, deepcopy(dict(base, **params)),
                         trigger, evidence + '。' + check, refs=[f'Q{q}'])
    return emit


def _traffic():
    # A、B 是区域引用。原文中的数值编号和时间戳须从实际冻结的场景与发送帧取得。
    for entry in ('1', '2'):
        base = dict(lane_width_m=3, speed_limit_mps=1.5, area='A', area_length_m=30,
                    entry=entry, stop_point='A'+entry, stop_offset_m=10, position='后轴中心',
                    fixed_injection=False, mode='once', topic='/ui/traffic_state',
                    wire_field='point.x=区域编号', reply_topic='/ui/traffic_state/reply')
        emit = _group(23, '交通管制区', base,
                      '请求、车辆、区域、入口、访问、版本及唯一停车点，实际许可原文、收发顺序与帧、P1 推定区域和应答，'
                      '逐项等待解除、实测停稳、起步与越线。回显仅证明编号匹配')
        for when, delay, mode in [('入区', 0, 'once'), ('入区', 2, 'once'), ('确认停稳', 5, 'once'),
                                  ('人工放行', None, 'once'), ('始终不放行', None, 'none')]:
            yield emit(1, BASIC, when, '无许可保持停车，有效许可仅解除本区域限制',
                       event=when, delay_s=delay, mode=mode)
        for before in (2, 0.1):
            yield emit(2, EDGE, '到达入口前发送', '核对收发位置，提前许可无效', before_entry_m=before)
        for delay in (50, 1000):
            yield emit(2, EDGE, '入区后发送', '核对原始收发时刻、实际步号和位置', after_entry_ms=delay)
        for mode, stop in [('periodic', '设定停止条件'), ('count', '发满次数'), ('reply', '对应应答')]:
            yield emit(3, BASIC, '到区触发一次，按发送方式持续至'+stop, '分别核对触发次数和逐次发送、停止依据',
                       mode=mode, stop_condition=stop, interval_ms=100, send_count=3 if mode == 'count' else None)
        for match in ('无匹配点', '多个候选无法唯一匹配'):
            yield emit(4, [EDGE, ERROR], match, '阻断并报告停车点匹配失败原因',
                       stop_match=match, stop_point=None, stop_offset_m=None)
        for distance in (1.5, 1.6):
            yield emit(4, [EDGE, ERROR], '停车点移至区内靠近区界，车辆在区外时发许可',
                       '回调实际距离平方与 P1 小于 2.5 m² 分支，区外许可无效',
                       stop_offset_m=None, stop_location='区界内侧', vehicle_location='区外',
                       distance_m=distance, squared_distance_m2=round(distance**2, 2), p1_threshold_m2=2.5)
        for visits, permits in [
            (['A'], ['错区B', '本次A']),
            (['A', 'B'], ['本次A', '沿用A']),
            (['A', 'B', 'A'], ['本次A', '本次B', '不发新许可']),
            (['A', 'B', 'A'], ['本次A', '本次B', '重发首次A原文']),
            (['A', 'B', 'A'], ['本次A', '本次B', '新访问A']),
        ]:
            yield emit(5, ERROR, '同次运行连续访问，离区经相邻 B 和环路返回' if len(visits) == 3 else '按访问顺序核验许可',
                       '离区失效，错区和旧访问无效，重放保留原时间戳。分列接口无法表达的校验',
                       visits=visits, permit_sequence=permits)
        for cause in ('行人', '导航暂停', '外部停障', '地图等待'):
            yield emit(6, BASIC, '其他停因仍在时发一次本次有效许可，再解除该停因',
                       '本区域等待先解除，仍有停因不得起步。核对凭有效许可恢复的时刻',
                       other_stop=cause, resend=False)
        for field, fault in [('vehicle', '错车'), ('request', '错误请求'), ('expires_ms', '过期'),
                             ('map_version', '旧地图版本'), ('business_version', '旧业务配置版本')]:
            yield emit(7, ERROR, '注入'+fault,
                       '保留 S 附注与实际线上原文，不能用附注代替 P1 校验', invalid_field=field, fault=fault)
        up = dict(topic='/up_control', point_x_code=1)
        wrong = dict(topic=base['topic'], zone='B')
        for sequence in ([up], [up, wrong], [wrong, up],
                         [dict(topic=base['topic'], zone='A'), dict(topic='/up_control', point_x_code=0)]):
            yield emit(8, ERROR, '按序施加全局与区域信号', '两路回调实际先后、共享标志、停车点检查和独立停因',
                       topic=None, wire_field=None, messages=sequence)


# 用整数毫米构造等号两侧，避免浮点加减把等号分到下一档。
DOCK_BANDS = ((50, 0), (350, 0.1), (500, 0.3), (1000, 0.5))


def _dock_value(mm):
    limit = next((v for upper, v in DOCK_BANDS if mm <= upper), None)
    return dict(clearance_m=mm/1000, expected_dock_limit_mps=limit, require_stop=limit == 0)


def _dock():
    base = dict(STRAIGHT, initial_speed_mps=0, dock_length_m=30, measurement='整车外轮廓至指定月台边缘最小净距')
    emit = _group(24, '月台作业区', base,
                  '月台身份、测距来源及时间、方向、最近车体部位、净距、限速档、规划目标速度和实速。'
                  '零速档分别检查明确停车请求与实测停稳，离开仅解除月台限制')
    for tag, area in [('A', None), (None, 'A'), ('A', 'A'), ('A', 'B'), (None, None)]:
        yield emit(1, [BASIC, ERROR], '进入标识对照路段', '分别记录道路标签、区域命中及实际场景',
                   road_tag=tag, area_id=area)
    for (boundary, _), offset in product(DOCK_BANDS, (-1, 0, 1)):
        yield emit(2, EDGE, '精确距离输入', '保留接收原值与分支输出，等号取严格档，分支输出不代替实速',
                   measurement='精确输入', threshold_mm=boundary, offset_mm=offset, **_dock_value(boundary+offset))
    for side, mm in product(SIDES, (40, 200, 400, 750, 1200)):
        yield emit(3, BASIC, '按指定净距平行通过', '按实际姿态复算轮廓净距和实车运动', side=side, **_dock_value(mm))
    for side, profile in product(SIDES, ('逐渐靠近', '逐渐远离', '先靠近再远离')):
        yield emit(4, EDGE, '动态净距跨档', '几何闭环中的提前减速、跨档与解除时刻', side=side, profile=profile)
    for side, direction in product(SIDES, ('全方向', '仅左侧', '仅右侧')):
        yield emit(5, BASIC, '按测距方向通过指定侧月台', '对照几何闭环与方向过滤，分列 S 适配与算法判断',
                   side=side, direction=direction)
    for fault in ('初始缺测', '运行中断流', '数据过期', '异常负值'):
        yield emit(6, ERROR, fault, '异常输入单列，不能用远距档替代', distance_fault=fault)
    for other in ('道路限速', '天气限速', '行人横穿', 'Traffic 未放行'):
        yield emit(7, BASIC, '月台限制与另一限制叠加后分别解除', '逐项检查限制生效与解除', other_constraint=other)


def _obs_check():
    base = dict(STRAIGHT, active_region_length_m=30)
    emit = _group(25, '厂房及仓库区', base,
                  '主车生效区域、目标检测轮廓、对象、净距、占用时间、动作和解除倒计时。'
                  '其他停因和基础碰撞防护持续独立，不以基础避碰或旧交叉检查代替规则命中')
    for phase in ('区外', '入区', '区内', '离区', '重复进入'):
        yield emit(1, BASIC, phase, '侧方行人未侵入轨迹时的独立规则状态', phase=phase, target='行人',
                   placement='侧方', invades_path=False)
    for (shape, extent), inside in product([('前', 10), ('后', 3), ('左', 3), ('右', 3),
                                            ('自定义多边形', None)], (True, False)):
        yield emit(2, BASIC, '主车已入区，按检测范围布置目标', '核实目标在检测轮廓内外',
                   shape=shape, extent_m=extent, inside_detection=inside)
    for side, target, included in product(SIDES, ('行人', '叉车', '普通车辆'), (True, False)):
        yield emit(3, [BASIC, ERROR], '侧方目标进入检测范围', '排除类别只影响本规则',
                   side=side, target=target, included=included)
    for side, distance in product(SIDES, (2.95, 3, 3.05)):
        yield emit(4, EDGE, '侧方目标到达指定净距', '记录实测净距及等号处的判定',
                   side=side, clearance_m=distance, extent_m=3)
    for action, phase in product(('限速', '停车', '禁止绕障'), ('触发', '解除')):
        yield emit(5, BASIC, '检测到目标后核对'+phase, '检查触发和解除前后的独立限制',
                   action=action, phase=phase, rule_limit_mps=0.5 if action == '限速' else None,
                   require_bypass_space=action == '禁止绕障')
    for duration, delay in product((0.5, 2, 5), (0, 2)):
        yield emit(6, EDGE, '连续占用后离开，目标重新进入', '立即解除或连续安全满时长后解除，再入重新计时',
                   occupancy_s=duration, safe_hold_s=delay, reset_on_reentry=True)
    for fault in ('短暂漏检', '持续断流', '目标编号变化', '必需规则加载失败'):
        yield emit(7, ERROR, fault, '漏检不能直接判安全，必需规则不可用时报告并阻断依赖通行', fault=fault)
    for other in ('Traffic 未放行', '外部停障', '月台限速', '目标实际横穿'):
        yield emit(8, ERROR, '激活规则并叠加其他限制或风险', '离区或满足解除条件仅撤销本规则', overlap=other)


def _blockage():
    base = dict(road_width_m=6, speed_limit_mps=1.5, route_a_m=100, route_b_m=140, route_c_m=180,
                endpoints='共用起终点', block_location='分岔口之后', persistent_after_s=10,
                timer_start=['实际停稳', '确认无法合法局部通行'], timer_clock='仿真时间，冻结不累计',
                reachability_from='实际停车位置', require_legal_entry=True)
    emit = _group(26, '多路线区域', base,
                  '封路集合、原因、地图、位置、范围与登记操作，加载的 obs_time、执行频率、分支次数和仿真时刻。'
                  '候选须核实从实际停车位置合法可达，记录原路线和候选、剩余距离、可用耗时估计及授权依据')
    for obstacle, bypass in product(('可移动货箱', '故障车辆', '施工围挡'), (True, False)):
        yield emit(1, BASIC, '障碍出现后核实能否合法局部绕行并回归', '可绕自主处理，不可绕停车等待',
                   obstacle=obstacle, local_bypass=bypass)
    for delay in (5000, 9950, 10000, 10050, None):
        yield emit(2, EDGE, '两项均满足后计时，按延时清障或保持阻塞',
                   '同一步内实际移除、观测更新和登记的顺序。登记前清障须复核，登记后不自动解封',
                   clear_after_ms=delay, keep_blocked=delay is None)
    for b, c in [('可用', '阻塞'), ('阻塞', '可用'), ('可用', '可用'), ('阻塞', '阻塞'), ('禁止', '禁止')]:
        yield emit(3, [BASIC, ERROR], '原路持续阻塞后搜索备选', '无合法可达候选时保持等待或报告失败',
                   route_b=b, route_c=c)
    for reply, recheck in [('暂不处理', None), ('拒绝', None), ('同意', True), ('同意', False), ('始终不操作', None)]:
        yield emit(4, BASIC, '产生待授权候选后按条件处置', '暂缓保留申请，拒绝放弃候选。仅本次同意、候选复核、'
                   'LD 与 LP 就绪和执行条件均满足才可提交一次', user_reply=reply, recheck=recheck)
    for change in ('任务阶段', '原路线', '基础地图', '业务配置', '请求编号', '候选摘要', '授权过期', '重复授权'):
        yield emit(5, ERROR, '候选申请后改变授权条件或重发', '保留原申请和当前身份，无效授权不能提交，重复不能再次提交',
                   invalidation=change)
    for change in ('取消任务', '完成任务', '重新发车', '更换任务', '长时间等待', '关机重启'):
        yield emit(6, [BASIC, ERROR], '同一用例内先登记封路，再改变任务或系统状态',
                   '初次规划与重规划均避开生效封路。仅关机清除本次开机记录，保留历史回放',
                   transition=change, keep_closure=change != '关机重启', keep_history=True)
    for state in ('障碍已移除', '障碍仍在', '出现行人', '其他封路仍有效', '原路恢复后旧授权到达'):
        yield emit(7, [BASIC, ERROR], '登记后仅人工解除选中记录', '复核实时风险、其他封路与停因。'
                   '原路恢复并完成必要解封后撤销申请，拒绝迟到授权，不代替 Traffic 放行', situation=state)
    for reason in ('仿真暂停', '导航暂停', 'Traffic 等待', '前车正常排队'):
        yield emit(8, EDGE, reason, '分别核对仿真时钟、独立停因与阻塞条件，静止时长不能代替阻塞判定',
                   wait_reason=reason, freeze_clock=reason == '仿真暂停')
    for fault in ('备选搜索失败', '候选提交失败', '多模块重复上报', '恢复预算耗尽'):
        yield emit(9, ERROR, fault, '失败原因、登记去重、重试预算与恢复结果', fault=fault)


def _recovery():
    base = dict(STRAIGHT, switch_region_length_m=30, localization_sources=['室外', '室内'],
                max_stopped_abs_speed_mps=0.05, stopped_hold_s=1)
    emit = _group(27, '特殊测试区', base,
                  '分列模拟输入、算法回执和仿真车体实测。首错时刻、来源、级别、原因、实际加载门限、保护请求、执行与实测停车过程，'
                  '任务、队列、控制权、人工操作、独立锁定及其他停因。需停车时停稳未知不得恢复，'
                  '恢复运动前核对当前任务、定位、路线、有效新轨迹与执行权限及实际运动')
    modes = ('停车切换', '行驶中切换')
    switch = ('加载的 need_locate_stop、访问、目标与当前模式、请求、回执和新定位质量与连续性。'
              '停车切换先实测停稳，单次放行不能证明成功')
    for edge, mode in product(('入区', '离区'), modes):
        yield emit(1, BASIC, edge+'定位切换', switch, edge=edge, mode=mode,
                   target_source='室内' if edge == '入区' else '室外')
    for correct in (True, False):
        yield emit(1, BASIC, '区内起步', switch, edge='区内起步', correct_initial_mode=correct, target_source='室内')
    for mode, failure in product(modes, ('失败', '超时', '位置跳变', '质量不足', '迟到回执', '错误访问回执')):
        yield emit(2, ERROR, '切换中注入异常', switch+'，故障进入异常处理，拒绝旧回执', mode=mode, failure=failure)
    for transition in ('橙区退出', '红区退出', '红退橙', '红退黄', '停车前目标离开', '解除期间再次侵入'):
        yield emit(3, [BASIC, ERROR], transition, '一级保护等待，红区须完成本次停车，退至橙仍停，'
                   '退至黄且复核通过后限速起步，重入立即中止恢复', transition=transition)
    for fault, duration in product(('感知缺帧', '局部规划求解失败'), (0.1, 0.5, 1, 2)):
        yield emit(4, EDGE, '注入短时异常后恢复输入', '按加载门限定级，二级预算内降级或停车重试，耗尽升级',
                   fault=fault, duration_s=duration)
    serious = '三级须停稳、排除故障、重建上下文、用户确认后重验执行条件，服务上线本身不允许起步'
    for stream, manual in product(('定位', '感知', '控制反馈'), (False, True)):
        yield emit(5, [EDGE, ERROR], '断流并按指定条件恢复输入', '区分输入恢复、故障定级和运动恢复。'+serious,
                   stream=stream, duration_s=None if manual else 5, until_manual=manual)
    for module, restart in product(('GP', 'LP', 'C'), (True, False)):
        yield emit(6, ERROR, '模块异常退出后重启或持续离线', serious, module=module, restart=restart)
    for moved, choice in product((False, True), ('继续执行', '保持暂停', '取消任务')):
        yield emit(7, [BASIC, ERROR], '接管后切回自动，等待本次选择', '任务及队列保持暂停，须本次确认，移位后重新定位',
                   displaced=moved, choice=choice, require_current_confirmation=True)
    for event, action in product(('实体急停', '碰撞', '失控', '独立紧急制动锁定'), ('普通继续', '人工复位')):
        yield emit(8, ERROR, '模拟紧急事件后尝试恢复', '四级锁定任务及队列，普通继续无效，人工复位后仍须重评任务',
                   simulated_event=event, action=action)
    for invalid in ('未停稳', '故障未解除', '旧轨迹', '旧执行权限', '旧确认回执', '任务已变化'):
        yield emit(9, ERROR, '不满足恢复前提时请求恢复', '拒绝非法恢复，保留未满足条件及实际运动帧', invalid=invalid)
    for first, second in [('定位丢失', '暂停'), ('规划超时', '红区'), ('控制失联', '急停'), ('故障锁定', '切换任务')]:
        yield emit(10, ERROR, '叠加两种异常或操作', '逐项核对保护与恢复权限，任务切换不得绕过独立锁定',
                   first=first, second=second)


def rows():
    for generate in (_traffic, _dock, _obs_check, _blockage, _recovery):
        yield from generate()
