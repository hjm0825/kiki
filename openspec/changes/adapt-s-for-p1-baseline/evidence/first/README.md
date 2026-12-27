# Q18 首测实录

当前结论与分项证据见[第三轮复测](s-q18-tohmrtp7/README.md)。首轮和第二轮问题样本保留原始状态。

## 首轮

原生桌面使用独立目录 `/tmp/s-q18-c651kabz`，ROS 域 71，只有 T100、P1.0.0、C1.0.0。三个场景在同一场地[生成并重开](presets.json)。仿真时间以下均按秒，位置按右车道中心线和后轴中心。道路左界 +4.5 m、右界 −1.5 m，允许向左借道。

### A 直行

运行 `4d9da39e4bc8c97cc2b677d96c1a9756`。[实测与扫掠复算](A-trace.json)、[原始 ROS 与算法日志](A-wire.json)、[档案审计](A-audit.json)。

* 2.20 派发，5.90 起步，96.85 到达，97.85 满 1 秒停稳。终点误差 0.008 m，实速峰值 1.0894 m/s，无碰撞和越界。两条车道的道路限速均为 1.5 m/s，地图服务与发布结果一致，GP 路径及 LP 输入均携带 1.5。LP 的配置上限与实际采用值均为 1.0，轨迹目标峰值 1.0。未更改车辆最大速度。
* 冻结参数读回 410 项一致。1,958 帧对应 1,958 条执行回执，1,801 帧获准控制，逐条核对场景、任务、指令序号、源时戳及油门、制动和转向。部分帧无同序 tracker 报告或有效轨迹配对，原文可查，不能用最近一条推定。感知四路全程为空。P1 内部左右宽度 3/0 m，左右换道标志均为真。独立授权未通过。
* 84.00–84.10、86.00–86.20 两段行进中共 8 帧发生墙钟过期或续租确认并拒控，保护制动。86.55–88.25 处于低速，距终点约 2.36 m，35 帧中 20 帧拒控。保留首次到达与停车事实，暂不采用本轮效率或平顺性，须独立复测。
* 档案校验无损坏或断帧。原生天气第 0 帧缺失，此后 1,957 帧有效。P1 转发栅格前 15 帧、转发目标前 20 帧无旁路观测，均早于派发。原始记录保留 `/system/logger` 类型加载错误，未用其证明算法响应。
* [编辑](desktop/首测A直行-编辑.png)、[导航](desktop/首测A直行-导航.png)、[发车](desktop/q18-首测A直行.json)、[实况](desktop/首测A直行-实况-4d9da39e.png)、[起步](desktop/首测回放-4d9da39e-5900.png)、[保护制动](desktop/首测回放-4d9da39e-84000.png)、[停稳](desktop/首测回放-4d9da39e-97850.png)。[五帧回放](desktop/q18-replay-4d9da39e-5900,84000,8.json)同时核对三维位置、感知小窗、决策、曲线和本帧原始 AppliedControl，末尾倒拖回 2.25 秒。8.4 的实跑和取证已完成，受墙钟影响的表现待 8.7 复测。

### B 左绕

运行 `33235c89024d44ce2327707b972834a2`。[首次制动前后原始帧和带行号的 LP、LD 日志](B-braking.json)。

* 2.20 派发，2.50 起步。18.30 无目标、预测、点云及占用。18.35 后轴 s=24.02186 m，障碍近端首次入界，1 个目标、101 个静止预测点、42 个点云点、41 个占用格。move_base 转发栅格与目标源时刻均为 18.35，LD 调试快照序号 598 在 S 的 18.40 帧可见，源样本与接收时间均为 18.35。LP 非空点云回调打印 42 点，低频日志不证明每帧回调。
* 障碍零速度，P1 的 move_base 因预测非空给出动态标志。P1 内部宽度 3/0 m。LD 将本地可用宽度算为 0.175 m，报告窄通道不可过，未生成可信入口。真实左余宽为 3.5 m。23.15 对应的 LP 日志转入 HOLD_STOP，首条控制结果序号 802、错误码 0。保留 LD 有效性字段，不能把随后出现的错误码倒推作首次制动原因。
* 23.35 的 C1 同序报告 1634 给出 planner_stop、目标速度 0，制动 1，实际减速度 −3 m/s²。23.65 实速归零，24.65 低速满秒，s=29.13853 m。2.35 至 24.65 的 447 帧均获准控制。后续墙钟异常另列。
* [回读](B-trace.json)中首次续租确认在 69.25，首次墙钟过期在 69.40，均发生在停稳后。全程整车扫掠至障碍净距下界 18.09347 m。未绕出、未越障、未回归、未到达。B 的 P1 行为未满足绕行要求。[七帧 ROS 抽核](B-sample.json)确认静态道路左右换道标志均为真，独立授权未通过。
* [编辑](desktop/首测B左绕-编辑.png)、[导航](desktop/首测B左绕-导航.png)、[实况](desktop/首测B左绕-实况-33235c89.png)、[六帧回放](desktop/q18-replay-33235c89-18300,18350,.json)、[停车指令](desktop/首测回放-33235c89-23350.png)。回放读取的世界路障模型可见标志为真，尺寸 2×2×1 m，位置误差为零。首轮默认跟车视角可能被决策面板遮挡，复测改用全局路线视角。
* 182.20 [总时限提示](desktop/q18-stop-33235c89.json)，窗口处于隐藏状态，恢复显示后在 194.20 手动停止。[审计](B-audit.json)覆盖 3,885 帧。原档状态为 interrupted，排除在准入之外。已修改后续手动首测的停止回执，在新副本复测。仅总时限提示后明确点击停止且 SDK 正常完成最后一步，可完整归档为 timeout。未改写本轮状态。

