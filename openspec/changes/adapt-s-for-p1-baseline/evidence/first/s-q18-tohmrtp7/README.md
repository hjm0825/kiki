# Q18 第三轮复测

三场景均从新副本生成和重开，使用同一综合测试场、单 T100 车头、P1.0.0、C1.0.0 和 50 ms 步长。下表时刻均为仿真秒。录制在本机 `S/runs/s-q18-tohmrtp7/tad-sim/runs/<运行编号>`。[原库保护和副本指纹](archive.json)与[发车前场景核对](presets.json)可单独复查。

| 场景与运行编号 | 主车实测与行为结论 | 原始消息与实测链路 |
|---|---|---|
| [A 直行](desktop/q18-首测A直行.json) `4f25a123028290078e61b94bc2979efe` | 2.20 派发，2.55 起步。89.75 到达，90.75 停稳，终点误差 0.0137 m。无意外停车，峰值 1.07593 m/s | [实测与扫掠](A-trace.json) · [ROS](A-wire.json) · [关键帧](A-chain.json) · [审计](A-audit.json) |
| [B 左绕](desktop/q18-首测B左绕.json) `b3eb446f42a8c3c423ff7fe7db533e4d` | 2.20 派发，2.55 起步。持续停车，未借道、未越障、未回归、未到达。按真实路界与显式许可判 P1 绕行失败 | [实测与扫掠](B-trace.json) · [ROS](B-wire.json) · [关键帧](B-chain.json) · [审计](B-audit.json) |
| [C 清障](desktop/q18-首测C清障.json) `58a6af75d8a2b31eb8becff34152b87e` | 2.15 派发，2.75 起步。停车等待、清障后自行恢复。97.90 到达，98.90 停稳，终点误差 0.0114 m | [实测与扫掠](C-trace.json) · [ROS](C-wire.json) · [关键帧](C-chain.json) · [审计](C-audit.json) |

## B 为什么停车

1. 19.05 尚无目标，19.10 近端入界，出现 1 个目标、101 个静止预测点、42 个点云点和 41 个占用格。move_base 同步转发目标和栅格。LP 首个非空回调日志为 42 点。LD 首个留存的有目标调试标记序号 172，源样本及接收时间 19.35，在 19.40 的录制帧可见。P1 将带预测的零速障碍标记为动态。
2. [制动前后原始记录及日志行号](B-braking.json)显示 LD 窄通道检测在局部切片算得 0.125 m，报告不可通行。LP 进入 HOLD_STOP。24.05 的控制阶段结果序号 220、错误码 0，同时间戳的轨迹带停车标记，24.10 被记录。同期 LD 行为有效位为假，不能单凭行为文本认定其为有效停车命令。
3. 24.15 的同序 C1 报告 470 为 planner_stop，实际制动 1，减速度 −3 m/s²。24.45 实速归零，25.45 停稳，后轴 s=29.20023 m。至末帧 3,352 个低速帧无拒控。整车扫掠距障碍下界 18.03177 m。真实左余宽 3.5 m、右余宽 0.5 m。局部切片结果与道路剩余宽度含义不同。
4. 182.20 [总时限提示](desktop/首测总时限-b3eb446f.png)，[手动停止驱动记录](desktop/q18-stop-b3eb446f.json)在 182.40 读到提示。191.95 接收停止请求，192.00 SDK 正常完成最后一步。档案 complete，任务 timeout。停车归因依据为输入、规划、控制与车辆响应，超时只记录任务结果。

## C 如何清障

19.25 近端入界，四路同帧出现 1 个目标、101 个静止预测点、122 个点云点、121 个占用格。首个留存的 LD 有目标标记源时刻 19.35。24.25 C1 序号 508 报告 planner_stop，实速从 1 降到 0.85 m/s。24.55 进入低速，25.55 确认停稳，整车净距下界 18.07957 m。

[暂停请求](desktop/q18-freeze-58a6af75.json)在 27.35 发起。[冻结期间](desktop/首测暂停-58a6af75.png)墙钟采样相隔 2.102 秒，均为 28.15。28.20 恢复，至 28.35 有 4 帧墙钟过期或续租确认，仅发生在等待期间。28.40 已准控，C1 当帧仍报告 no_task_lease，随后恢复规划停车。30.50 路障仍在。30.55 触发、下发删除、管理方生效、SDK 观测、四路转空及 move_base 目标和占用格转空均在同一步。LD 首个留存的转空标记源时刻 30.95，31.00 观测到。31.05 C1 序号 960 跟踪，31.20 实速超过 0.05 m/s。

## 共用口径及缺证影响

* A、B、C 的 P1 内部宽度回读分别为 875、1,899、1,085 条，均为左 3 m、右 0 m，两侧换道标志均为真。三者独立方向授权均未通过。行为仅按已确认的 Q18 范围判定。试跑中须逐条件重验同向左借道，正式范围另审。
* 原生天气各缺第 0 帧，其后均有效。move_base 栅格和目标转发旁路观测分别缺开头 15/16、16/16、9/12 帧，最晚至 0.75，早于任务派发。S 发出的四路原始感知均逐帧解码。LP 回调日志为低频抽样，LD 调试标记有间隔，不从 S 自订阅推断 P1 逐帧收取。
* [B 的 LD 原始日志](B-LD.json)序号 170、[C 的 LD 原始日志](C-LD.json)序号 172 均早于上文首次留存的有目标可视化标记。两者均收到 1 个目标和 101 个预测点，剔除 100 个重复点，因投影端点钳制跳过该目标，动态分支保持 KEEP。19.35 只代表所取标记，不能当作最早接收时刻。动态分支当时保持与后续窄通道判停分开记录。
* C 有 24 条准控指令未在本帧匹配到同序 tracker 状态。[跨帧核对](C-late.json)按代次、任务、序号找到 23 条晚 50–200 ms 记录的 planner_stop。30.55 的 947 在 30.65 可见，29.70 的 907 仍缺，未用最近状态代替。该帧控制请求、执行回执、实速和世界证据齐全，清障计时不依赖 tracker。停车和恢复起点均有同序报告。三次均保留 /system/logger 的消息类型加载错误，未用该话题证明响应。
* [前两轮](../README.md)出现行进中墙钟拒控。S 只提取规划结果匹配所需字段，保留原文，不变更 P1、C1 和控制时限。本轮无行进中拒控，均只派发一次，下一步收到控制阶段曲线回执。第一轮 B 中断档案未改写。

