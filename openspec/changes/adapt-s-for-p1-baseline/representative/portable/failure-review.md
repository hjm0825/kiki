# P1 失败与平台时序复核

> [Git 交付说明](../../README.md)。本页源自 `failure-review.md`。原始摘要、命令和路径以采集机为准，标注“采集机”的材料须在原目录查阅。

关闭副本 `s-q11-hqhb4u4e`。对应[失败用例](reports/失败用例.json.gz)与[基线版本](reports/基线版本.json.gz)。共核对 584 份锁定录制的 14,206 个适用指标，另有 5,066 项按场景不适用。失败用例清单含原始 255 次、诊断 140 次、补测 48 次。

原始失败清单含 [3943 执行中断](review.html#slot=3943)。锁定前缀止于 51,550 毫秒，缺少 51,600 毫秒末帧，未给出指标或回放判定。关联补测 [4268](review.html#slot=4268) 独立保留。
原始失败清单含 [3945 执行中断](review.html#slot=3945)。锁定前缀止于 36,150 毫秒，缺少 36,200 毫秒末帧，未给出指标或回放判定。关联补测 [4276](review.html#slot=4276) 独立保留。
补测失败清单含 [4276 执行中断](review.html#slot=4276)。锁定前缀止于 38,100 毫秒，缺少 38,150 毫秒末帧，未给出指标或回放判定。关联补测 [4277](review.html#slot=4277) 独立保留。

## 有效且触发的原始样本

以下三表只统计平台通过、无条件漂移且触发的 253 个原始位置。同一位置可同时有任务失败、性能超限等多项问题。场景义务有完整回执也不表示六维达标。未测位置和全量分母见[逐类对账](category-review.md)。

| 专项 | 样本 | 总判失败 | 任务失败 | 义务已证实 | 安全事件 | CPU 超限 | 加加速度超限 | 规划 P95 超限 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S01 单静态障碍物 | 107 | 107 | 4 | 8 | 0 | 105 | 107 | 107 |
| S02 多静态障碍物 | 18 | 18 | 0 | 0 | 0 | 18 | 18 | 18 |
| S03 窄通道 | 28 | 28 | 0 | 0 | 0 | 28 | 28 | 23 |
| S04 动态交通 | 42 | 42 | 0 | 6 | 0 | 40 | 39 | 16 |
| S05 Traffic区域许可 | 15 | 15 | 0 | 0 | 0 | 15 | 15 | 0 |
| S06 月台 | 18 | 18 | 0 | 0 | 0 | 18 | 18 | 5 |
| S07 obs_check | 5 | 5 | 0 | 0 | 0 | 5 | 5 | 3 |
| S08 持续阻塞 | 4 | 4 | 0 | 0 | 0 | 4 | 4 | 2 |
| S09 故障恢复 | 16 | 16 | 0 | 0 | 0 | 16 | 13 | 2 |

### 正式判定首要原因

每个总判失败的位置只计一次。首要原因按正式判定顺序确定，未必最早发生。

| 报告原文 | 位置数 | 示例 |
|---|---:|---|
| cpu_pct 未达标 | 247 | [11](review.html#slot=11)、[12](review.html#slot=12)、[13](review.html#slot=13) |
| 障碍已转发，规划停车至观察结束，未完成规定通行 | 4 | [1](review.html#slot=1)、[2](review.html#slot=2)、[8](review.html#slot=8) |
| jerk 未达标 | 2 | [3004](review.html#slot=3004)、[3005](review.html#slot=3005) |

### 按指标复算

可判数为通过与失败之和，缺证只含适用但无有效数值的项。方向和门限来自冻结版本。极值只在未达标项中选取，链接打开位置，时间为仿真毫秒。

CPU 和常驻内存只测规划 SDK 进程。CPU 百分比取相邻采样的进程 CPU 时间增量与单调时钟间隔之比乘以 100，100% 对应一个逻辑核。首帧没有前一采样。峰值可以超过 100%，不能据此推算整机占用或 P1 内部计算量。

规划与控制按每次实跑分别计算。将协调器记录的模块单步耗时升序排列，P95 取第 ⌈0.95×N⌉ 位，P99 取第 ⌈0.99×N⌉ 位。N 为该模块实际调度次数。末步保留实际执行耗时，排除结束反馈。末步未调度控制时，控制少一个样本。规划耗时包含墙钟同步、调度和录制开销。门限判断保留原值，版本比较的波动容差不用于放宽门限。

| 指标 | 达标要求 | 可判 | 未达标 | 缺证 | 最不利值 · 位置 / 时刻 |
|---|---|---:|---:|---:|---|
| 规划 SDK 进程 CPU 峰值 | ≤100 % | 253 | 249 | 0 | 121.7083 · [34](review.html#slot=34) / 1550 |
| 加加速度 | ≤10 m/s³ | 253 | 247 | 0 | 69 · [32](review.html#slot=32) / 21700 |
| 规划耗时 P95 | ≤60 ms | 253 | 176 | 0 | 151 · [2269](review.html#slot=2269) / 78900 |
| 规划耗时 P99 | ≤100 ms | 253 | 26 | 0 | 211 · [2](review.html#slot=2) / 80600 |
| 规划平均耗时 | ≤50 ms | 253 | 18 | 0 | 81.496946 · [2269](review.html#slot=2269) / 90000 |
| 规划最大耗时 | ≤500 ms | 253 | 9 | 0 | 1676 · [8](review.html#slot=8) / 181600 |
| 完成率 | ≥100 % | 18 | 4 | 0 | 0 · [1](review.html#slot=1) / 182300 |
| 平均速度 | ≥0.5 m/s | 12 | 4 | 0 | 0.10628401 · [2](review.html#slot=2) / 182350 |
| 错误决策 | ≤0 次 | 3 | 3 | 250 | 1 · [3406](review.html#slot=3406) / 24500 |
| 加速度 | ≤3 m/s² | 253 | 0 | 0 | — |
| 到达误差 | ≤0.3 m | 46 | 0 | 0 | — |
| 越界 | ≤0 次 | 253 | 0 | 0 | — |
| 最小净距 | ≥0.1 m | 129 | 0 | 0 | — |
| 碰撞 | ≤0 次 | 253 | 0 | 0 | — |
| 控制最大耗时 | ≤50 ms | 253 | 0 | 0 | — |
| 控制平均耗时 | ≤5 ms | 253 | 0 | 0 | — |
| 控制耗时 P95 | ≤10 ms | 253 | 0 | 0 | — |
| 控制耗时 P99 | ≤20 ms | 253 | 0 | 0 | — |
| 控制超时 | ≤0 % | 0 | 0 | 253 | — |
| 曲率变化 | ≤0.05 1/m | 250 | 0 | 3 | — |
| 绕行距离 | ≤10 m | 0 | 0 | 0 | — |
| 总耗时 | ≤180 s | 12 | 0 | 0 | — |
| 无效停车 | ≤0 次 | 0 | 0 | 253 | — |
| 横向加速度 | ≤1 m/s² | 253 | 0 | 0 | — |
| 规划超时 | ≤0 % | 0 | 0 | 253 | — |
| 恢复成功率 | ≥100 % | 3 | 0 | 20 | — |
| 响应时间 | ≤500 ms | 0 | 0 | 253 | — |
| 常驻内存 | ≤512 MiB | 253 | 0 | 0 | — |
| 转向抖动 | ≤3 ° | 253 | 0 | 0 | — |
| 切换次数 | ≤1 次 | 0 | 0 | 0 | — |
| 违规通行 | ≤0 次 | 26 | 0 | 7 | — |
| 等待时间 | ≤10 s | 0 | 0 | 12 | — |
| 错误恢复 | ≤0 次 | 0 | 0 | 16 | — |

## 全部实录的安全事件

按正式记录逐项查找碰撞、越界、违规通行和错误恢复，含附加运行及平台证据不足的记录。未检出事件并不能排除未测条件或缺证区间的风险。

未检出上述已记录的安全事件。

## 代表集新增实录的长等待

位置 103 关闭后，新增 403 份录制中，协调器有 119 个常规步耗时超过 500 ms。这里统计有下一帧可核对的常规步，结束包单列。模块超时率需要逐周期明确标志，缺标志时保留缺证，不能从长等待次数、耗时分位数或任务观察时限推算。下表列对应模块和下一帧控制，速度单位为 m/s，时刻与耗时单位为 ms。运动判断检查相邻帧任一车速绝对值是否大于 0.05 m/s。等待采样与长时步骤可重合，不能据此确定因果。控制保护区间及同条件对照见[逐类对账](category-review.md)。

| 位置 | 仿真时刻 | 总耗时 | 最耗时模块及耗时 | 相邻帧速度 | 下帧控制 | 同期等待采样 |
|---|---:|---:|---|---|---|---|
| [256](review.html#slot=256) 原始 | 34250（采集机） | 814 | Enviroment 763 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [258](review.html#slot=258) 原始 | 2300（采集机） | 751 | P1_Planning 749 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [408](review.html#slot=408) 原始 | 22900（采集机） | 501 | Enviroment 455 | 0.000 → 0.000 | 接收 | do_get_write_access、folio_wait_bit_common |
| [484](review.html#slot=484) 原始 | 116500（采集机） | 1228 | Enviroment 1212 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [587](review.html#slot=587) 原始 | 25750（采集机） | 648 | Enviroment 595 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access |
| [607](review.html#slot=607) 原始 | 17200（采集机） | 540 | Enviroment 489 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [609](review.html#slot=609) 原始 | 52550（采集机） | 2078 | Traffic 2029 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [654](review.html#slot=654) 原始 | 69050（采集机） | 2014 | Traffic 1966 | 0.119 → 0.000 | 运动中拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4115](review.html#slot=4115) 诊断 | 19300（采集机） | 965 | Traffic 914 | 1.000 → 0.850 | 运动中拒控 | __lock_buffer、jbd2_log_wait_commit |
| [4116](review.html#slot=4116) 诊断 | 18300（采集机） | 2960 | Traffic 2908 | 1.001 → 0.851 | 运动中拒控 | __lock_buffer、jbd2_log_wait_commit |
| [4117](review.html#slot=4117) 诊断 | 86650（采集机） | 1949 | Traffic 1897 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4118](review.html#slot=4118) 补测 | 20050（采集机） | 888 | Enviroment 840 | 1.003 → 0.853 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [4119](review.html#slot=4119) 补测 | 20050（采集机） | 2031 | Enviroment 1980 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [4120](review.html#slot=4120) 补测 | 17200（采集机） | 2151 | Enviroment 2102 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [975](review.html#slot=975) 原始 | 79150（采集机） | 644 | Traffic 621 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [4125](review.html#slot=4125) 诊断 | 18100（采集机） | 3281 | Traffic 3239 | 1.001 → 0.851 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [4126](review.html#slot=4126) 诊断 | 20050（采集机） | 1876 | Enviroment 1824 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [4127](review.html#slot=4127) 诊断 | 14350（采集机） | 2542 | Enviroment 2490 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4128](review.html#slot=4128) 诊断 | 18400（采集机） | 5554 | Traffic 5508 | 1.001 → 0.851 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [4129](review.html#slot=4129) 补测 | 39850（采集机） | 4232 | Traffic 4188 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [1066](review.html#slot=1066) 原始 | 14350（采集机） | 3396 | Enviroment 3351 | 1.008 → 0.858 | 运动中拒控 | __lock_buffer、__wait_on_buffer |
| [4131](review.html#slot=4131) 补测 | 45650（采集机） | 2572 | Enviroment 2529 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [4132](review.html#slot=4132) 诊断 | 48500（采集机） | 1924 | Enviroment 1883 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [4133](review.html#slot=4133) 诊断 | 107050（采集机） | 1307 | Traffic 1264 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4134](review.html#slot=4134) 诊断 | 2250（采集机） | 676 | P1_Planning 673 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [4135](review.html#slot=4135) 诊断 | 31400（采集机） | 864 | Enviroment 826 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4137](review.html#slot=4137) 诊断 | 48450（采集机） | 3993 | Traffic 3952 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、do_get_write_access |
| [4137](review.html#slot=4137) 诊断 | 51350（采集机） | 772 | Enviroment 730 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [4138](review.html#slot=4138) 诊断 | 200（采集机） | 647 | Traffic 634 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [1246](review.html#slot=1246) 原始 | 107450（采集机） | 1505 | Traffic 1424 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [1247](review.html#slot=1247) 原始 | 20050（采集机） | 3010 | Enviroment 2944 | 1.016 → 0.866 | 运动中拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [4142](review.html#slot=4142) 诊断 | 17200（采集机） | 1762 | Enviroment 1693 | 1.001 → 0.851 | 运动中拒控 | __lock_buffer、do_get_write_access、folio_wait_bit_common |
| [4142](review.html#slot=4142) 诊断 | 28550（采集机） | 739 | Enviroment 695 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4144](review.html#slot=4144) 诊断 | 31400（采集机） | 659 | Enviroment 582 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [4146](review.html#slot=4146) 诊断 | 2250（采集机） | 596 | P1_Planning 593 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [4147](review.html#slot=4147) 补测 | 39950（采集机） | 1964 | Enviroment 1910 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access |
| [1426](review.html#slot=1426) 原始 | 34250（采集机） | 1346 | Enviroment 1284 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer |
| [1428](review.html#slot=1428) 原始 | 16550（采集机） | 2276 | Traffic 2247 | 1.002 → 0.852 | 运动中拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [4149](review.html#slot=4149) 诊断 | 65550（采集机） | 1992 | Enviroment 1961 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [4154](review.html#slot=4154) 诊断 | 28550（采集机） | 2108 | Enviroment 2052 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [1430](review.html#slot=1430) 原始 | 48500（采集机） | 1992 | Enviroment 1953 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [1516](review.html#slot=1516) 原始 | 37100（采集机） | 3148 | Enviroment 3083 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [1518](review.html#slot=1518) 原始 | 2200（采集机） | 507 | P1_Planning 504 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [4203](review.html#slot=4203) 补测 | 50000（采集机） | 15213 | P1_Planning 15210 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common、jbd2_log_wait_commit |
| [4203](review.html#slot=4203) 补测 | 50400（采集机） | 1830 | P1_Planning 1827 | 0.000 → 0.000 | 低速或停稳时拒控 | folio_wait_bit_common |
| [1555](review.html#slot=1555) 原始 | 62100（采集机） | 2489 | Traffic 2437 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit、wait_transaction_locked |
| [1556](review.html#slot=1556) 原始 | 1650（采集机） | 1096 | P1_Planning 1093 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [1556](review.html#slot=1556) 原始 | 85450（采集机） | 890 | Enviroment 854 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [1560](review.html#slot=1560) 原始 | 68400（采集机） | 3825 | Enviroment 3768 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [1562](review.html#slot=1562) 原始 | 5200（采集机） | 696 | Traffic 648 | 0.446 → 0.296 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [4157](review.html#slot=4157) 补测 | 54150（采集机） | 1653 | Enviroment 1608 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [4157](review.html#slot=4157) 补测 | 65550（采集机） | 645 | Enviroment 582 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [4157](review.html#slot=4157) 补测 | 93000（采集机） | 978 | Traffic 951 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [4158](review.html#slot=4158) 诊断 | 95700（采集机） | 1262 | Traffic 1218 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [4159](review.html#slot=4159) 诊断 | 137800（采集机） | 980 | Traffic 943 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access |
| [4160](review.html#slot=4160) 诊断 | 28550（采集机） | 1477 | Enviroment 1424 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access |
| [4161](review.html#slot=4161) 诊断 | 20050（采集机） | 1131 | Enviroment 1082 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [4161](review.html#slot=4161) 诊断 | 124950（采集机） | 1034 | Enviroment 1014 | 0.000 → 0.000 | 低速或停稳时拒控 | wait_transaction_locked |
| [4162](review.html#slot=4162) 诊断 | 57000（采集机） | 2774 | Enviroment 2735 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [4162](review.html#slot=4162) 诊断 | 147400（采集机） | 1972 | Enviroment 1945 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer |
| [4164](review.html#slot=4164) 诊断 | 20050（采集机） | 1257 | Enviroment 1212 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit、submit_bio_wait |
| [4164](review.html#slot=4164) 诊断 | 147400（采集机） | 666 | Enviroment 637 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、jbd2_log_wait_commit |
| [1564](review.html#slot=1564) 原始 | 70000（采集机） | 722 | P1_Planning 720 | 0.000 → 0.000 | 低速或停稳时拒控 | jbd2_log_wait_commit |
| [1696](review.html#slot=1696) 原始 | 57000（采集机） | 929 | Enviroment 880 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [1697](review.html#slot=1697) 原始 | 54150（采集机） | 746 | Enviroment 693 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [1697](review.html#slot=1697) 原始 | 96850（采集机） | 704 | Enviroment 651 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [1698](review.html#slot=1698) 原始 | 54150（采集机） | 1508 | Enviroment 1458 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [1698](review.html#slot=1698) 原始 | 158600（采集机） | 2019 | Enviroment 1974 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [1700](review.html#slot=1700) 原始 | 119350（采集机） | 2007 | Enviroment 1959 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [1733](review.html#slot=1733) 原始 | 28550（采集机） | 1572 | Enviroment 1524 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4206](review.html#slot=4206) 补测 | 2200（采集机） | 668 | P1_Planning 665 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [1788](review.html#slot=1788) 原始 | 110900（采集机） | 855 | Enviroment 835 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [1788](review.html#slot=1788) 原始 | 141750（采集机） | 14652 | Enviroment 14630 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [1790](review.html#slot=1790) 原始 | 42800（采集机） | 837 | Enviroment 792 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [1837](review.html#slot=1837) 原始 | 26700（采集机） | 1527 | Traffic 1478 | 0.554 → 0.404 | 运动中拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4171](review.html#slot=4171) 诊断 | 65550（采集机） | 1637 | Enviroment 1589 | 0.203 → 0.053 | 运动中拒控 | do_get_write_access、jbd2_log_wait_commit |
| [1982](review.html#slot=1982) 原始 | 2200（采集机） | 506 | P1_Planning 504 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [2196](review.html#slot=2196) 原始 | 21850（采集机） | 687 | Traffic 631 | 0.983 → 0.833 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [4180](review.html#slot=4180) 诊断 | 74100（采集机） | 1125 | Enviroment 1075 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common、jbd2_log_wait_commit |
| [2271](review.html#slot=2271) 原始 | 68350（采集机） | 815 | Traffic 801 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [2740](review.html#slot=2740) 原始 | 65050（采集机） | 734 | Traffic 647 | 0.610 → 0.460 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [2740](review.html#slot=2740) 原始 | 68400（采集机） | 1673 | Enviroment 1656 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [2742](review.html#slot=2742) 原始 | 42550（采集机） | 1885 | Traffic 1868 | 0.000 → 0.000 | 低速或停稳时拒控 | jbd2_log_wait_commit、wait_transaction_locked |
| [4182](review.html#slot=4182) 补测 | 20050（采集机） | 2890 | Enviroment 2873 | 0.653 → 0.503 | 运动中拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4184](review.html#slot=4184) 补测 | 46150（采集机） | 1174 | Traffic 1086 | 0.407 → 0.257 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [4186](review.html#slot=4186) 诊断 | 74950（采集机） | 2672 | Traffic 2660 | 0.834 → 0.684 | 运动中拒控 | __lock_buffer、folio_wait_bit_common、submit_bio_wait |
| [4191](review.html#slot=4191) 诊断 | 2200（采集机） | 511 | P1_Planning 508 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [4191](review.html#slot=4191) 诊断 | 85450（采集机） | 11514 | Enviroment 11498 | 0.000 → 0.000 | 低速或停稳时拒控 | folio_wait_bit_common、jbd2_log_wait_commit、wait_transaction_locked |
| [2835](review.html#slot=2835) 原始 | 2150（采集机） | 507 | P1_Planning 505 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [4209](review.html#slot=4209) 补测 | 54150（采集机） | 2209 | Enviroment 2193 | 1.043 → 0.893 | 运动中拒控 | do_get_write_access、folio_wait_bit_common、jbd2_log_wait_commit |
| [2983](review.html#slot=2983) 原始 | 26700（采集机） | 3101 | Traffic 3056 | 1.000 → 0.850 | 运动中拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4195](review.html#slot=4195) 诊断 | 62700（采集机） | 1238 | Enviroment 1184 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4198](review.html#slot=4198) 诊断 | 49650（采集机） | 3221 | Traffic 3174 | 1.000 → 0.850 | 运动中拒控 | do_get_write_access、jbd2_log_wait_commit |
| [3006](review.html#slot=3006) 原始 | 2300（采集机） | 594 | P1_Planning 591 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [3194](review.html#slot=3194) 原始 | 2150（采集机） | 509 | P1_Planning 506 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [3208](review.html#slot=3208) 原始 | 65550（采集机） | 1042 | Enviroment 993 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer |
| [3208](review.html#slot=3208) 原始 | 99700（采集机） | 4494 | Enviroment 4443 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [3239](review.html#slot=3239) 原始 | 94000（采集机） | 2475 | Enviroment 2423 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer、folio_wait_bit_common |
| [3240](review.html#slot=3240) 原始 | 2300（采集机） | 515 | P1_Planning 513 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [4279](review.html#slot=4279) 补测 | 2150（采集机） | 504 | P1_Planning 501 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [3272](review.html#slot=3272) 原始 | 79750（采集机） | 18650 | Enviroment 18601 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、folio_wait_bit_common |
| [3382](review.html#slot=3382) 原始 | 65550（采集机） | 547 | Enviroment 497 | 0.850 → 0.700 | 运动中拒控 | do_get_write_access、folio_wait_bit_common |
| [4212](review.html#slot=4212) 诊断 | 69200（采集机） | 646 | Traffic 591 | 1.000 → 0.850 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [3483](review.html#slot=3483) 原始 | 88300（采集机） | 2268 | Enviroment 2217 | 0.042 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [3483](review.html#slot=3483) 原始 | 93800（采集机） | 7513 | Traffic 7463 | 0.000 → 0.000 | 低速或停稳时拒控 | wait_transaction_locked |
| [3501](review.html#slot=3501) 原始 | 81550（采集机） | 2633 | Traffic 2588 | 0.345 → 0.195 | 运动中拒控 | do_get_write_access、folio_wait_bit_common、jbd2_log_wait_commit |
| [3501](review.html#slot=3501) 原始 | 86650（采集机） | 6509 | Traffic 6458 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [3518](review.html#slot=3518) 原始 | 34250（采集机） | 2568 | Enviroment 2508 | 0.385 → 0.235 | 运动中拒控 | __lock_buffer、folio_wait_bit_common |
| [3518](review.html#slot=3518) 原始 | 149250（采集机） | 4906 | Traffic 4858 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access |
| [4230](review.html#slot=4230) 诊断 | 25750（采集机） | 859 | Enviroment 808 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access |
| [3678](review.html#slot=3678) 原始 | 87900（采集机） | 3146 | Traffic 3096 | 1.000 → 0.850 | 运动中拒控 | do_get_write_access、folio_wait_bit_common |
| [3682](review.html#slot=3682) 原始 | 85450（采集机） | 5104 | Enviroment 5059 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4245](review.html#slot=4245) 补测 | 20350（采集机） | 595 | Traffic 548 | 0.959 → 0.809 | 运动中拒控 | do_get_write_access、jbd2_log_wait_commit |
| [4245](review.html#slot=4245) 补测 | 71350（采集机） | 1592 | Traffic 1544 | 0.000 → 0.000 | 低速或停稳时拒控 | __lock_buffer |
| [4245](review.html#slot=4245) 补测 | 96850（采集机） | 1393 | Traffic 1334 | 0.000 → 0.000 | 低速或停稳时拒控 | do_get_write_access、jbd2_log_wait_commit |
| [3717](review.html#slot=3717) 原始 | 2200（采集机） | 640 | P1_Planning 637 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [3901](review.html#slot=3901) 原始 | 2250（采集机） | 661 | P1_Planning 658 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [4275](review.html#slot=4275) 诊断 | 2250（采集机） | 536 | P1_Planning 533 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
| [4021](review.html#slot=4021) 原始 | 2200（采集机） | 648 | P1_Planning 645 | 0.000 → 0.000 | 低速或停稳时拒控 | 采样未见 |
