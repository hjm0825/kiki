# P1 重构前实测基线

**最新结果见 [2026-12-15 全量复测](verification-dec15.md)**。28 项验证已执行，静态检查和行为异常保留在复测报告中。下文为 12 月 12 日的历史快照，原暂停步骤已由 Linux 复测接续。

## 12 月 12 日验证范围

2026-12-12，Windows 10 x64，提交 `81c170869044a542a3d734d70559b3d8e8f734d3`。本轮按用户要求停在本机验证和安装准备阶段。未改动 P1、C1、S 源码或替换部署包。完整架构见 [design.md](design.md)，验收条件见 [规格](specs/p1-planning-baseline/spec.md)，未完成项见 [任务清单](tasks.md)。

**已逐项核对 30 个包、533 个文件、188 份接口、25 个场景和 8 项风险。9 个包有执行其逻辑的证据。25 个场景中，16 个在表列条件下通过，5 个部分验证，3 个未覆盖，1 个受环境限制。现有证据不能证明所有行为都已覆盖。** 本轮没有运行 ROS 节点、完整 P1+C1 或 TAD Sim。观察到的异常要保留为重构前对照，是否修正需单独决定。

## 1. 样本和证据

| 组 | 本机实测 | 可复跑说明与原始结果 |
| --- | --- | --- |
| 地图与 GP | 76 个原有和 12 个新增 GoogleTest 全通过。打包入口缺 fcntl，适配导入后 4 项通过，2 项受符号链接权限限制，其余 6 项留给 Linux | [gp 说明](evidence/gp/README.md) · [结果](evidence/gp/results.json) |
| MB 与 decider | 原有 18 项和新增 7 项 GoogleTest 全通过，另有计时程序退出 0。五个处理器、16 种标志组合、40 组输入、80 条覆盖前后数据、35 种状态与错误码组合 | [mb 说明](evidence/mb/README.md) · [结果](evidence/mb/results.json) · [数值表](evidence/mb/observations.csv) |
| LD | 原有 111 项和新增 11 项 GoogleTest 全通过。横穿目标 x=9、起始 y=−9、速度 1 m/s，10 秒预测为 STOP，仅改 6 秒为 KEEP | [ld 说明](evidence/ld/README.md) · [结果](evidence/ld/results.json) |
| LP 与 C1 | 99 项断言通过，含 LP 71、C1 18、跨模块样本 10。两次结果一致 | [lp 说明](evidence/lp/README.md) · [结果](evidence/lp/results.json) |
| 诊断 | 27 项断言通过，采用注入时钟与诊断源码片段 | [diag 说明](evidence/diag/README.md) · [结果](evidence/diag/results.json) |
| S 与城区地图 | 原始 pytest 11 项，8 通过、2 失败、1 跳过。环线文件 CRLF 改变摘要、创建符号链接报 1314。LF 隔离复测与复制缓存探针均通过，保留原失败。ROS 就绪测试跳过，独立测得 44,999 ms 未超时、45,000 ms 超时 | [s 说明](evidence/s/README.md) · [结果](evidence/s/results.json) |

GoogleTest 共 235 项。不同组的断言、样本、独立程序和 pytest 分开统计，以免重复计数。原有 decider 的部分用例只断言常真，数值基准取补测。补测的初始假设曾被静态距离和分段点数实测否定，差异保留在 MB 记录中。

### 范围与覆盖率

[逐包清单](evidence/packages.csv) 包括全部 30 包和包外根目录。[逐文件清单](evidence/inventory.csv) 记录工作区 SHA-256、证据类型和每套插桩值。69 个文件有 LLVM 行命中，3 个文件按源码片段计，1 个 Python 文件适配运行，4 个映射文件没有行命中，456 个无这类映射。无映射包含接口、配置、测试和未插桩实现，不能一律视为执行过或从未加载。

执行过部分逻辑的包为 route_map_server、route_planner、planning_fault、geo_lib、move_base、decider、local_decision、local_path_planner、module_diagnostics。其余 21 包的范围与文件见清单，包含 p1_planning 启动入口、carla_sim_msgs 和 communication_msgs 的辅助代码及接口包。由 .msg 生成离线字段结构不验证 ROS 接口生成、序列化或通信。