[原库保护摘要与独立副本指纹](archive.json)。首轮原始目录为 `S/runs/s-q18-c651kabz/tad-sim/runs/<运行编号>`。该目录由 Git 忽略，仅在本机保留。地图、快照和实录已按相对路径及文件内容逐项比对，原库八组摘要及仿真服务清单与运行前一致。

## 第二轮 C 清障

独立副本 `s-q18-dcoctds7`，运行 `c2f09ecf96a255ea27053d5b1c8a4ad8`。[保存重开](s-q18-dcoctds7/presets.json)、[实速与扫掠](s-q18-dcoctds7/C-trace.json)、[ROS 回读](s-q18-dcoctds7/C-wire.json)、[录制审计](s-q18-dcoctds7/C-audit.json)、[另存路径及保护摘要](s-q18-dcoctds7/archive.json)。

* 2.15 派发，2.45 起步。18.30 四路首次可见，move_base 同步转发 121 个占用格和 1 个目标的 101 个预测点。首个留存的 LD 有目标快照源时刻为 18.35。P1 内部左 3 m、右 0 m，两侧换道均为真，独立授权未通过。410 项参数一致。
* 21.20 首次低速，22.90 首次确认停稳，之后再次移动。最终一轮低速从 29.50 连续到 30.50 确认。32.30 请求暂停，[暂停前后](s-q18-dcoctds7/desktop/q18-freeze-c2f09ecf.json)墙钟间隔 2.103 秒，均为 32.55，恢复首帧 32.60。35.45 仍有路障，35.50 下发删除 18 号实体，管理方生效、SDK 世界读回、四路感知及 move_base 转空均在该步。首个留存的 LD 空快照源时刻 35.60，在 35.65 观测到。35.90 重新起步，113.25 到达，114.25 停稳，终点误差 0.0153 m。
* [八次回放定位](s-q18-dcoctds7/desktop/q18-replay-c2f09ecf-29500,30500,.json)核对清障前后及倒拖。主图路障由 1 变为 0，倒拖恢复为 1。小窗默认纵向只显示前方约 18 m，停车点无法看全目标，复测需缩小显示。归档 complete，2,286 帧逐帧各有一条 AppliedControl，2,078 帧准控。转发栅格与目标最初 15 和 16 帧未留旁路证据，均早于派发。
* 8.6 已实测清障及暂停时序。20.80 首次行进中拒控，接近路障及后段行驶均受墙钟影响，合计 23 帧行进中拒控。保留原样本，8.7 不采用其停车表现。抽取 0–70 秒每 500 ms 帧内的 272 条规划结果，比较 ROS 完整解码和 S 对匹配字段的只读提取，全部一致，合计耗时分别 10.825 和 0.055 秒。每条 1,762 个路径点，原始 CDR 仍完整录制。

## 复算方法

2026-12-21 首轮结束后，沙箱内 380 项通过、8 项受回环端口和文件权限限制。本机按下列命令完整复跑，388 项通过，耗时 91.79 秒。OpenSpec 严格校验通过。新增归档逻辑、全局路线与小窗图层选择仍需独立桌面复测。

```bash
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim S/maps S/adapter S/tools/tad_sim/probes/check_join.py --disable-warnings --tb=short
```

从仓库根目录运行。下列命令只读已结束的实录，`RUN` 指向某一编号的完整运行目录。

```bash
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=S:S/maps:S/tools/tad_sim
S/venv/bin/python S/tools/tad_sim/first_trace.py "$RUN"
source /opt/ros/humble/setup.bash
prefix="$PWD/S/runs/tad-sim/modules/P1_Planning/install"
COLCON_CURRENT_PREFIX="$prefix" source "$prefix/local_setup.bash"
/usr/bin/python3 S/tools/tad_sim/probes/first_wire.py "$RUN"
```

原始场景及算法库保持原位。每轮用 [isolated.stage](../../../../../S/tools/tad_sim/probes/isolated.py) 新建副本，复制 S/start.sh，单独设置 HOME、XDG_RUNTIME_DIR、TMPDIR、ROS_LOG_DIR、ROS_DOMAIN_ID 和 ROS_LOCALHOST_ONLY。在副本启动 `./S/start.sh --debug-port 8791`，调用 [first_presets.py](../../../../../S/tools/tad_sim/probes/first_presets.py) 后，用 [verify.mjs](../../../../../S/tools/tad_sim/desktop/verify.mjs) 执行 `q18 场景名`。C 在接近前启动 `q18-freeze 运行编号`，持续停车的手动首测用 `q18-stop 运行编号` 等到总时限提示再点击停止。结束后用 `q18-replay 运行编号 逗号分隔的仿真毫秒`。退出副本再比对原库保护摘要。
