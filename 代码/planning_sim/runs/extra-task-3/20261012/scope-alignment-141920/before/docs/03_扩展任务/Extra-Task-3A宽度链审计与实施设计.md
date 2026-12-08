# Extra Task 3A 宽度链审计与实施设计

日期：2026-10-12（Asia/Shanghai）  
状态：**ET3A已启动；初步源码/地图审计和原生离线解析探针完成；设计门开放，ET3B未实施。**  
前置：[ET3需求](Extra-Task-3路段配置与物理道路需求与验收标准.md)、[范围基线](../01_总体与基线/Extra-Task-2至7阶段需求基线与决定记录.md)。用户已确认3.5m初始配置；原生接口/算法扩展仍待确认，其余推荐值与接口为提案，不能作为已确认契约或能力结论。

## 1 ET2交接与当前运行状态

ET2补充修订采用[最终报告](../../runs/extra-task-2/20261012/revision-105555/result.json)，状态为COMPLETED_WITH_DECLARED_SCOPE、pending为空；169项Python回归、37项安装态GP/UI检查、真实恢复/原生失败/取消及24次实际可见转换已按声明范围验收。显示P95为430.370ms。后续中文用语修改的[review](../../runs/extra-task-2/20261012/terminology-135243/review.json)与[安装态精确文本检查](../../runs/extra-task-2/20261012/terminology-135243/installed-result-final.json)均为PASS。新版30分钟长稳、完整健康/权威GP启动归属及S8原生障碍停车不由这些证据证明。

最近启动日志为`log/startup-20261012-135738/`，记录CARLA 0.9.16加载双流平坦承载面和epoch1启动；日志末尾在13:59附近。ET3A只读订阅在12秒窗口内未收到5项状态，CARLA getter连接127.0.0.1:2000超时；执行环境的只读进程/端口检查未见rviz2、route_planner和2000监听。结论仅为**当前执行环境不能联机回读**，不把旧日志当实时健康，也不将ET2完成状态撤销。本轮没有重启、停止、换图、摆车、任务或tick调用。

沙箱首次读取ROS依赖被拒，保留该失败说明；经正常权限流程执行后仍出现上述联机不可达。该限制与源码、ROS安装损坏分开记录。

## 2 Preflight与资产边界

- 唯一工程/Git根为`/home/leador/planning_sim`，HEAD为8b44c37；正式契约CONFIRMED。现有ET2源码、地图指针和文档整理均为未提交修改，本轮保持。
- 当前可读源码为`ws/src`，原始地图为`maps/imports/*/source.json`；构建/测试/运行入口沿用契约。不修改旧工程、vendor、系统依赖和用户布局，不提交/推送Git。
- 本轮新增审计证据复用已约定的`runs/extra-task-3/<日期>/`职责。证据根为[et3a-140156](../../runs/extra-task-3/20261012/et3a-140156/audit-summary.json)；文档修改前恢复点为其`before/`。
- 开始前记录全部可读源码文件指纹到`source-before.json`及已有工作树状态。约892GiB可用磁盘；完整GPU、物理道路资源预算和实体资产工具链本轮尚未验证。
- 目标为确定ET3新几何的真实消费链、兼容路径和物理可行性。非目标为直接铺开全图、外层补窄路算法、提前绕障或引入新后台进程。

## 3 旧字段与原生消息链

