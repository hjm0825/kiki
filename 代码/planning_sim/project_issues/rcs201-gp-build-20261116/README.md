# RCS201-GP-BUILD-20261116-01

所属项目：用户现场 RCS2.0.1/rcs2.0_product_release；资料类型：项目问题分析。2026-11-16 状态：已定位缺失头文件的直接原因，现场依赖内容/导出待核验，未修复、未重验。此报告不是 planning_sim 验收证据。

## 输入与身份

- 用户提供终端失败摘要：1 package finished [40.6s]；1 package failed: route_planner；planning_fault、route_planner 有 stderr 输出；GP packaging failed，内部 colcon build 返回 2。
- 现场工程路径：`/opt/leador/imd/robot/RCS2.0.1/rcs2.0_product_release`。本机只读检查该路径不存在，不能直接取得现场原始日志。现场源码提交、未提交差异、架构及依赖版本均待核验。
- 命令明确：Humble、Release、BUILD_TESTING=ON、ENABLE_MODULE_DIAGNOSTICS=OFF、2 个 package worker、1800 秒 timeout；输出位于现场 `build_out/gp-r1.3-off/`，没有显式 dependency DEB overlay。
- 本机参考源码为工程根相对 `ws/src/global_path_planner`，提交 `4b0fd7519fd93d05da7dbb42fea8d418acf70830`，本次 `git status --short` 为空。承载主库 fearture@dae307c277872d6e65f66987980bd8237c3a9f44 存在其他未提交修改，保持不动；不能将本机源码身份冒认为现场版本。

## 已核对及限制

首次摘要分析：本机 `route_planner/make.sh` 调用 `tools/package_gp.py`；异常命令对应其 colcon 构建阶段，尚未到 DEB 组装阶段。退出码 2 是失败状态，不携带根因；stderr 输出也不等于 package failed。首次证据不足以判定依赖缺失、C++ 编译、链接或资源问题。

用户随后提供具体终端文本，致命错误为 `route_planner.h:21:10: fatal error: communication_msgs/global_planner_fault_tools.hpp: No such file or directory`，触发 route_planner.cpp.o 编译失败。planning_fault 已 Finished；pcap/png、未使用 CMake 开关及编译器 warning 不是这次停止的直接原因。`min_index` 可能未初始化的警告单独保留，未在本次排查证明运行影响，不由缺头文件结论豁免。

本机源码核对：

- `ws/src/global_path_planner/route_planner/include/route_planner/route_planner.h` 无条件包含该头并声明 GlobalPlannerFaultStore/Publisher；`src/route_planner.cpp` 无条件初始化和发布 `/diagnostics/global_planner`。OFF 只关闭 module_diagnostics 分支，不关闭这套 GlobalPlannerFault 依赖；`/system/logger` 是另一路旧 ld_logger_msgs 接口。
- `ws/src/messages/communication_msgs/include/communication_msgs/global_planner_fault_tools.hpp` 是手写辅助头，进一步包含生成头 `communication_msgs/msg/global_planner_fault.hpp`；本机 CMakeLists 已列 GlobalPlannerFault.msg、安装 include 并导出路径。仅复制辅助头不能恢复完整消息类型与 typesupport。
- 参考 `code_staging/pending/messages/communication_msgs` 仅找到 ErrorState/HeartBeat 消息和旧辅助头，未找到上述两个新增文件。此候选仅作旧版差异参考，不据此断言现场安装内容。
- `make.sh` 仅构建 GP 两包；打包器清除继承的 ROS overlay 路径，source `/opt/ros/humble/setup.bash`，并只叠加显式 dependency DEB。因此仅在外部 shell source 其他 workspace 不能按本工具设计解决依赖问题。

当前判断：GP 必需头在现场编译搜索路径内不可见。旧 communication_msgs 未含扩展或安装漏件是候选原因；若文件实际存在，则需检查 CMake 选择位置与 include 导出。现场版本与导出尚未收到，不把候选原因写成最终证实。

历史参考：[r1.3 本机验证](../../runs/r1/20261112/interface-policy-01/README.md)仅覆盖当时 amd64 组合，不代表本次现场通过。未运行构建、安装或测试，未修改源码、配置、脚本和用户原始日志。暂存区两子目录与空 COLCON_IGNORE 存在且被 Git 忽略；本次仅只读查阅区内候选文件列表。本机资料库 `/home/leador/hjm_ws/仿真归档数据` 用户已确认不变，本次核对目录存在；未重验历史归档完整性。

## 下一步与保留

下一步只读核对现场 `/opt/ros/humble/include` 下两个头文件、`build_out/gp-r1.3-off/build/route_planner/CMakeCache.txt` 中 communication_msgs_DIR，以及 CMakeFiles/route_planner.dir/flags.make 的 include 参数。若后续构建已改变输出，读取对应失败批次。现场原始日志目前以用户会话文本为依据，磁盘原件仅外部引用，未验证完整性。

若现场缺少扩展：保留现有 GP 行为需提供包含 GlobalPlannerFault 消息及辅助头的 communication_msgs，并核对部署允许升级的组合；若现场必须保持旧 communication_msgs，则需先明确 GP 故障快照功能的适用范围，单独登记兼容方案，不能默默删功能或默认联动升级。此处为分析方向，尚未授权任何实现。

轻量报告及上级导航随工程保留（尚未提交）；外部日志保留到归因与修复复核结束，再按授权审查，不自动迁移或删除。具体修复方案需按 AGENTS.md 3.1/5.1 登记并取得适用确认后实施。

## 2026-11-16 修复归属更新

用户将源码修复归入planning_sim ET9补充事项，并授权先检查再实施ON保留/OFF关闭故障快照、保留规划故障/心跳/MqttLogger。[权威修改与验证入口](../../runs/extra-task-9/20261116/gp-diagnostics-boundary-01/README.md)。本现场报告继续保存触发证据；当前现场包版本未核验，现场重建及运行结果待反馈，不以本机结果直接关闭现场问题。

本机ET9修复已通过旧communication_msgs OFF/扩展包ON双模式构建、各56单测/25节点及SDK验证；现场未重建/未运行，状态仍为现场待验。详见上述权威入口，不将本机输入认作现场包。