| 插桩范围 | 命中行 | 命中函数 | 命中分支 |
| --- | ---: | ---: | ---: |
| [GP 及依赖](evidence/gp/coverage.json) | 2633/5606 | 181/392 | 962/1880 |
| [MB 摘取方法、decider 与几何库](evidence/mb/coverage.json) | 1300/2921 | 72/224 | 388/794 |
| [LD 计算与转换](evidence/ld/coverage.json) | 6905/9057 | 227/303 | 2751/4372 |
| [LP 速度规划](evidence/lp/results.json) | 401/488 | 19/19 | 134/212 |
| LP offset_transition.hpp | 32/32 | 1/1 | 19/28 |
| LP callbacks.inc 摘取方法 | 423/462 | 15/15 | 126/194 |

各分母只含进入该次构建且可映射的代码，GP 和 MB 共享部分几何库，不能相加推算 P1 总覆盖率。MB 和 LP 的其余嵌入片段不进入各自源码分母。日志、发布器、消息、部分 TF 和时间用替身，LP 完整求解返回值由夹具注入。各组 README 列出精确边界。

## 2. 规格与实测逐项对照

“通过”表示表中列出的固定输入在相应测试层断言成立。“部分”表示仍缺场景内的关键观测。“未覆盖”表示没有直接对应的动态断言。“环境限制”表示整项依赖当前缺失的运行环境。“未通过”用于直接断言与规格相反，本表没有此类判定，外围运行失败仍列在第 1 节。证据前缀对应各组 results.json。

