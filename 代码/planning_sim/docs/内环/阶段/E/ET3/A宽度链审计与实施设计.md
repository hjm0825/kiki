# Extra Task 3A 宽度链审计与实施设计

日期：2026-10-12（Asia/Shanghai）  
状态：**ET3A继续配置事务/实体道路设计；用户确认复用原生左右数量、共用宽度与原公式，撤回原生消息/算法扩展；ET3B未实施。**  
前置：[ET3需求](路段配置与物理道路需求与验收标准.md)、[范围基线](../Extra-Task-1至7阶段需求基线与决定记录.md)。用户最新明确撤回左右独立宽度、固定0.5m基础带及对应源码扩展提案。初始左右各1、共用宽度1.5m按原公式为4.5m；该确认是配置参数，不是物理承载/算法能力验收。旧提案和修改前文档保留在runs/extra-task-3/20261012/scope-alignment-141920/before/。

## 1 ET2交接与当前运行状态

ET2补充修订采用[最终报告](../../../../../runs/extra-task-2/20261012/revision-105555/result.json)，状态为COMPLETED_WITH_DECLARED_SCOPE、pending为空；169项Python回归、37项安装态GP/UI检查、真实恢复/原生失败/取消及24次实际可见转换已按声明范围验收。显示P95为430.370ms。后续中文用语修改的[review](../../../../../runs/extra-task-2/20261012/terminology-135243/review.json)与[安装态精确文本检查](../../../../../runs/extra-task-2/20261012/terminology-135243/installed-result-final.json)均为PASS。新版30分钟长稳、完整健康/权威GP启动归属及S8原生障碍停车不由这些证据证明。

最近启动日志为`log/startup-20261012-135738/`，记录CARLA 0.9.16加载双流平坦承载面和epoch1启动；日志末尾在13:59附近。ET3A只读订阅在12秒窗口内未收到5项状态，CARLA getter连接127.0.0.1:2000超时；执行环境的只读进程/端口检查未见rviz2、route_planner和2000监听。结论仅为**当前执行环境不能联机回读**，不把旧日志当实时健康，也不将ET2完成状态撤销。本轮没有重启、停止、换图、摆车、任务或tick调用。

沙箱首次读取ROS依赖被拒，保留该失败说明；经正常权限流程执行后仍出现上述联机不可达。该限制与源码、ROS安装损坏分开记录。

## 2 Preflight与资产边界

- 唯一工程/Git根为`/home/leador/planning_sim`，HEAD为8b44c37；正式契约CONFIRMED。现有ET2源码、地图指针和文档整理均为未提交修改，本轮保持。
- 当前可读源码为`ws/src`，原始地图为`maps/imports/*/source.json`；构建/测试/运行入口沿用契约。不修改旧工程、vendor、系统依赖和用户布局，不提交/推送Git。
- 本轮新增审计证据复用已约定的`runs/extra-task-3/<日期>/`职责。证据根为[et3a-140156](../../../../../runs/extra-task-3/20261012/et3a-140156/audit-summary.json)；文档修改前恢复点为其`before/`。
- 开始前记录全部可读源码文件指纹到`source-before.json`及已有工作树状态。约892GiB可用磁盘；完整GPU、物理道路资源预算和实体资产工具链本轮尚未验证。
- 目标为确定ET3新几何的真实消费链、兼容路径和物理可行性。非目标为直接铺开全图、外层补窄路算法、提前绕障或引入新后台进程。

## 3 当前确认的原字段与原生消息链

| 环节 | 实际实现 | 当前ET3处理 |
| --- | --- | --- |
| 原图/地图服务 | setNormalEdge读取leftlanenum/rightlanenum/lanewidth，roadwidth独立位于Edge | 编辑派生图中的这三个原字段，原始图字节保留；roadwidth不替代原计算 |
| NavLimit | 两个uint8数量和一个共用float64 lanewidth | 数量可不同，共用宽度一致；不新增消息或左右独立宽度 |
| 全局规划 | getEdge反向交换数量并翻转点序；getPlanCurves复制edge.limit至curve.limit | 原代码保持，仿真对规划输出不重复交换 |
| move_base | 读取ctx.c_limit，发布/nav/current_limit，并复制到PlanningInput.nav_limit | 复用真实传递链，验收时逐层回读 |
| 局部规划 | setLimit/setGlobalLimit读取左右数量和fabs(lanewidth)；边界/采样使用共用宽度 | 保持原业务源码，RViz与CARLA按同一原公式生成 |
| 窄路及其他业务行为 | 本轮未建立窄路拒绝/替代路线的联机能力证据 | 观察原算法实际结果，外层不补拒绝、改道、速度或偏移决策 |