| 环节 | 实际实现 | ET3差异与结论 |
| --- | --- | --- |
| 原图 | `roadwidth/leftlanenum/rightlanenum/lanewidth` | 不将旧车道线数量静默解释成新可用空间数量 |
| 地图服务 | `route_map_server/src/map_parser.cpp`的setNormalEdge分别读roadwidth、左右数量和唯一lanewidth | roadwidth位于Edge，不在NavLimit内；没有左右独立宽度 |
| 消息 | `sta_common_msgs/msg/NavLimit.msg`使用uint8数量，共用float64 lanewidth；注释为车道线数量/线间距 | 不足以表达ET3独立宽度和固定基础带；uint8旧范围需要明确校验 |
| 全局规划 | `route_planner.cpp`的getEdge，反向边交换数量，翻转点序 | 原生只交换一次的边界应保留；新左右宽度也必须在此处随侧交换 |
| 路径输出 | getPlanCurves把edge.limit复制到curve.limit | 新字段需确保普通边、切分边、连接曲线均传播；连接曲线策略仍待review |
| move_base | 获取ctx.c_limit，发布`/nav/current_limit`，复制到PlanningInput.nav_limit；当前曲线也随消息传递 | 真实消费入口在move_base到LocalPlanner链；不能只改RViz/地图服务，也不能假定decider服务是此链的必要转发者 |
| 局部规划 | setLimit/setGlobalLimit取fabs(lanewidth)，checkoffsetplan及offsetPlan采用同一宽度和数量 | 旧允许边界为L=(N_L+0.5)w、R=-(N_R+0.5)w，总宽=(N_L+N_R+1)w；与ET3的±(0.25+Nw)不一致 |
| 偏移采样 | offsetPlan以单一lane_width作为索引/偏移步长，多处分支按左右数量枚举 | 只修改边界两行不够；不支持左右独立步长，不能宣称改显示即支持非对称空间 |
| 窄路规划 | 已读Dijkstra建图/加边和相关宽度引用 | 本轮未建立按真实车宽排除窄边、替代路线的原生证据；记为缺口/待验证，不能用外层拓扑修改补偿 |

非对称示例：左1×3m、右2×2.5m，ET3边界应为左3.25m、右5.25m，总宽8.5m；反向是左5.25m、右3.25m。业务中心线始终不移动。单一lanewidth不能同时编码两侧值，取平均会损失几何契约。

## 4 两图实际字段与迁移风险

| 地图bundle | 普通边 | 直线/Bezier | 左右数量均零 | 共用宽度 | 端点偏差>0.05m |
| --- | ---: | --- | ---: | --- | ---: |
| 双流9bfbf4c452630d0f | 212 | 139/73 | 212 | 211条1m、1条3m | 5 |
| 原图d6ec26c8798204ae | 111 | 67/44 | 111 | 全部1m | 0 |

两图source/effective字节相同，普通边roadwidth全为0。按新公式原样继承数量会使323条边全部仅0.5m，低于已记录自车宽2.163450002670288m。若保持旧局部走廊总宽，则322条仍只有1m，也不足车宽；这不说明过去平坦背景场景无法跑车，因为过去的背景地面没有按这些边界生成道路。

**2026-10-12用户已明确选择推荐的ET3初始配置：左右各1个可用空间带、每侧单带宽1.5m，总宽3.5m。** 后续生成候选并展示后按事务应用；来源标记为用户批准的ET3全图缺省，旧值仍显示为legacy source。此操作是新几何配置，不伪称忠实继承旧道路宽度；不改原图字节、不自动加宽用户后来明确配置的窄边。3.5m只解决初始直线横向空间，不能证明急弯、路口和车辆扫掠满足要求。此选择不构成原生接口/算法扩展授权；用户对该项询问是否意味着修改源码，正在澄清。

可选路径为保持旧走廊宽度并显式列出322条窄边，由用户逐边配置；维护成本和首次可运行成本较高。旧v1运行不自动迁移或使用ET3公式，旧场景继续按其原版本读取。

## 5 推荐的版本/接口方案（待确认）

推荐一次明确授权“原生几何表达及消费扩展”，保持既有算法行为可辨认：

