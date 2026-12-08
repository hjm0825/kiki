# ET5 辅助承载面能力核验与实施方案

日期：2026-10-15（Asia/Shanghai）。状态：**用户已确认A；辅助面实现与有限采样验证完成，视觉/完整性能验收待完成；绕障首轮到点航向失败，原地图/21对象已恢复。ET5 OPEN，V1未通过，V2/V3未进入。**

依据：[最新需求](Extra-Task-5道路内静态绕障需求与验收标准.md)末节、[实施记录](Extra-Task-5实施与验证记录.md)第11节。原生LP支撑包络与PP延长段限速修复继续暂缓；tracker固定上限仍为0.25m/s。

## 1. 实施前状态与本轮证据（历史Preflight）

- 唯一工程/Git根仍为`/home/leador/planning_sim`，HEAD为`8b44c37`。现有大量未提交源码、文档迁移与证据属于既有工作，不重置或覆盖。源码和本轮相关文件可读；相关源码目录不是symlink。
- 当前活动bundle已通过原`load_activation()`的来源/配置/hash核验，ID为`6b24386608c97ba59da3f22aa44ccc89eb0af6d154e1eb8f0323ec2e9de0b1a1`。原场景恢复参考为`log/startup-20261014-184503/scene-restores/et1-map-switch-1-1/scene.json`；历史末次恢复21对象，不等于本轮已现场回读21对象。
- 当前CARLA RPC只读连接4秒超时；主机进程与2000端口检查未发现运行中的仿真。`runs/.simulation-session`仍有旧PID/路径，本轮未删除或据此宣称运行。后续正常启动前应重新检查真实进程，不能用旧PID盲目杀进程。
- 本机CARLA Python为0.9.16；ROS/colcon/CMake/g++入口存在；磁盘约849GiB可用，GPU为RTX A4000，采样空闲显存15286MiB。这不是物理试验或新构建通过的证据。
- 本轮仅在现有`runs/extra-task-5/20261015/auxiliary-surface-preflight/`留存核验、离线脚本与候选。控制面修改前备份为该目录的`before/`；生产/活动bundle修改前指纹为`protected-before.json`。

完整离线结果：[candidate-report.json](../../runs/extra-task-5/20261015/auxiliary-surface-preflight/verified-candidate/candidate-report.json)。恢复与原始失败沿用既有证据；本轮不追改任何历史FAIL。

## 2. 已核验的实现限制

现有`road_geometry.py`生成业务宽度及ET3接缝，`additional_width=0`；`road_bundle.py`将XODR、geometry、source、effective与配置纳入不可变bundle身份，runtime继续独占物理副作用和tick。

