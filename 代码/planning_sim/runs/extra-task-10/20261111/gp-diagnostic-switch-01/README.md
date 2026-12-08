# ET10-P2-R1：GP诊断开关与单DEB交付

2026-11-11 后续Git交付：用户授权本地提交，本批源码及轻量证据按[提交记录](../commit-01/README.md)纳入，push由用户执行。下文未提交为验收时身份；[原制品回执副本索引](release-receipts/index.json)随Git，制品和原始日志仍仅本机保留。

2026-11-11，planning_sim。**GP_LOCAL_ACCEPTANCE_READY_ARM_PENDING：本批GP实现及本机验收就绪。** 用户明确本轮只完成GP，其余模块后续推进；不将本结论扩大为整个ET10或ARM现场通过。

## 权威结果与交付

- [验收矩阵与制品身份](summary.json)：23项要求/证据检查通过；[制品负载检查](release-inspection.json)。
- [装车模式GP DEB（本机amd64）](off-05/ws/build_out/debs/ros-humble-leador-route-planner-3.0.21-et10.2.off_jammy_amd64.deb)：一个DEB含route_planner/planning_fault两个ROS包，不含/不依赖module_diagnostics；不能将此amd64文件直接装到ARM目标。
- OFF完整依赖制品在 `off-05/ws/build_out/debs/`（七个DEB）；GP本身只有一个，其余为共享消息与geo_lib。ON制品在 `on-03/ws/build_out/debs/`（八个DEB）。JSON分别记录模式、源码、公共工具与制品校验值。
- [使用与部署](../../../../docs/外环/使用指南/ET10全局规划构建与部署.md)、[逐模块方案及复盘](../../../../docs/内环/阶段/E/ET10/全局规划解耦评估与方案.md#9-et10-p2模块诊断开关实施方案2026-11-11)。

## 实际改动与身份

主库fearture@dad71105、GP route_planner_sim_feature@0d0fd99、messages sim_feature@6e8e9d3之上的未提交改动；最终源码以[21文件清单](implementation-files.json)为准。用户明确批准P2-R1，开工前[原身份/确认](inputs.json)与before/原件保留；三份before-status记录已有差异，未覆盖用户改动。[原模块来源映射](source-origin-map.json)保存各原仓提交：独立副本不含子库.git，制品回执git_head只是构建位置发现的承载仓，不作原模块提交证明；内容身份由完整文件哈希核验。

- GP按单一环境开关条件编译诊断，CMake/条件manifest/安装模式头一致；原规划调用、故障和心跳保持。[ON原业务源码保持检查](cpp-on-preservation.txt)。
- 公共打包工具从诊断包迁到messages/native_packaging；九个原入口共用工具，GP与planning_fault入口均产同一个GP合包，模式/制品修订隔离。
- GP完整收录两包安装文件，正确导出geo_lib目标；合包内部依赖不写成外部DEB依赖，版本化Provides及Conflicts/Replaces处理旧独立故障包。
- 仿真restore入口要求ON；本批未运行整套环境恢复，也未修改活动ws/build/install、其他算法源码或pending。[pending末次核对](pending-final-check.json)。没有Git提交/推送或系统安装。

## 已执行验证

| 验证 | 证据与结果 |
| --- | --- |
| OFF/ON独立真实构建及原生make.sh | off-build-05.log / on-build-03.log；均成功，源快照与活动源码匹配；OFF副本没有诊断包 |
| 默认仿真构建 | on-symlink-build-01.log；未设置开关的9包symlink构建通过，安装manifest固化ON且源manifest不变；[核验](default-simulation-install-check.json) |
| 开关负向边界 | [CMake检查](cmake-mode-checks.json)：非法值/缓存冲突/ON缺依赖拒绝；restore的OFF及空值提前拒绝，未进入环境安装 |
| 打包控制流 | packaging-tests-03.log：10项通过，含两模式、单GP包/兼容入口、local/lib负载、缺/歧义工具、缓存模式冲突、失败退出和禁止覆盖；夹具不代替真实制品验收 |
| 原生回归 | release-off/on-route_planner-junit.xml各4个目标、release-off/on-planning_fault-junit.xml各1个目标；release-on-module_diagnostics-junit.xml 1个目标，均无失败/跳过；目标数不当作用例数累加；[原生用例计数](native-test-counts.json) |
| 实际DEB节点 | [OFF 18项](release-off-node/result.json)、[ON 19项](release-on-node/result.json)：Route/TSP、非法输入、故障恢复、初始化首因、平行边/反向、地图服务丢失恢复、心跳及正确端点；进程均正常退出 |
| 诊断开启/关闭 | OFF进程未加载诊断库、图上无Health发布；ON真实库路径、GID关联/来源身份及健康消息录制解码通过；见上两探针 |
| 真实消费者 | release-consumer-off.log / release-consumer-on.log：两种解包SDK均成功编译/执行外部消费者，公开头/模式头及planning_fault可用 |
| 仿真接线 | gp-launch-test.log：现有安装态launch的GP/诊断映射1项通过；未启动其它算法或CARLA |
| 安装依赖与旧包升级 | release-apt-fresh.log / release-apt-upgrade.log：隔离状态的APT只读求解通过，旧planning_fault包替换，未移除模拟的既有SDK消费者；[输入](apt-status-inputs.json) |
| 源码交付恢复 | release-restored-build.log：从最终源码包/公共工具包在新flat workspace恢复，未设置开关直接运行route_planner/make.sh，实际生成一个OFF GP DEB；无诊断源码、未source活动工作区；[恢复后真实节点18项通过](release-restored-node/result.json) |

节点探针使用受控ROS地图服务夹具，不构造CARLA车辆场景；未将夹具当真实地图或整车能力证明。实际node probe输入/输出、进程身份和结果分别在对应目录。未移动或屏蔽原工程，不声称已执行原工程物理不可见测试；flat布局、无诊断源、清洁环境、精确工具定位及源回执共同验证本批恢复入口不依赖原布局。

## 失败与修正

失败按原版本/原日志保留，见[试制品状态](trials.json)，不要部署早期同版本试制包。

1. off-build-01：验证shell开启nounset导致系统ROS setup提前退出；source期间暂关nounset后继续。
2. off-build-02：ROSIDL Python扩展残留构建RPATH，正式打包审计拒绝；公共构建参数改为使用目标安装RPATH，未放宽判据。
3. packaging-tests-01：夹具将诊断包版本误写为0.1.0；真实版本1.0.0，修正精确期望，生产依赖保持。
4. off-consumer-01：旧GP导出geo_lib绝对库路径，解包SDK外部编译失败；链接改用已有geo_lib::geo_lib目标，随后两模式消费者通过。
5. off/on-final-deb-node.log：本批新增负载白名单漏掉local/lib的Python消息模块，导入失败且节点未启动；修正正式打包工具并新增断言，最终off-05/on-03制品通过实际解包运行。没有借用活动Python消息来补缺失。

## 复现、恢复与保留

从工程根执行 `bash runs/extra-task-10/20261111/gp-diagnostic-switch-01/build-modes.sh OFF <新批次号>` 或ON；输出独立快照，已有批次不覆盖。原生脚本每次构建1800秒/两并发。探针需先加载指定前缀及系统Humble、选择无冲突ROS域与ROS_LOCALHOST_ONLY=1，使用 `probe-gp-modes.py --diagnostics ON|OFF --install <前缀> --output <新目录> --domain <域>`；合并解包前缀加 `--merged-install`，仿真映射加 `--mode remapped`，上限180秒。

轻量报告、三个验证脚本、JSON/XML摘要和必要日志摘要随工程；before、构建/install/DEB/解包、原始测试日志/录包与恢复副本仅本机保留，可由来源及入口重建。当前约1GB，低于20GB批次预算。未决失败的原始证据保留；本批验收与回退需求均结束后进入处置审查，不自动删除/归档/迁移。源码恢复按inputs.json的精确文件及本批差异处理，不整库reset；当前未执行回退。

本机Ubuntu22.04/Humble/amd64验证完成；ARM原生构建、系统真实安装/升级及车端接口联调仍待现场。未跑CARLA整车、未人工验RViz画面，活动仿真安装态仍为此前版本，使用新功能前需按部署文档重建。各项状态与限制见summary.json；本次做逐文件自审，未另起独立reviewer。

收尾检查：[当前入口链接核对](closure-links.json)通过；21执行文件与验收版本哈希一致。pytest可能更新既有adapter/test/__pycache__可再生缓存，不作为证据或源码，保留现状、不归档/清理；其它大体积生成物均在本批目录。