1. 使用一个带版本的道路几何结构，字段为version、base_width_m、left_count/right_count、left_width_m/right_width_m；version1固定base_width_m=0.5m。两侧边界/总宽为派生读数，不持久化成第二真相源。零数量有效，活动侧宽度有限且正；数量范围与消息具体类型在接口review时固定。
2. 为NavLimit加入上述显式结构。缺省版本0走旧逻辑；ET3有效图必须显式携带新版本。旧数量/共用宽度保持历史字段含义，不用“平均宽度”向旧消费者降级，不允许新有效图被只懂旧字段的安装版本消费。
3. 地图服务、RoutePlanner:getEdge/getPlanCurves、move_base的真实消息消费路径、LocalPathPlanner各宽度边界/偏移分支共同适配。原生getEdge交换新左右数量和宽度，外层不再交换。旧版模式与扩展模式分别留版本和对照证据；不以新行为覆盖原能力结论。
4. 不足真实车宽的边在原生路径可行性层拒绝；不在MapSwitchSupervisor或tracker改拓扑/权重。是否搜索替代路线、以及几何/弯道扫掠的可行性判定需另列原生测试和细化设计，不在本次审计阶段声称完成。
5. 配置sidecar按source SHA256和稳定edge ID登记；候选仅在ET1协调器提交后生效。effective JSON为确定性编译产物，显式包含版本/新几何。source/config/effective/world SHA256和生成器版本/参数共同组成bundle身份；现有以source前16位定位bundle的方式需升级，避免同图改宽被判为无需换图。
6. 场景保存关联完整bundle身份；旧场景只在可证明同一有效几何时兼容恢复，否则明确要求原版本或重新确认，不能把旧坐标自动套到新道路。新manifest/场景关联字段、诊断就绪回读的具体改动在接口review后固定。

范围预计涉及消息包、route_map_server、route_planner、move_base、local_path_planner、carla_sim_adapter和RViz面板；嵌套消息依赖包须重建。该方案改变公共接口、有效地图持久化格式和原生几何行为，属于契约重大变化。当前“开始ET3”授权本阶段审计；既有ET3需求明确要求接口/算法扩展单独确认，本轮尚未实施这些变更。

## 6 物理道路映射与厚度可行性

保留LineString直线和MultiPoint原生任意阶Bezier语义，Bezier采样遵循地图服务GeoBezier::innerCom(0.05)；探针后的曲率/拟合偏差另固定。避免原始端点吸附；双流现有5个容忍偏差是显式派生连接区。相同节点对只是共享道路候选，必须再核对方向、完整中心线及转换后配置才可共用。两图本轮没有相同节点对的多边组；不代表全图没有交叉/重合/自交，空间几何审计尚待开展。

物理道路ID独立于导航有向边ID，映射记录physical_road_id、edge_id、方向变换和derived connection范围。反向重合边不得叠层，配置冲突阻止候选提交。OpenDRIVE技术车道只用于生成承载和标线，不能把其通行方向施加到业务规则。