## Q18.7 七项平台检查

以下链接按场景列出运行号、帧和取证文件的 SHA-256。文件路径以本页所在目录为基准。事件执行只适用于 C。[准入索引](campaign-evidence/admission.json)只涵盖首测平台能力。

| 项目 | 适用场景及结果 | 通过依据与复测范围 |
|---|---|---|
| 地图与场景 | [A](campaign-evidence/A-1.json) · [B](campaign-evidence/B-1.json) · [C](campaign-evidence/C-1.json) 通过 | 地图服务与发布图一致。100 m 双车道，左界 +4.5 m，右界 −1.5 m，显式允许向左借道。障碍近端与初始车头相距 37.232 m，C 全幅占道。整车扫掠均无越界和碰撞。独立授权缺口见上文 |
| 主车配置 | [A](campaign-evidence/A-2.json) · [B](campaign-evidence/B-2.json) · [C](campaign-evidence/C-2.json) 通过 | SDK 重置测量与 T100 配置相符。每次读回 410 项参数，无差异。规划路径、LP 输入限速 1.5 m/s，LP 采用 1.0 m/s，未改车型最大速度 |
| 感知输入 | [A](campaign-evidence/A-3.json) · [B](campaign-evidence/B-3.json) · [C](campaign-evidence/C-3.json) 通过 | A 全程为空。B 前 382 帧、C 前 385 帧未提前暴露目标。前 25 m、后 5 m、左右各 10 m，开启物理遮挡，20 Hz。B、C 分别从 19.75 和 19.40 出现未知格。运动预测未提前透露清障 |
| 算法交互 | [A](campaign-evidence/A-4.json) · [B](campaign-evidence/B-4.json) · [C](campaign-evidence/C-4.json) 通过 | 逐帧各有一条执行回执，分别有 1,749、3,794、1,909 帧准控。按代次、任务、序号、源时戳与执行量核对。复算速度误差为零，步距误差小于 10⁻¹² m。墙钟及缺配影响见上文 |
| 事件执行 | [C](campaign-evidence/C-5.json) 通过 | 低速连续 1 秒后停稳，冻结不累计，另等 5 秒。独立核验管理方、SDK 世界、感知转空和重新起步 |
| 数据录制 | [A](campaign-evidence/A-6.json) · [B](campaign-evidence/B-6.json) · [C](campaign-evidence/C-6.json) 通过 | 完整锁定 1,816、3,841、1,979 帧，共 7,636 帧，分块审计均为 verified。启动期、非支持话题和迟到情况见上文。B 提示后停止保留完整末步 |
| 历史回放 | [A](campaign-evidence/A-7.json) · [B](campaign-evidence/B-7.json) · [C](campaign-evidence/C-7.json) 通过 | 新副本从归档重开，分别定位 6、8、9 次。核对主车与路障模型、感知小窗、决策、曲线和本帧原始 AppliedControl。回拖 C 至清障前重新出现路障。[原库与录制复核](replay.json) |

## 回放与复现

第一次回拖到 31.20 时，[旧请求覆盖曲线](desktop/当前原生视图.png)。修复缓存命中时的请求失效处理后，在 `/tmp/s-q18-s5f32rq5` 只复制已保存的 maps、runs、scene-snapshots、sites，未再发车。[31.20 复测](replay/首测回放-58a6af75-31200.png)恢复同步。使用全局路线和缩小后的感知小窗。

* [A 六次定位](replay/q18-replay-4f25a123-2550,50000,8.json) · [巡航](replay/首测回放-4f25a123-50000.png) · [停稳](replay/首测回放-4f25a123-90750.png)
* [B 八次定位](replay/q18-replay-b3eb446f-19050,19100,.json) · [首次可见](replay/首测回放-b3eb446f-19100.png) · [规划停车](replay/首测回放-b3eb446f-24150.png) · [总时限](replay/首测回放-b3eb446f-182200.png)
* [C 九次定位](replay/q18-replay-58a6af75-19200,19250,.json) · [移除前](replay/首测回放-58a6af75-30500.png) · [移除后](replay/首测回放-58a6af75-30550.png)

在仓库根目录运行下列只读检查。完整实录保留在本机，外部副本需同时带上实录与本目录下的 campaign-evidence。运行时将 campaign-evidence 放在对应的 tad-sim 目录下。原始场景库不装入首测记录。

```bash
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=S:S/maps:S/tools/tad_sim
S/venv/bin/python -c "from pathlib import Path; from campaign_gate import review_platform; print(review_platform(Path('S/runs/s-q18-tohmrtp7/tad-sim')))"
node S/tools/tad_sim/desktop/test-analysis.mjs
```

2026-12-21 按[首测复算方法](../README.md#复算方法)本机回归 388 项通过，耗时 91.81 秒。乱序测试在修复前复现曲线失配，修复后通过。19 份依据的关联文件指纹均匹配，实际运行 review_platform 返回 `a88431532924e73079d025e6018f350bf539f71e91d8d88327f78f3c8e1a9585`。仅准许进入 27 组试跑准备，未审定正式采集。