| 编号 | 规格场景 | 状态 | 已有证据 | 执行边界或缺项 |
| --- | --- | --- | --- | --- |
| S01 | 选择 P1 与 C1 | 环境限制 | `lp:LP_C1.normal` 离线输入能跟踪 | 未联合启动 P1、C1，未观察两个话题或跟踪器实例数 |
| S02 | 正常地图 | 部分 | `gp:P1Map.ValidDamagedRecoveredDeletedRecreated` 正常图 2 节点 1 边 | 尚未比较服务与周期图，见下方续装步骤 |
| S03 | 首次加载失败 | 部分 | `gp:P1Map.InvalidInitialFiles` 覆盖解析失败 | 缺服务响应及 GP 联动 |
| S04 | 拓扑相通但朝向受限 | 通过 | `gp:P1Core.StartYawBoundary` 超限 GP6004 | 仅计算层，单一出边 |
| S05 | 起终点挂接到同一节点 | 通过 | `gp:P1Core.SameNodeAndOffRoad` 同节点 same_mode | 未经服务序列化 |
| S06 | 首次规划失败 | 未覆盖 | 任务 3.2，GP 返回失败不能证明 MB 反馈 21 | 需要 Action 首次规划失败回放 |
| S07 | 在途重规划返回失败 | 未覆盖 | 任务 3.2，`gp:P1Core.ReplanWithWorkingCopy` 只验证搜索 | 需要 MB 原任务及下发状态跨周期快照 |
| S08 | 连续周期使用同一段 | 通过 | `mb:Offline.Cycle` 首发真、同段假、换段真 | 仅下发前字段 |
| S09 | 正常周期的两种结果 | 部分 | `lp:LP.result.planning`、`lp:LP.result.control`、`lp:LP.result.previous_success` | 未观察同一 ROS 周期的双帧时序 |
| S10 | 等待结果超时 | 通过 | `mb:Offline.Cycle` 缺帧实等 501 ms，记录 9 并返回 | 捕获 finish_cycle 调用，未验证总线 |
| S11 | 控制端正常确认分段到达 | 部分 | `lp:LP.feedback.arrived` 和 `mb:Offline.Cycle` 分别验证反馈和切段 | 未串接真实末段反馈与 Action |
| S12 | 必需栅格上下文过期 | 未覆盖 | 任务 4.1，过期感知输入与必需栅格过期属于不同条件 | 缺 0.5 s 两侧的节点时钟与调试消息 |
| S13 | 动态结果无效且基础决策可用 | 通过 | `lp:LP.invalid.keep_base`、`lp:LP.invalid.no_stop` 保持 0.7，不停车 | 仅基础目标可用时 |
| S14 | 横穿预测冲突 | 通过 | `ld:P1Baseline.CrossingWinsOverFollowAndOvertakeThenReleases` 竞争时 STOP 并校验戳 | 合成轨迹和预测 |
| S15 | 近距离跟车 | 通过 | `ld:P1Baseline.FollowUsesBridgeSpeedWhenTargetIdMatches`、`lp:LP.follow.no_raise` | 分别验证 LD 与 LP，未测传输 |
| S16 | 停车后恢复 | 通过 | `ld:P1Baseline.CrossingWinsOverFollowAndOvertakeThenReleases` 连续清空第三周期释放 | 跳过周期另测，不算有效恢复帧 |
| S17 | 来源轨迹已经替换 | 通过 | `lp:LP.dynamic.old_revision` 旧版本缓存 valid 为 0 | 仅路径变更许可判断 |
| S18 | 识别出窄道 | 通过 | `ld:P1Baseline.RealBlockedNarrowSceneSkipsDynamic`、`ld:DynamicGateTest.BothNarrowSourcesGateAndTransitionsClearResults` | 未接真实节点调度 |
| S19 | 通道堵塞 | 通过 | `lp:LP.narrow.geometry_zero`、`lp:LP.narrow.kinematic_zero`、`lp:LP.narrow.intrusion_zero` | 人工输入三类阻断，未验证探测概率 |
| S20 | 通道内丢失更新 | 通过 | `lp:LP.narrow.stale_inside`、`lp:LP.narrow.timeout_zero` | 已激活状态注入，未验证整段驶入 |
| S21 | 正常前进 | 通过 | `lp:LP_C1.normal` 收到 map 轨迹并跟踪，常规指令为 0 | 离线传递，LP 计算返回值由夹具注入 |
| S22 | 暂停或计算失败 | 通过 | `lp:LP.pause.command`、`lp:LP.pause.zero`、`lp:LP.result.failed_zero` | 发布阶段验证，未触发真实求解器故障 |
| S23 | 取消指令首次送达 | 通过 | `lp:LP.cancel.first`、`lp:LP.cancel.second`、`lp:LP.cancel.released` | 单次输入，重复输入会重发 9 |
| S24 | 车辆越过终点进入延长段 | 通过 | `lp:LP.extension.zero`、`lp:LP.extension.length` 剩余 161 点 | 只核对给定延长段和发布条件 |
| S25 | 局部规划未及时返回 | 部分 | `mb:Offline.Cycle` 记录超时，diag 隔离注入 MB/9 后转 DEGRADED | 未观察同一进程的真实心跳和事件 |

## 3. 风险复现表

| 编号 | 可复现输入和结果 | 仍需验证 |
| --- | --- | --- |
| R1 | MB 两次取锁间注入旧控制结果，先读到规划帧序号 8 未到达，后读到控制帧序号 7、0 点。旧帧单独唤醒能推进段 | 真实 DDS 乱序频率、/nav_error_code、两阶段回放 |
| R2 | 单次取消发 9 后发 0，重复输入可再发 9。C1 在 ACTIVE 仅制动，STOPPING 下静止满 1 秒回 9 | Action 与两路取消先后、停稳真值 |
| R3 | 城区实图 20,302 节点、20,824 边，全部双零车道，宽约 3.20–4.899 m。独立 MB 样例双零使路宽和地图元素无效，空数组回退 7 m。旋转栅格 65/99/100 均进入 LD，缺 TF 清空 | 实图 GP 到 MB 点数组传递及 LP 同格对照，不能断定全城区失效 |
| R4 | 地图损坏后 loaded 为假但仍有 2 节点 1 边。删除后清空。GP7002 后 type 11 可沿用历史，未建历史时为 GP2010 | 周期图、MB 首图缓存、点云和跨任务污染 |
| R5 | MB 将 0/1 映为未知/成功，错误 3/4/14/18 均映 0。窄道覆盖速度保留原制动位。LD 孤立样本连续 5 次失败可同时要求恢复且动态 KEEP | 旧帧切路、实际发起重规划时间 |
| R6 | 直线 FOLLOW 目标 0、未置停车位，当前速度 0.3 m/s，LP 首两点约 0.994987 和 0.339117 m/s，C1 首次跟踪油门 0.15 | 需完整计算、闭环车速和恢复验证，无法从该样本推断真实车辆运动 |
| R7 | 已验证偏移函数和反向轨迹被 C1 拒绝，未复现完整左右绕行 | 同路形 obstype 0/1、足迹碰撞、速度门限和错误 4/100 |
| R8 | 注入 MB/9 后 DEGRADED，快照序号增长时完成序号可不变，恢复要求连续 2 秒及至少 4 份快照 | 真实计时分布、慢服务、目标切换和暂停恢复 |