当前唯一几何规则：左侧距离L=(N_L+0.5)w，右侧距离R=(N_R+0.5)w，总宽W=(N_L+N_R+1)w。N_L/N_R按照业务边startid→endid定义，w为共用lanewidth；候选编辑要求w有限且正，数量为0–255整数。两侧零数量时W=w。左右数量不同即可形成非对称道路空间，业务中心线不移动。

例如N_L=2、N_R=1、w=1.5m，左侧3.75m、右侧2.25m，总宽6m；反向原生数量交换后两侧距离交换，w保持1.5m。此规则来自原源码，不新增基础带宽度字段或ET3算法模式。

此前审计正确识别了“数量分别传递、宽度共用”的事实，但把旧需求差异写作待扩展能力。用户现已澄清需求，左右数量不等的已有实现直接复用，不再将独立宽度消费列为ET3缺口。

## 4 两图实际字段与迁移风险

| 地图bundle | 普通边 | 直线/Bezier | 左右数量均零 | 共用宽度 | 端点偏差>0.05m |
| --- | ---: | --- | ---: | --- | ---: |
| 双流9bfbf4c452630d0f | 212 | 139/73 | 212 | 211条1m、1条3m | 5 |
| 原图d6ec26c8798204ae | 111 | 67/44 | 111 | 全部1m | 0 |

两图source/effective字节相同，普通边roadwidth全为0。按原公式，322条边总宽1m，1条为3m；与已记录自车宽2.163450002670288m比较，322条存在窄路几何风险。旧平坦承载面没有按这些边界生成窄道路，不能以旧运行结果证明窄路可通行。

初始候选沿用用户已选参数N_L=N_R=1、w=1.5m；本次用户改用原公式后，两侧各2.25m、总宽4.5m。先前3.5m是撤回公式的派生结论，已不生效。来源标记为用户批准的ET3初始配置，展示原值与候选，提交前不改变活动图；不伪称继承原宽度，不自动加宽用户后续明确配置的窄边。4.5m不能单独证明急弯、路口和车体扫掠安全。

## 5 当前实施边界与配置事务设计

2026-10-12用户明确要求共用宽度、代码原始公式和现有算法行为，原生消息/地图解析/全局与局部规划的扩展提案已撤回，不再待确认或安排实施。此次需求重大调整已由用户最新明确指令确认，取代旧基线D02/D05及先前扩展提案；具体决定见基线D24。

1. RViz只配置leftlanenum、rightlanenum、lanewidth，显示按原公式派生的两侧距离和总宽。无需新RoadGeometry/NavLimit字段，也无需新算法模式。
2. 配置按source SHA256和稳定edge ID登记；原始JSON字节保持，有效图写入三个既有字段。算法继续正常解析和复制原NavLimit，仿真侧不改拓扑、权重或规划输出。
3. RViz候选预览、数据面消费与CARLA道路必须来自同一有效配置。配置身份、effective/world hash、原图保护及同图改宽的事务提交/回滚仍需设计；这是仿真配置应用工作，不是原生算法功能扩展。
4. 复用唯一MapSwitchSupervisor、SceneManager与runtime职责，不新增并行控制面。保存场景须关联有效配置/world，错误配置恢复明确拒绝；持久化兼容细节继续走设计门。
5. 若现有算法允许越界、窄路通行或其他结果不满足场景目标，记录输入/输出/真值与缺口；本阶段不修改业务源码，也不在tracker或仿真中补业务判断。现有故障安全制动保留并独立归因。

后续可修改范围集中在仿真配置、RViz编辑与物理道路生成及必要事务接入；实体资产/新依赖/持久化接口仍须细化方案，不能将用户本次澄清视为系统安装或外部部署授权。

## 6 物理道路映射与标准路面可行性