[CARLA 0.9.16官方说明](https://carla.readthedocs.io/en/0.9.16/adv_opendrive/)确认可直接生成道路网格，路口加宽和平滑可能改变几何。[Python API](https://carla.readthedocs.io/en/0.9.16/python_api/#carla.OpendriveGenerationParameters)的wall_height是边界墙高度，不能当作路板厚度。

进一步读0.9.16官方实现：[MeshFactory.cpp](https://github.com/carla-simulator/carla/blob/0.9.16/LibCarla/source/carla/road/MeshFactory.cpp)的Generate(lane,s_start,s_end)从两侧表面顶点构建triangle strip，没有向下挤出/封底；[OpenDriveGenerator.cpp](https://github.com/carla-simulator/carla/blob/0.9.16/Unreal/CarlaUE4/Plugins/Carla/Source/Carla/OpenDrive/OpenDriveGenerator.cpp)用该网格建立QueryAndPhysics碰撞。**对已读普通车道生成路径，可推断标准模式为可碰撞表面，不能满足已确认的有厚度实体定义。** 此为官方源码分析，不是本机碰撞测量；不能以升高elevation或打开边界墙代替实体厚度。

因此保留严格厚度需求，物理设计门尚未通过。下一步需核对现有二进制/可用资产能否形成不加宽的封闭路板；如确需定制Unreal/CARLA资产或构建插件，先给具体工具链、修改/部署面、资源、回退与验收方案，再确认。当前不安装引擎、不改vendor、不默认引入服务，也不承诺现有二进制一定能完成全目标。

另有验收风险：runtime现有_on_collision会把OpenDriveMap中other_actor.id==0的碰撞统称carrier mesh并忽略。新道路跨接缝/边界验收必须分析原始冲量、位置、轮胎和异常运动，不能仅统计非忽略碰撞为0；需要调整分类时列入物理设计并独立验证。

## 7 本轮探针与证据边界

[parse-probe.json](../../runs/extra-task-3/20261012/et3a-140156/parse-probe.json)为PASS_OFFLINE_PARSER_ONLY。脚本只构造carla.Map并读取generate_waypoints，没有Client、world load、tick或actor。三个30m直线候选分别是：

- 左3.25m/右5.25m，原生解析左右宽度与坐标正确；
- 反向参考线并交换侧宽，原生解析获得相同世界占地；
- 两侧0.25m基础带，原生解析成功，但对当前车不可通行。

每条技术车道30个waypoint，共180个点；验证每点lane_width和横向坐标，容差分别1e-6m、1e-5m。CARLA返回的Y遵循Unreal反射，现有坐标真相源继续复用。最小XML未提供geoReference，CARLA报告使用默认值；探针仅检验局部坐标几何，不证明地理定位，正式生成需复用既有元数据。

该结果证明独立左右宽度可被原生解析，**不证明网格、标线实际可见、厚度、轮胎承载、急弯、Bezier、连接缝、路口、回滚或规划消费链已通过。** [current-readback.json](../../runs/extra-task-3/20261012/et3a-140156/current-readback.json)的FAILED_READBACK保留，不用离线PASS替代。

复现工作目录为工程根；`python3 runs/extra-task-3/20261012/et3a-140156/audit.py`及`PYTHONDONTWRITEBYTECODE=1 venv/bin/python runs/extra-task-3/20261012/et3a-140156/parse_probe.py`分别为地图审计和离线原生解析入口，预计各1秒内。复现时应复制脚本到新的证据目录再运行，避免覆盖本轮结果。成功标志分别为AUDIT_COMPLETE_DESIGN_GATE_OPEN和PASS_OFFLINE_PARSER_ONLY；失败检查该目录JSON及原生报错。

## 8 设计门与后续验收

| 要求 | 本轮证据/状态 | 下一步 |
| --- | --- | --- |
| G01/G02/P03/W05 | 源码链、两图字段及非对称/反向解析已审计；原生消费差异成立；3.5m初始化规则已确认 | 确认原生源码扩展范围，固定接口并review |
| P01/P02/T01–T03 | 原图hash保持；复用协调器的版本事务设计为提案 | 细化manifest/消息/恢复身份和失败回读；旧epoch/错误版本拒绝 |
| W02/W03/G05 | 两图几何类型、节点对候选与端点偏差列出 | 全空间交叉/自交、Bezier曲率和共享道路审计；不漏边 |
| W01/W04/W06/T3-04 | 普通网格不能据源码认作厚度实体；物理探针未运行 | 先完成实体生成工具链可行性门，再实测承载 |
| T3-01/T3-02 | 当前表达缺口和全图缺省风险明确 | 原生非对称消费/反向一次交换、窄路/替代路线/非法输入测试 |
| T3-05/T3-06/T3-07 | 现有ET1/ET2作为回归基础，不自动外推 | 新版事务、原图保护/恢复、两图往返及晚订阅/clock回归 |

ET3A仍需真实原生宽度链探针、全图几何审计、实体厚度能力/资源核验和参数固定。建议中心线/非路口宽度≤0.05m仍是原需求建议值；厚度、余量、曲率、网格预算和超时未由本轮批准。设计未通过不进入ET3B全图实施，不以改变需求/验收或外层补能力宣告完成。