另存三条回归对照。GP 过滤 B 后 5 次返回 C 位置配 B 的 ID。普通请求转角 1.570001 rad 报 GP6003，经 B 的 40 请求成功。MB 合并 16 点后停车、等待、交叉检查各剩 15 点，定位区剩 14 点，七组数组仍等长。窄道和月台在 0.349、0.350、0.351 m 的速度分别为 0.1、0.875、0.3 m/s，等号处取本样本通用路径速度。

## 4. 暂停位置与下次续做

1. Windows 已批准管理员请求。DISM 启用 WSL 和 VirtualMachinePlatform，均返回 3010。重启前内核 MSI 返回 1603，服务尚未生效。未自动重启。Ubuntu 尚未导入，Docker 尚未安装，ROS 镜像未加载。脚本静态语法已核对，续装入口实跑停在 3010。
2. 本机资料保存在 `D:\P1-ROS`。Ubuntu 22.04.5 rootfs 已核对官方 SHA-256，微软内核包签名有效。ROS Humble 基础镜像 10 层均核验，`downloads\ros-humble.tar` 摘要 `e8bcf52c607bc8fa88fff1bcbe6a7b1dec92796ba01ddf44214a3bbc50684f11`。原始安装日志在 logs。Windows 便携 LLVM、GoogleTest、测试构建和城区地图来源缓存在 `D:\kiki-p1-tools`。
3. 下次手动重启后从 `D:\P1-ROS\Continue-P1.cmd` 继续。入口需要时请求内核安装授权，导入 P1-Humble 到 `D:\P1-ROS\wsl\P1-Humble`，在该发行版内准备 Docker 和 ROS 依赖，运行通信冒烟、分离构建、测试、消费端和地图对照。仍需网络下载依赖。脚本和镜像保存在本机，未提交入仓。检查 logs 下各步骤退出码及 map-probe.json，构建保存在 Linux /var/local/p1-runs。续装脚本不覆盖 TAD Sim 或全部业务回放。
4. `inputs\source.tar` 为固定提交的 P1 和 S/vehicle/t100.yaml，已确认 534 个文件及 LF 脚本，SHA-256 为 `7826178deb66b62d598ec25eac0308da595e4ddbf8693b26c34dea5c105a2d02`。城区 `inputs\effective.json` 为 `c149423c8842fe1ae52b56b24b9304a60ecbeb3ba65c007029db7272a56635c2`。先复核 1.5、1.6、2.1，再补 S06、S07、S12、R1、R3 和 R6。基线复测与重构候选使用各自输出目录，保留本轮结果，先核对参数、输入摘要和源码切片行号。
5. 在仓库根目录运行 `python -B -X utf8 openspec/changes/baseline-p1-planning/evidence/audit.py` 可校验当前文件摘要、结果计数、场景名称、显式用例引用及风险编号。该脚本只核对已知范围，不能证明没有未列出的运行行为。工作区换行变化也会影响摘要。仅在有意更新基线时使用 `--write`。