固定CARLA **0.9.16** 源码显示，当前OpenDRIVE运行时入口创建程序化碰撞网格，未在该入口分配分色材质/顶点颜色；现有颜色贴图API处理的是`UStaticMeshComponent`，不能直接给这里的`UProceduralMeshComponent`着色。因此，不能把XODR中的`shoulder`/材质名或Python贴图API存在当成异色表面实现。依据：[OpenDriveGenerator.cpp](https://github.com/carla-simulator/carla/blob/0.9.16/Unreal/CarlaUE4/Plugins/Carla/Source/Carla/OpenDrive/OpenDriveGenerator.cpp#L55)、[CarlaGameModeBase.cpp](https://github.com/carla-simulator/carla/blob/0.9.16/Unreal/CarlaUE4/Plugins/Carla/Source/Carla/Game/CarlaGameModeBase.cpp#L305)。这是同版本公开源码审计，未声称反编译核对本机二进制。

`Map::GenerateChunkedMesh()`使用既有mesh生成链；非零lane可进入几何生成。可用外侧`shoulder`表达独立承载带，并保持原driving lane和业务JSON不变。其真实碰撞和接缝仍须联机验证。[Map.cpp](https://github.com/carla-simulator/carla/blob/0.9.16/LibCarla/source/carla/road/Map.cpp#L1105)、[MeshFactory.cpp](https://github.com/carla-simulator/carla/blob/0.9.16/LibCarla/source/carla/road/MeshFactory.cpp#L53)。

本机API枚举未发现`World.spawn_custom_mesh`或Actor缩放setter。不能采用其他CARLA分支的新接口作为当前能力。已有ET4网格仅单比例缩放，堆大量箱体不适合作为曲线道路连续支撑方案。

## 3. 显示方案比较（用户已选A）

**承载几何建议：每侧增加3m辅助带，业务道路宽度与算法字段保持原值。** 对原失败直线l46，原单侧宽2.25m，新增后候选单侧总支撑5.25m。历史理想跟踪轮中心最大横距4.33328m，保守轴间包络4.52950m；3m是据此提出的首轮环境尺寸，余量不等于真实跟踪保证，不能保证所有转向/道路/车型永不离开支撑。

| 显示方案 | 范围与代价 | 判断 |
| --- | --- | --- |
| A：实体承载带＋橙色边线/斜纹标识（推荐先做） | 原CARLA发行包；XODR负责碰撞，现有runtime显示通道负责短时彩色标识，RViz可显示橙色辅助区。无新控制器/服务/进程；显示需视距裁剪、数量预算和换图清理。CARLA内不是整片实心橙色材质 | 最小实现成本，但它是对“异色表面”的显示方式调整，须用户接受，不能自行替代原要求 |
| B：CARLA内真实整片异色材质 | 需进一步评估并批准CARLA服务端程序化网格材质扩展、资产/构建部署与版本恢复；现有公开接口不足。不得直接升级其他CARLA分支 | 若必须整片着色，应选此方向；本轮不承诺已能构建或部署 |

两方案均仅扩大仿真承载区域，不扩大业务左右数量/lanewidth/规划可行域。灰色原业务域始终保留清晰边界。辅助域与其他业务道路相交时，显示优先原业务道路，不能用橙色覆盖另一条有效灰色道路；物理重叠、窄曲线偏移自交须列入核验，不以增加宽度自动宣布成立。

本轮不实施原生算法、tracker控制律、ROS公共消息或新增改道策略。用户随后明确选择“A：接受标线方案并继续实施（推荐）”，第5节范围已获批准；B未实施。

## 4. 离线候选与验证结果

脚本`probe_candidate.py`从当前已验证XODR派生**独立实验候选**，不进入`maps/imports`，不修改活动指针。对559条物理road（包含既有接缝/端点支撑）每侧增加一个3m的shoulder，共1118条；剥离这些新增lane后，原始XML元素、属性与内容结构完全一致。业务source/effective/config文件未改。

使用本机`carla.Map`离线解析原版/候选，对每条road的25%/50%/75%纵向位置和两侧共3354组回读：原driving采样位置差0，辅助lane类型均为Shoulder，宽度均3m，中心高度均0；中心间距误差最大约0.000056744m。候选1,126,832字节，低于既有4MiB上限。非法宽度、NaN/Inf、布尔/字符串和重复加带均拒绝。

这些证据只证明候选结构及解析坐标。**不证明真实碰撞、轮胎支撑、完整网格覆盖、异色视觉、曲线无折返、接缝或性能通过。** 既有841几何片等旧预算不能直接外推为新增带的网格/渲染开销；新方案需实测三角形/显示段数量、加载时延和runtime周期，不能仅检查XML大小。

候选文件故意不附有效bundle manifest，禁止用它替换旧bundle的`roads.xodr`或绕过正常事务激活。

复现（工程根；使用已安装项目venv；约数秒；无服务端连接）：

```bash
PYTHONDONTWRITEBYTECODE=1 venv/bin/python runs/extra-task-5/20261015/auxiliary-surface-preflight/probe_candidate.py --output runs/extra-task-5/20261015/auxiliary-surface-preflight/reproduction-1
```

脚本要求新的输出目录，存在时拒绝，防止覆盖原始证据。成功标志为`PASS_OFFLINE_GEOMETRY_ONLY`，输出在指定目录及stdout；失败须保留stdout/stderr和首个异常，不修改判据重写旧结果。

## 5. A方案已批准修改范围、版本与恢复

1. `road_geometry.py`及必要的同包辅助几何函数：由原宽度推导左右辅助带；复用既有中心线、反向去重、接缝输入和坐标转换。几何生成版本更新；原道路保持，`additional_width`仍0。新增带不能写入业务JSON或`RoadSetting`。
2. `geometry.json`追加明确的辅助环境定义（版本、每侧宽度、显示方式、来源road/lane和适用边界），纳入现有`geometry_sha256`/bundle身份。这是派生几何语义扩展，需本次确认；不新增业务地图schema或ROS接口。旧bundle没有此字段即无辅助带，按其原内容恢复，不自动补铺。必须校验新字段的类型、有限性、支持版本及与XODR对应关系，未知/损坏值拒绝。
3. `road_bundle.py`/加载校验与现有候选事务：新增环境得到新bundle_id/XODR hash；原source/effective/config hash保持，预览须明确环境升级。旧地图切回、场景恢复、保存重启按原bundle身份恢复，不用最新默认值重生成旧场景。属性编辑继承当前bundle的环境版本，不允许仅改maxspeed便静默升级/移除辅助域。
4. `road_visualization.py`/`runtime_node.py`及必要RViz显示：只从已激活且已校验的几何派生显示，不维护第二份支撑配置；支持面标识和原业务边界区分。换图/恢复丢弃旧版本缓存，短时标识自然到期；颜色/显示失败如实报告，不把支撑成立当作视觉通过。
5. 验收观察器分开记录`inside_business_road`与`inside_auxiliary_support`，并保留独立真实射线/轮底高度/接触证据。不能继续用“车体角点射线有支撑”推断“车体未越业务边界”：新增辅助面会使这个旧推断失效。几何域分类不替代物理支撑。命中其他物体、未知关联分别记录，不能把所有`NONE`标签都当作辅助路面。
6. 先改善试验监督：首次观测轮下失支撑、轮底高度异常、异常接触/故障时，经公共Cancel取消，记录观测时间、请求、回读、停稳/lease释放；无响应则停止后续用例并按已有安全恢复流程处理。该取消只使试验及时停止，不能计为原生停车能力。保留原始异常样本，不能等180秒才取消。

正常入口、runtime单一tick所有者、控制lease和失败锁存不变。用户场景先备份，再经现有道路/场景事务验证；末次恢复旧bundle/21对象并核对实际world、epoch、IDLE、无授权及tracker0.25。失败保留新旧记录；恢复未确认则报告失败，不宣称已恢复。

## 6. 验收顺序与停止条件

1. 单元/静态：原driving几何不变、正反向/非对称宽度、重复边、曲线/接缝/端点、非法/未知环境配置、预算、hash篡改、旧bundle与旧场景兼容；业务地图字段不变；显示区域不遮盖其他业务道路。
2. 受影响包正式构建及安装态：加载实际候选/旧bundle，验证环境身份、显示缓存与失败回滚；不启动第二个runtime或在测试中直接调用world.tick。
3. 联机物理预检：从静止无障碍开始，检查灰色路面→辅助带横向接缝、纵向接缝、曲线及外边界；射线与真实四轮位置/轮底高度同时记录，原±0.05m门保持，异常接触和坠落失败。视觉由用户现场确认；离线lane中心高度0不能代替此项。
4. 冻结新环境协议后，原l46失败场景至少3次；记录正常路径V1限速、PP延长段单列、实体净距、实际绕过/回归/到点、业务域越界及辅助支撑使用。轮下仍无支撑立即取消并判失败，不能继续加宽后冒充同一冻结版本通过。
5. 再推进左右/非对称/反向/曲线与旋转方块、完全封堵、编辑互锁、换图/任务恢复等ET5剩余矩阵。辅助面上线不是完整V1通过，更不是V2/V3进入批准；V2速度/超调判据仍独立确认。

## 7. 已确认决定与当前交付状态

用户明确回复：**“A：接受标线方案并继续实施（推荐）”**。每侧3m、橙色标线及第5节旧场景兼容范围已确认，不再等待同一批准；见本轮`user-decision.json`。

实施及原始失败、恢复证据见[实施记录第13节](Extra-Task-5实施与验证记录.md)。新增环境bundle为`8a433dcf…b30e`；`.25m`碰撞网格预检发现3个缺口，修复候选使用`.05m`网格并形成新bundle，按相同33,784射线复验无缺口。细化作用于整个XODR碰撞网格；业务宽度和原道路XML保持，不能声称物理三角网格完全未变。属性编辑继承环境和网格参数，旧bundle仍按原`.25m`恢复。

曲线偏移仍有134片/47道路风险提示；射线采样通过不消除这些解析几何风险，不证明连续轮胎承载。显示生成8281段，CARLA每秒按视距绘制最近至多512段并报告截断；RViz复用原marker主题及DELETEALL。真实GUI视觉与完整运行预算尚未验收，不能以生成marker或物理采样替代。

原l46场景首轮到点航向8.5566°超过既有8°门，任务失败；后两轮停止，原生逐点限速审核尚未执行完毕。本轮没有修原生LP、PP或tracker，也没有放宽到点门。后续先完成终点收敛因果审计和视觉核验；需要修改执行器/算法时提出具体方案再确认。辅助面实施不构成ET5/V1关闭。


## 8. 2026-10-15 最新推进顺序

模式1离线复核已完成，另发现正常段原生速度超限。用户决定先记录源码缺陷、后续逐项修复，当前优先仿真构建；因此不再等待R1修复批准，也不重复以同版本冲完整V1。第6节后续顺序按此调整：先显示、完整性能、独立场景编辑/保存恢复/换图及异常取消验证，物理支撑剩余覆盖单列；运动能力失败仍按原判据留证。原生与tracker不改、旧FAIL不变、ET5/V1不关闭。终点限制核验和集中缺陷入口见[原生源码缺陷台账](Extra-Task-5原生源码缺陷台账.md)。


## 9. 2026-10-15 平台验证增量

实际RViz定位后已看到橙色边线/斜纹，CARLA截图可见辅助标识；此前空视口的本轮复现由相机落在路网外解释。用户视觉确认仍待完成，曲线折返风险未消除。新环境60秒/原环境30秒仅完成有限空闲状态、clock、执行门及资源观测，完整性能/长稳未验收。过期epoch保存和错误世界场景加载均明确拒绝；末次正常恢复原bundle/21对象并连续停稳回读通过，tracker0.25保留。精确RViz布局重新加载尚未确认，已备份布局保留；不将该项混称场景恢复失败或已通过。

范围、原始失败与独立review限制详见[实施记录第16节](Extra-Task-5实施与验证记录.md)及`runs/extra-task-5/20261015/platform-validation-110024/platform-review.json`。本轮生产源码未改、没有驾驶，原生缺陷继续暂缓，ET5/V1保持未关闭。


## 10. 2026-10-15 用户视觉确认与平台子项更新

用户已确认实际RViz/CARLA截图“视觉效果可以接受”，颜色/区分度不再待确认；仅此视觉范围，弯道折返和支撑分别验收。本轮修复RViz残留等待提示，辅助场景空闲编辑/保存恢复及真实活动任务编辑互锁、正常主动取消通过。新旧各300秒仅为有限空闲观测，完整性能、真实故障取消和弯道带载支撑仍开放。原环境21对象和保存配置经正常恢复及独立补验核对，布局备份已重新加载；首次回读超时和无效截图保留。

详细范围、失败、源码保护及证据见[实施记录第17节](Extra-Task-5实施与验证记录.md#17-2026-10-15-平台后续问题处理与视觉确认et5仍开放)。用户明确要求满足条件后再关闭ET5，故原生缺陷暂缓、完整V1未通过和ET5 OPEN状态保持；不得据这些子项通过关闭阶段。