保留LineString直线和MultiPoint原生任意阶Bezier语义，Bezier采样遵循地图服务GeoBezier::innerCom(0.05)；探针后的曲率/拟合偏差另固定。避免原始端点吸附；双流现有5个容忍偏差是显式派生连接区。相同节点对只是共享道路候选，必须再核对方向、完整中心线及转换后配置才可共用。两图本轮没有相同节点对的多边组；不代表全图没有交叉/重合/自交，空间几何审计尚待开展。

物理道路ID独立于导航有向边ID，映射记录physical_road_id、edge_id、方向变换和derived connection范围。反向重合边不得叠层，配置冲突阻止候选提交。OpenDRIVE技术车道只用于生成承载和标线，不能把其通行方向施加到业务规则。

[CARLA 0.9.16官方说明](https://carla.readthedocs.io/en/0.9.16/adv_opendrive/)确认可直接生成道路网格，路口加宽和平滑可能改变几何。[Python API](https://carla.readthedocs.io/en/0.9.16/python_api/#carla.OpendriveGenerationParameters)的wall_height是边界墙高度，不能当作路板厚度。

进一步读0.9.16官方实现：[MeshFactory.cpp](https://github.com/carla-simulator/carla/blob/0.9.16/LibCarla/source/carla/road/MeshFactory.cpp)的Generate(lane,s_start,s_end)从两侧表面顶点构建triangle strip，没有向下挤出/封底；[OpenDriveGenerator.cpp](https://github.com/carla-simulator/carla/blob/0.9.16/Unreal/CarlaUE4/Plugins/Carla/Source/Carla/OpenDrive/OpenDriveGenerator.cpp)用该网格建立QueryAndPhysics碰撞。**对已读普通车道生成路径，可推断标准模式为可碰撞表面，不能满足已确认的有厚度实体定义。** 此为官方源码分析，不是本机碰撞测量；不能以升高elevation或打开边界墙代替实体厚度。

2026-10-12真实探针确认标准路面上/下射线均命中同一高度，路面下方侧向射线未命中；用户随后明确取消体积厚度要求，选择可见、可碰撞、能承载车辆的标准路面。上段保留为历史技术依据，厚度不再是设计门。不为此引入定制资产、引擎安装或vendor修改。

另有验收风险：runtime现有_on_collision会把OpenDriveMap中other_actor.id==0的碰撞统称carrier mesh并忽略。新道路跨接缝/边界验收必须分析原始冲量、位置、轮胎和异常运动，不能仅统计非忽略碰撞为0；需要调整分类时列入物理设计并独立验证。

## 7 历史探针与证据边界（旧几何用例不作当前验收）

[parse-probe.json](../../../../../runs/extra-task-3/20261012/et3a-140156/parse-probe.json)保留原PASS_OFFLINE_PARSER_ONLY结果；其输入为撤回公式/独立宽度提案，只作CARLA解析机制的历史证据，当前ET3原公式场景须另行验证。脚本只构造carla.Map并读取generate_waypoints，没有Client、world load、tick或actor。三个30m直线候选分别是：

- 左3.25m/右5.25m，原生解析左右宽度与坐标正确；
- 反向参考线并交换侧宽，原生解析获得相同世界占地；
- 两侧0.25m基础带，原生解析成功，但对当前车不可通行。

每条技术车道30个waypoint，共180个点；验证每点lane_width和横向坐标，容差分别1e-6m、1e-5m。CARLA返回的Y遵循Unreal反射，现有坐标真相源继续复用。最小XML未提供geoReference，CARLA报告使用默认值；探针仅检验局部坐标几何，不证明地理定位，正式生成需复用既有元数据。

该结果证明独立左右宽度可被原生解析，**不证明网格、标线实际可见、厚度、轮胎承载、急弯、Bezier、连接缝、路口、回滚或规划消费链已通过。** [current-readback.json](../../../../../runs/extra-task-3/20261012/et3a-140156/current-readback.json)的FAILED_READBACK保留，不用离线PASS替代。

复现工作目录为工程根；`python3 runs/extra-task-3/20261012/et3a-140156/audit.py`及`PYTHONDONTWRITEBYTECODE=1 venv/bin/python runs/extra-task-3/20261012/et3a-140156/parse_probe.py`分别为地图审计和离线原生解析入口，预计各1秒内。复现时应复制脚本到新的证据目录再运行，避免覆盖本轮结果。成功标志分别为AUDIT_COMPLETE_DESIGN_GATE_OPEN和PASS_OFFLINE_PARSER_ONLY；失败检查该目录JSON及原生报错。

## 8 设计门与后续验收

| 要求 | 本轮证据/状态 | 下一步 |
| --- | --- | --- |
| G01/G02/P03/W05 | 源码链与原公式已审计；用户确认共用宽度/不同数量；初始候选4.5m | 按原生字段做真实正向/反向消费回读，原生源码保持 |
| P01/P02/T01–T03 | 原图hash保持；复用协调器的配置事务设计继续 | 细化有效配置/world/恢复身份和失败回读；旧epoch/错误版本拒绝 |
| W02/W03/G05 | 两图几何类型、节点对候选与端点偏差列出 | 全空间交叉/自交、Bezier曲率和共享道路审计；不漏边 |
| W01/W04/W06/T3-04 | 标准路面直线4.5m、静止承载已测；用户取消体积厚度 | 继续可见性、弯道、路口、动态跨缝和资源验证 |
| T3-01/T3-02 | 左右数量独立的现有表达复用；零数量总宽为w | 共用宽度下数量非对称/反向一次交换、非法输入及窄路原生实际结果 |
| T3-05/T3-06/T3-07 | 现有ET1/ET2作为回归基础，不自动外推 | 新版事务、原图保护/恢复、两图往返及晚订阅/clock回归 |

ET3A仍需move_base/局部规划真实消费回读、全图几何审计、标准道路动态承载/资源核验和参数固定。建议中心线/非路口宽度≤0.05m仍是原需求建议值；余量、曲率、网格预算和超时未由本轮批准。设计未通过不进入ET3B全图实施，不以改变需求/验收或外层补能力宣告完成。


## 9 原生与真实物理探针增量（2026-10-12）

证据目录：`runs/extra-task-3/20261012/native-physical-probe/`。`native-width-1/result.json`为PASS_NATIVE_MAP_GP_ONLY：原安装态地图服务/GP对1/1/1.5、2/1/1.5、0/0/1三个案例双向回读，反向只交换数量，共用宽度保持。窄路仍返回路线，这是原生行为；没有新增拒绝。尚不能据此宣称move_base/LP消费验收。

`run-3/result.json`为MEASURED_NOT_ET3_ACCEPTANCE：CARLA 0.9.16生成30m×4.5m标准路面约6.593s；201个0.05s同步步，车辆后段高度稳定，轮底约2.999635m、路面3m。侧壁未检出，用户据此取消体积厚度。仅证实该直线场景的宽度和静止承载，未证明可见标线、行驶、曲线、路口或全图。run-1/run-2连接超时失败保留；探针改为每次重连新建client后成功，与现有world_loader重连方式一致，未改生产代码。探针自有actor/server均已清理，活动地图未替换。

## 10 全图风险与初始候选增量（2026-10-12）

`runs/extra-task-3/20261012/geometry-audit/audit.py`按Bezier解析导数、t步长0.001采样，LineString保留原折线；两图分别212/111边、采样长度5035.608/2530.995m。初始2.25m侧向等距边界在16/10条Bezier边出现|曲率|×2.25≥1，属于偏移曲线局部折返风险；不能直接认定CARLA失败或原算法不可通行。双流b_147最小采样半径约0.0225m，位于终点；原图b_120约0.3114m，位于终点。未测车辆转弯承载。

采样折线检出83/54个内部横向交点；未检出自交或全曲线坐标完全相同/反向相同组。此审计不覆盖采样间极值、切触及部分共线重叠，不作为全空间审计完成。逐边风险及交点坐标保存在两份地图JSON，不能用共享节点对为零推断道路没有物理重叠。物理生成必须处理道路覆盖区域及连接处，不能通过删除业务边、平移中心线、改规划拓扑或自动放宽配置解决。

同目录`*-candidate-effective.json`和`*-candidate-preview.json`生成两图323条普通边的1/1/1.5初始候选。逐特征还原三个字段后与原数据结构完全一致，原文件hash保持；原地图审计均为valid_with_warnings（警告不清除）。候选仅在runs内，未生成全图world、未更新maps/active_map.json、未作为已生效配置。候选预览逐边记录原值、候选及2.25/2.25/4.5m派生值。

## 11 配置事务实施方案（用户已确认，实施中）

此提案落实已批准ET3的选边、预览、应用、撤销及旧版保留。变更仅位于仿真消息包carla_sim_msgs、仿真适配器、RViz面板；原生sta_common_msgs、地图解析和规划业务保持现状。不开新进程、不引入新依赖，唯一协调器仍为MapSwitchSupervisor。

### 11.1 接口与状态所有者

新增仿真消息RoadSegmentConfig：string edge_id、uint8 left_count、uint8 right_count、float64 lane_width。stable edge_id与原JSON匹配，物理派生距离只计算不重复存储为配置真相源。

新增三个仿真服务：

- GetRoadConfiguration：读取当前scene_epoch、bundle_id、source/effective/world SHA256及已生效RoadSegmentConfig数组；只读，不创建候选。
- PreviewRoadConfiguration：请求expected_epoch、expected_bundle_id、initialize_defaults及RoadSegmentConfig修改数组；默认初始化只能在首次建立ET3候选时显式选择。候选以已生效配置为基础合并，单次请求携带完整未提交编辑；响应candidate_id、逐边前后值、派生宽度、几何风险、候选审计路径及可应用状态。校验失败不触及活动world。撤销候选为UI清除未提交编辑，重新读取生效值，不回滚已提交版本。
- ApplyRoadConfiguration：请求expected_epoch、expected_bundle_id、candidate_id；只接受当前基线下后端已准备、hash验证过的候选。响应沿用accepted/operation_id/error_code/message语义，完成与失败复用OperationStatus。accepted不等于已生效；候选基线失效明确拒绝。

候选由协调器持有，RViz只持未提交输入和后端回读。候选准备不建立第二套地图状态所有者。选边使用原地图服务几何，重叠候选列出edge ID由用户选择；只在真实提交后刷新活动显示。

### 11.2 持久化及兼容

复用现有maps/imports职责，新增`et3-<bundle_id>`不可变派生bundle，不重写既有schema1目录。manifest schema2记录source_sha256、config_sha256、effective_sha256、world_sha256、生成器版本/参数及edge→road映射。bundle_id由上述内容身份确定，时间戳不参与身份；载入逐项核验。原始source.json字节保留，effective.json仅改三个原生字段；config记录edge ID和三个输入字段。schema1矩形承载面仍可载入且行为不变。

同图改宽或生成参数变化，以完整bundle身份判定，不再只比effective map hash。仿真场景保存schema3补bundle/world身份；继续读取v1/v2，旧版场景只按原有矩形world语义兼容，禁止默认为新道路配置。跨world恢复明确拒绝并给出所需bundle，不隐式迁移坐标/配置。现有schema1/2文件不原地迁移。

### 11.3 应用、失败和验收

先审计/生成候选及校验身份，再检查已有EDITABLE/停稳/无任务lease/无事务门；进入同一协调器原子切换流程。应用期间禁用编辑和任务，旧epoch拒绝；重建world和数据面后回读有效图、原生地图/GP消息及运行时world身份，全部一致才提交active指针。失败恢复旧bundle；回滚失败显式FAULT。不会用定时等待替代回读。

验收包含非法值/重复或未知edge、过期epoch/bundle/candidate、同图不同配置实际切换、相同完整bundle幂等、源文件篡改、生成/重建/回读失败、回滚失败、场景身份不符和旧版兼容。真实标准路面仍逐级覆盖直线、非对称、普通Bezier、26条急弯风险、路口/断口/过渡与两图完整性；几何或承载失败不由适配层补业务算法。2026-10-13用户确认修订：已知无效几何或超预算不得成为可应用候选；静态审计通过后允许试用重建，界面明确物理验收待完成。can_apply/试用成功不表示物理验收通过，复杂几何仍单列实测，不改旧失败。

该提案属于公共仿真接口和持久化格式变化，依据工程AGENTS.md第1/5节及PROJECT_CONTRACT设计门，用户在通俗说明后回复“是的”，已批准实施；实施与验收证据另行记录。标准路面取代体积厚度的需求变更已经批准，不再重复申请。


## 12 已批准方案的实施结果

用户回复“是的”后已实现第11节方案。最新代码、构建、联机事务／承载／原生消费证据及未关闭范围见[ET3实施与验证记录](实施与验证记录.md)。首版OpenDRIVE实测发现端点空隙，生成器v2新增明确记录的短连接段，保留原始几何；未借此扩大原算法能力或改变车道公式。ET3仍须完成复杂几何和现场验收，不能将本设计批准等同阶段通过。

2026-10-13参数门更新：用户已正式采用普通中心线/原公式边界平面偏差≤0.05m；已批准2000片段/20km/含宽度4096m轴跨度/4MiB XODR候选预算。旧“建议/未批准”段落为当时状态，最新规则见ET3需求与PROJECT_CONTRACT末节。本轮验收仍未关闭。


## 2026-10-13 v4显式接缝复验（阶段仍OPEN）

用户已批准显式接缝方案并重验；生产生成版本native-lanes-cubic-v4-explicit-seam-caps。备份及证据在 `runs/extra-task-3/20261013/closure-20261013-094333/seam-v4-20261013/`。主路、原图、业务拓扑、原生规划、左右宽度不改；新增接缝保持原端点切线和原公式范围，区域额外面积与重叠明确披露并单列物理验收，全计资源预算。共享别名节点拒绝；数值无法表达的接缝明确PENDING，不发零长或失真路面。源/安装284测试通过、28实现哈希一致，已正常重启运行版本。

双流实际新版762片段/约5.120km/XODR771745字节，在预算内。原b26/l47相同1616射线由40缺面降到0；全268派生连接12060射线0缺面；普通边界1305点按0.05m门槛通过。全图37476射线仍有l183精确起始端帽4点无命中，内移0.1mm均支撑只作诊断，原矩阵仍FAILED；不放宽判据。

首次真实Applyworld/bundle/epoch一致提交后，任务150秒超时，tracker收到odom落后中位约0.5秒/最大0.8秒，反复制动；未跨缝，失败保留。独立receiver采样不与失败重叠，不能据此确定DDS根因。完整正常退出、清DDS、直接启动同一v4world后，三次原生宽度过渡/跨缝成功，共976物理样本4轮/4体角支撑完整、碰撞0，GP及完整NavLimit2/1→1/1消费链符合来源；三次端点桥接共195样本也通过。轮位/射线是接触代理，非直接接触力。重启成功不覆盖Apply后控制链失败。

审查确认tracker_ready只看心跳，陈旧输入仍可能被判就绪；修复建议见新子根tracker-readiness-repair-proposal.md，公共就绪/应用提交及StartTask健康门语义收紧尚待用户确认，未修改该生产逻辑。急弯回归继续，非唯一路口/折返/包络及现场UI等未完成，ET3不得关闭。最新要求映射见父根requirements-evidence-current.json；失败、INVALID中断轮和后续成功均分开保留。

### v4后续回归及交付边界

急弯b278三次共174样本通过。随后非对称l104真实Apply成功，反向任务再次60秒超时；同窗persistent receiver的epoch2共1830条odom均age0，新receiver456条odom中位age0.45s、tracker中位age0.5s/最大0.8s，121/121状态tracker_ready真，支持reader读取路径差异，但DDS具体根因未定。健康门方案已补clock/odom同时停顿但心跳持续、当前新故障即时撤销、坏JSON/身份不续健康等边界；等待用户确认，未改生产ready/提交门。

最终通过正式事务恢复全边1/1/1.5m默认配置，epoch3、bundle fca807…、world 2e6909…；212原生字段回读一致、IDLE/无控制授权、实际throttle0/brake1/近零速度。通过的三类行驶证据属于之前f1bade…/edee3b…已测配置，不能直接归属当前default world；默认world独立静态物理采样另留证，动态及完整控制链验收仍未完成。新版资源超限、过期候选拒绝且真实world不变通过。ET3保持OPEN。

2026-10-13 v4本轮最终默认配置另留独立物理证据：1616接缝点与12060派生连接点0缺面，1312普通边界点按0.05m通过，完整37476点矩阵仍l183精确端帽4点FAILED。已测非默认配置三类各三次通行不直接归给当前defaultworld。公开健康就绪门尚待确认、未修改生产语义，阶段OPEN；本轮汇总见 `runs/extra-task-3/20261013/closure-20261013-094333/seam-v4-20261013/result-v4.md`。
