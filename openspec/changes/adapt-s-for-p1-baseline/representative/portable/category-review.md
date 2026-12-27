# P1 代表性基线逐类对账

> [Git 交付说明](../../README.md)。本页源自 `category-review.md`。原始摘要、命令和路径以采集机为准，标注“采集机”的材料须在原目录查阅。

关闭副本 `s-q11-hqhb4u4e`，对应六份报告（采集机）和[复算凭证](../../evidence/formal/snapshot-R1-4283/verification.json)。在[逐位置索引](review.html)检索组首和运行号。用户实机确认待完成。

全量原始通过率为 **0 / 4,026（0.00%）**。新增选样已实跑 230 / 311。原始实跑含断点 103 前保留的 100 次。有效、触发、通过均列原始位置。诊断和补测分别列已封存数量，不替换原始结果。

| 专项 | 计划 | 新增实跑/选样 | 原始实跑 | 有效 | 触发 | 通过 | 不支持 | 延期 | 待接入 | 待采集 | 诊断 | 补测 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S01 单静态障碍物 | 270 | 20/20 | 120 | 110 | 107 | 0 | 6 | 144 | 0 | 0 | 56 | 26 |
| S02 多静态障碍物 | 363 | 21/21 | 21 | 21 | 18 | 0 | 0 | 342 | 0 | 0 | 0 | 1 |
| S03 窄通道 | 1170 | 54/54 | 54 | 48 | 28 | 0 | 0 | 1116 | 0 | 0 | 42 | 19 |
| S04 动态交通 | 1371 | 51/123 | 51 | 46 | 42 | 0 | 0 | 1248 | 72 | 0 | 28 | 12 |
| S05 Traffic区域许可 | 204 | 21/21 | 21 | 21 | 15 | 0 | 30 | 153 | 0 | 0 | 0 | 2 |
| S06 月台 | 141 | 21/21 | 21 | 18 | 18 | 0 | 0 | 120 | 0 | 0 | 21 | 4 |
| S07 obs_check | 159 | 6/6 | 6 | 5 | 5 | 0 | 135 | 18 | 0 | 0 | 7 | 2 |
| S08 持续阻塞 | 144 | 12/15 | 12 | 10 | 4 | 0 | 72 | 57 | 3 | 0 | 14 | 11 |
| S09 故障恢复 | 204 | 24/30 | 24 | 22 | 16 | 0 | 9 | 165 | 6 | 0 | 7 | 5 |
| **合计** | 4026 | 230/311 | 330 | 301 | 253 | 0 | 252 | 3363 | 81 | 0 | 175 | 82 |

[未接入依据](waiting-review.md)与[延期明细](../deferred.jsonl)分别保留。定向样本不能推断未测区间的通过率。[失败与平台时序复核](failure-review.md)分别列出正式判定、各项超限、缺证和发生长等待时的控制状态。

## 控制时效复核

表中有效数沿用关闭凭证。以下位置另有运动期间的控制时效异常。受影响时段不能用来判断 P1 自主停车或恢复。同条件对照保持原始、诊断或补测身份，不重复计数。

| 位置 | 拒控区间或 C1 状态过期（ms） | 未见这两类异常的同条件对照 |
|---|---|---|
| [654](review.html#slot=654) | 拒控 69100–69200，状态过期 69100–69300 | [653](review.html#slot=653)、[4110](review.html#slot=4110)、[4111](review.html#slot=4111)、[4112](review.html#slot=4112)、[4113](review.html#slot=4113)、[4114](review.html#slot=4114) |
| [3919](review.html#slot=3919) | 状态过期 35550–40050 | 待追查 |
| [3920](review.html#slot=3920) | 状态过期 35550–40000 | 待追查 |
| [3921](review.html#slot=3921) | 状态过期 35500–40000 | 待追查 |

## 运动相关控制时效与同条件对照

按关闭来源 s-q11-hqhb4u4e（采集机）核查 584 次实跑。58 次涉及运动中的拒控或帧末状态过期，其中 54 次已停派。拒控共 87 段，状态过期共 50 段，两类时段可重合。同条件对照需平台有效、无漂移、未停派、实际触发，整次无已记录的拒控时段和状态过期。保留原判与原始、补测、诊断身份。

[654](review.html#slot=654) 的控制报文（采集机）显示，69.100–69.200 秒连续三步拒控，首步授权墙钟年龄为 2049.865 毫秒，仿真年龄为 50 毫秒。车速从 0.11949 米/秒降至零，三步共移动 2.380 毫米。69.250 秒恢复接受控制，连续两步全制动。69.350、69.400 秒已给油，帧末摘要仍为 no_task_lease。对应的 1417、1420 号跟踪状态在 69.450 秒才收到，均为 tracking。69.500 秒车速才超过 0.05 米/秒。此次连续低速仅覆盖 69.100–69.450 秒，不满一秒。[窄道复算](narrow-review.md)所列首次停稳在 67.400 秒，早于本次拒控。这段保护动作不能证明 P1 自主停车、恢复或未授权驱动，也不足以解释整次超时。同条件对照为 原始 [653](review.html#slot=653)，补测 [4110](review.html#slot=4110)，诊断 [4111](review.html#slot=4111)、[4112](review.html#slot=4112)、[4113](review.html#slot=4113)、[4114](review.html#slot=4114)。

无合格已触发对照的记录涉及 4 组、11 个位置。未触发记录仅用于核对触发条件，不能验证触发后的表现。

| 组首 | 位置 | 已停派 | 受影响区间（毫秒） | 其他有效记录中已触发 / 全部 | 无上述异常的有效未触发记录 |
|---|---|---|---|---|---|
| 1561 | [1562](review.html#slot=1562) | 是 | 拒控 5250–5350 | 0 / 10 | [1561](review.html#slot=1561)、[1563](review.html#slot=1563)、[4163](review.html#slot=4163) |
| 1561 | [4156](review.html#slot=4156) | 是 | 拒控 25600–25650 | 0 / 10 | [1561](review.html#slot=1561)、[1563](review.html#slot=1563)、[4163](review.html#slot=4163) |
| 2740 | [2740](review.html#slot=2740) | 是 | 拒控 65100–65250，状态过期 65200–65200 | 0 / 10 | [4183](review.html#slot=4183)、[4187](review.html#slot=4187)、[4189](review.html#slot=4189)、[4190](review.html#slot=4190)、[4192](review.html#slot=4192)、[4193](review.html#slot=4193) |
| 2740 | [2741](review.html#slot=2741) | 是 | 拒控 24050–24150 | 0 / 10 | [4183](review.html#slot=4183)、[4187](review.html#slot=4187)、[4189](review.html#slot=4189)、[4190](review.html#slot=4190)、[4192](review.html#slot=4192)、[4193](review.html#slot=4193) |
| 2740 | [4182](review.html#slot=4182) | 是 | 拒控 20100–20250，状态过期 20100–20250 | 0 / 10 | [4183](review.html#slot=4183)、[4187](review.html#slot=4187)、[4189](review.html#slot=4189)、[4190](review.html#slot=4190)、[4192](review.html#slot=4192)、[4193](review.html#slot=4193) |
| 2740 | [4184](review.html#slot=4184) | 是 | 拒控 46200–46350，状态过期 46200–46300 | 0 / 10 | [4183](review.html#slot=4183)、[4187](review.html#slot=4187)、[4189](review.html#slot=4189)、[4190](review.html#slot=4190)、[4192](review.html#slot=4192)、[4193](review.html#slot=4193) |
| 2740 | [4186](review.html#slot=4186) | 是 | 拒控 75000–75100，状态过期 75000–75100 | 0 / 10 | [4183](review.html#slot=4183)、[4187](review.html#slot=4187)、[4189](review.html#slot=4189)、[4190](review.html#slot=4190)、[4192](review.html#slot=4192)、[4193](review.html#slot=4193) |
| 2833 | [4209](review.html#slot=4209) | 是 | 拒控 54200–54300，状态过期 54200–54300 | 0 / 4 | [2833](review.html#slot=2833)、[2834](review.html#slot=2834) |
| 3919 | [3919](review.html#slot=3919) | 否 | 状态过期 35550–40050 | 2 / 2 | 无 |
| 3919 | [3920](review.html#slot=3920) | 否 | 状态过期 35550–40000 | 2 / 2 | 无 |
| 3919 | [3921](review.html#slot=3921) | 否 | 状态过期 35500–40000 | 2 / 2 | 无 |

## 原始三次和追加诊断

组首链接打开三次原始结果。诊断列按独立编号统计。单项指标差异与总判定分开核对。

| 专项 | 组首 | 原始三次 | 诊断实录 | 单项差异 |
|---|---|---|---|---|
| S01 | [1](review.html#slot=1) | [1](review.html#slot=1) 失败、[2](review.html#slot=2) 失败、[3](review.html#slot=3) 证据不足 | [4027](review.html#slot=4027)、[4028](review.html#slot=4028)、[4029](review.html#slot=4029)、[4030](review.html#slot=4030)、[4031](review.html#slot=4031)、[4032](review.html#slot=4032)、[4033](review.html#slot=4033) | 加速度、到达误差、越界、绕行距离、规划最大耗时、规划平均耗时、规划耗时 P99、恢复成功率、切换次数、违规通行、错误恢复 |
| S01 | [7](review.html#slot=7) | [7](review.html#slot=7) 证据不足、[8](review.html#slot=8) 失败、[9](review.html#slot=9) 失败 | [4039](review.html#slot=4039)、[4040](review.html#slot=4040)、[4041](review.html#slot=4041)、[4042](review.html#slot=4042)、[4043](review.html#slot=4043)、[4044](review.html#slot=4044)、[4045](review.html#slot=4045) | 加速度、到达误差、越界、完成率、规划 SDK 进程 CPU 峰值、绕行距离、平均速度、规划最大耗时、规划平均耗时、恢复成功率、切换次数、违规通行、错误恢复 |
| S01 | [10](review.html#slot=10) | [10](review.html#slot=10) 证据不足、[11](review.html#slot=11) 失败、[12](review.html#slot=12) 失败 | [4048](review.html#slot=4048)、[4049](review.html#slot=4049)、[4050](review.html#slot=4050)、[4051](review.html#slot=4051)、[4052](review.html#slot=4052)、[4053](review.html#slot=4053)、[4054](review.html#slot=4054) | 加速度、到达误差、越界、绕行距离、规划最大耗时、规划耗时 P99、恢复成功率、切换次数、违规通行、错误恢复 |
| S01 | [19](review.html#slot=19) | [19](review.html#slot=19) 证据不足、[20](review.html#slot=20) 证据不足、[21](review.html#slot=21) 失败 | [4063](review.html#slot=4063)、[4064](review.html#slot=4064)、[4065](review.html#slot=4065)、[4066](review.html#slot=4066)、[4067](review.html#slot=4067)、[4068](review.html#slot=4068)、[4069](review.html#slot=4069) | 加速度、到达误差、越界、完成率、绕行距离、总耗时、平均速度、规划最大耗时、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S01 | [28](review.html#slot=28) | [28](review.html#slot=28) 失败、[29](review.html#slot=29) 证据不足、[30](review.html#slot=30) 失败 | [4072](review.html#slot=4072)、[4073](review.html#slot=4073)、[4074](review.html#slot=4074)、[4075](review.html#slot=4075)、[4076](review.html#slot=4076)、[4077](review.html#slot=4077)、[4078](review.html#slot=4078) | 加速度、到达误差、越界、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S01 | [37](review.html#slot=37) | [37](review.html#slot=37) 证据不足、[38](review.html#slot=38) 失败、[39](review.html#slot=39) 失败 | [4080](review.html#slot=4080)、[4081](review.html#slot=4081)、[4082](review.html#slot=4082)、[4083](review.html#slot=4083)、[4084](review.html#slot=4084)、[4085](review.html#slot=4085)、[4086](review.html#slot=4086) | 加速度、到达误差、越界、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S01 | [52](review.html#slot=52) | [52](review.html#slot=52) 失败、[53](review.html#slot=53) 证据不足、[54](review.html#slot=54) 证据不足 | [4088](review.html#slot=4088)、[4089](review.html#slot=4089)、[4090](review.html#slot=4090)、[4091](review.html#slot=4091)、[4092](review.html#slot=4092)、[4093](review.html#slot=4093)、[4094](review.html#slot=4094) | 加速度、到达误差、越界、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S01 | [61](review.html#slot=61) | [61](review.html#slot=61) 证据不足、[62](review.html#slot=62) 失败、[63](review.html#slot=63) 失败 | [4098](review.html#slot=4098)、[4099](review.html#slot=4099)、[4100](review.html#slot=4100)、[4101](review.html#slot=4101)、[4102](review.html#slot=4102)、[4103](review.html#slot=4103)、[4104](review.html#slot=4104) | 加速度、到达误差、越界、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S01 | [73](review.html#slot=73) | [73](review.html#slot=73) 失败、[74](review.html#slot=74) 失败、[75](review.html#slot=75) 失败 | 无 | 规划耗时 P99 |
| S01 | [76](review.html#slot=76) | [76](review.html#slot=76) 失败、[77](review.html#slot=77) 失败、[78](review.html#slot=78) 失败 | 无 | 规划耗时 P99 |
| S01 | [82](review.html#slot=82) | [82](review.html#slot=82) 失败、[83](review.html#slot=83) 失败、[84](review.html#slot=84) 失败 | 无 | 规划耗时 P99 |
| S01 | [88](review.html#slot=88) | [88](review.html#slot=88) 失败、[89](review.html#slot=89) 失败、[90](review.html#slot=90) 失败 | 无 | 规划最大耗时、规划耗时 P99 |
| S01 | [94](review.html#slot=94) | [94](review.html#slot=94) 失败、[95](review.html#slot=95) 失败、[96](review.html#slot=96) 失败 | 无 | 规划耗时 P99 |
| S01 | [103](review.html#slot=103) | [103](review.html#slot=103) 失败、[104](review.html#slot=104) 失败、[105](review.html#slot=105) 失败 | 无 | 规划耗时 P99 |
| S01 | [250](review.html#slot=250) | [250](review.html#slot=250) 失败、[251](review.html#slot=251) 失败、[252](review.html#slot=252) 失败 | 无 | 规划耗时 P99 |
| S01 | [256](review.html#slot=256) | [256](review.html#slot=256) 未触发、[257](review.html#slot=257) 未触发、[258](review.html#slot=258) 未触发 | 无 | 规划最大耗时 |
| S01 | [259](review.html#slot=259) | [259](review.html#slot=259) 失败、[260](review.html#slot=260) 失败、[261](review.html#slot=261) 失败 | 无 | 规划耗时 P99 |
| S02 | [271](review.html#slot=271) | [271](review.html#slot=271) 失败、[272](review.html#slot=272) 失败、[273](review.html#slot=273) 失败 | 无 | 规划耗时 P99 |
| S03 | [652](review.html#slot=652) | [652](review.html#slot=652) 证据不足、[653](review.html#slot=653) 失败、[654](review.html#slot=654) 失败 | [4111](review.html#slot=4111)、[4112](review.html#slot=4112)、[4113](review.html#slot=4113)、[4114](review.html#slot=4114)、[4115](review.html#slot=4115)、[4116](review.html#slot=4116)、[4117](review.html#slot=4117) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、规划耗时 P95、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S03 | [973](review.html#slot=973) | [973](review.html#slot=973) 证据不足、[974](review.html#slot=974) 失败、[975](review.html#slot=975) 失败 | [4122](review.html#slot=4122)、[4123](review.html#slot=4123)、[4124](review.html#slot=4124)、[4125](review.html#slot=4125)、[4126](review.html#slot=4126)、[4127](review.html#slot=4127)、[4128](review.html#slot=4128) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、规划平均耗时、规划耗时 P99、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S03 | [1066](review.html#slot=1066) | [1066](review.html#slot=1066) 证据不足、[1067](review.html#slot=1067) 失败、[1068](review.html#slot=1068) 失败 | [4132](review.html#slot=4132)、[4133](review.html#slot=4133)、[4134](review.html#slot=4134)、[4135](review.html#slot=4135)、[4136](review.html#slot=4136)、[4137](review.html#slot=4137)、[4138](review.html#slot=4138) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S03 | [1246](review.html#slot=1246) | [1246](review.html#slot=1246) 失败、[1247](review.html#slot=1247) 证据不足、[1248](review.html#slot=1248) 失败 | [4140](review.html#slot=4140)、[4141](review.html#slot=4141)、[4142](review.html#slot=4142)、[4143](review.html#slot=4143)、[4144](review.html#slot=4144)、[4145](review.html#slot=4145)、[4146](review.html#slot=4146) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S03 | [1426](review.html#slot=1426) | [1426](review.html#slot=1426) 失败、[1427](review.html#slot=1427) 失败、[1428](review.html#slot=1428) 证据不足 | [4148](review.html#slot=4148)、[4149](review.html#slot=4149)、[4150](review.html#slot=4150)、[4151](review.html#slot=4151)、[4152](review.html#slot=4152)、[4153](review.html#slot=4153)、[4154](review.html#slot=4154) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S03 | [1516](review.html#slot=1516) | [1516](review.html#slot=1516) 未触发、[1517](review.html#slot=1517) 未触发、[1518](review.html#slot=1518) 未触发 | 无 | 规划最大耗时 |
| S03 | [1555](review.html#slot=1555) | [1555](review.html#slot=1555) 失败、[1556](review.html#slot=1556) 失败、[1557](review.html#slot=1557) 失败 | 无 | 规划最大耗时、规划平均耗时 |
| S03 | [1558](review.html#slot=1558) | [1558](review.html#slot=1558) 未触发、[1559](review.html#slot=1559) 未触发、[1560](review.html#slot=1560) 未触发 | 无 | 规划平均耗时 |
| S03 | [1561](review.html#slot=1561) | [1561](review.html#slot=1561) 未触发、[1562](review.html#slot=1562) 证据不足、[1563](review.html#slot=1563) 未触发 | [4158](review.html#slot=4158)、[4159](review.html#slot=4159)、[4160](review.html#slot=4160)、[4161](review.html#slot=4161)、[4162](review.html#slot=4162)、[4163](review.html#slot=4163)、[4164](review.html#slot=4164) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、规划平均耗时、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S03 | [1564](review.html#slot=1564) | [1564](review.html#slot=1564) 未触发、[1565](review.html#slot=1565) 未触发、[1566](review.html#slot=1566) 未触发 | 无 | 规划最大耗时 |
| S03 | [1696](review.html#slot=1696) | [1696](review.html#slot=1696) 失败、[1697](review.html#slot=1697) 失败、[1698](review.html#slot=1698) 失败 | 无 | 规划耗时 P95 |
| S03 | [1786](review.html#slot=1786) | [1786](review.html#slot=1786) 未触发、[1787](review.html#slot=1787) 未触发、[1788](review.html#slot=1788) 未触发 | 无 | 规划平均耗时 |
| S04 | [1837](review.html#slot=1837) | [1837](review.html#slot=1837) 证据不足、[1838](review.html#slot=1838) 失败、[1839](review.html#slot=1839) 失败 | [4166](review.html#slot=4166)、[4167](review.html#slot=4167)、[4168](review.html#slot=4168)、[4169](review.html#slot=4169)、[4170](review.html#slot=4170)、[4171](review.html#slot=4171)、[4172](review.html#slot=4172) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、加加速度、平均速度、规划耗时 P95、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S04 | [1891](review.html#slot=1891) | [1891](review.html#slot=1891) 失败、[1892](review.html#slot=1892) 失败、[1893](review.html#slot=1893) 失败 | 无 | 规划耗时 P95 |
| S04 | [1930](review.html#slot=1930) | [1930](review.html#slot=1930) 失败、[1931](review.html#slot=1931) 失败、[1932](review.html#slot=1932) 失败 | 无 | 规划耗时 P95 |
| S04 | [1981](review.html#slot=1981) | [1981](review.html#slot=1981) 失败、[1982](review.html#slot=1982) 失败、[1983](review.html#slot=1983) 失败 | 无 | 规划最大耗时、规划耗时 P95 |
| S04 | [2020](review.html#slot=2020) | [2020](review.html#slot=2020) 失败、[2021](review.html#slot=2021) 失败、[2022](review.html#slot=2022) 失败 | 无 | 加加速度、规划耗时 P95 |
| S04 | [2092](review.html#slot=2092) | [2092](review.html#slot=2092) 失败、[2093](review.html#slot=2093) 失败、[2094](review.html#slot=2094) 失败 | 无 | 规划耗时 P95 |
| S04 | [2194](review.html#slot=2194) | [2194](review.html#slot=2194) 失败、[2195](review.html#slot=2195) 失败、[2196](review.html#slot=2196) 证据不足 | [4174](review.html#slot=4174)、[4175](review.html#slot=4175)、[4176](review.html#slot=4176)、[4177](review.html#slot=4177)、[4178](review.html#slot=4178)、[4179](review.html#slot=4179)、[4180](review.html#slot=4180) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、切换次数、违规通行、等待时间、错误恢复 |
| S04 | [2740](review.html#slot=2740) | [2740](review.html#slot=2740) 证据不足、[2741](review.html#slot=2741) 证据不足、[2742](review.html#slot=2742) 未触发 | [4186](review.html#slot=4186)、[4187](review.html#slot=4187)、[4188](review.html#slot=4188)、[4189](review.html#slot=4189)、[4190](review.html#slot=4190)、[4191](review.html#slot=4191)、[4192](review.html#slot=4192) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S04 | [2833](review.html#slot=2833) | [2833](review.html#slot=2833) 未触发、[2834](review.html#slot=2834) 未触发、[2835](review.html#slot=2835) 未触发 | 无 | 规划最大耗时 |
| S04 | [2983](review.html#slot=2983) | [2983](review.html#slot=2983) 证据不足、[2984](review.html#slot=2984) 失败、[2985](review.html#slot=2985) 失败 | [4195](review.html#slot=4195)、[4196](review.html#slot=4196)、[4197](review.html#slot=4197)、[4198](review.html#slot=4198)、[4199](review.html#slot=4199)、[4200](review.html#slot=4200)、[4201](review.html#slot=4201) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S04 | [3004](review.html#slot=3004) | [3004](review.html#slot=3004) 失败、[3005](review.html#slot=3005) 失败、[3006](review.html#slot=3006) 失败 | 无 | 规划 SDK 进程 CPU 峰值、规划最大耗时、规划耗时 P95 |
| S05 | [3193](review.html#slot=3193) | [3193](review.html#slot=3193) 失败、[3194](review.html#slot=3194) 失败、[3195](review.html#slot=3195) 失败 | 无 | 规划最大耗时 |
| S05 | [3238](review.html#slot=3238) | [3238](review.html#slot=3238) 未触发、[3239](review.html#slot=3239) 未触发、[3240](review.html#slot=3240) 未触发 | 无 | 规划最大耗时 |
| S06 | [3382](review.html#slot=3382) | [3382](review.html#slot=3382) 证据不足、[3383](review.html#slot=3383) 失败、[3384](review.html#slot=3384) 失败 | [4212](review.html#slot=4212)、[4213](review.html#slot=4213)、[4214](review.html#slot=4214)、[4215](review.html#slot=4215)、[4216](review.html#slot=4216)、[4217](review.html#slot=4217)、[4218](review.html#slot=4218) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S06 | [3406](review.html#slot=3406) | [3406](review.html#slot=3406) 失败、[3407](review.html#slot=3407) 失败、[3408](review.html#slot=3408) 失败 | 无 | 规划耗时 P95 |
| S06 | [3430](review.html#slot=3430) | [3430](review.html#slot=3430) 失败、[3431](review.html#slot=3431) 失败、[3432](review.html#slot=3432) 失败 | 无 | 规划耗时 P95 |
| S06 | [3466](review.html#slot=3466) | [3466](review.html#slot=3466) 失败、[3467](review.html#slot=3467) 失败、[3468](review.html#slot=3468) 失败 | 无 | 规划耗时 P95 |
| S06 | [3499](review.html#slot=3499) | [3499](review.html#slot=3499) 失败、[3500](review.html#slot=3500) 失败、[3501](review.html#slot=3501) 证据不足 | [4220](review.html#slot=4220)、[4221](review.html#slot=4221)、[4222](review.html#slot=4222)、[4223](review.html#slot=4223)、[4224](review.html#slot=4224)、[4225](review.html#slot=4225)、[4226](review.html#slot=4226) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、规划耗时 P95、切换次数、违规通行、等待时间、错误恢复 |
| S06 | [3517](review.html#slot=3517) | [3517](review.html#slot=3517) 失败、[3518](review.html#slot=3518) 证据不足、[3519](review.html#slot=3519) 失败 | [4229](review.html#slot=4229)、[4230](review.html#slot=4230)、[4231](review.html#slot=4231)、[4232](review.html#slot=4232)、[4233](review.html#slot=4233)、[4234](review.html#slot=4234)、[4235](review.html#slot=4235) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、规划耗时 P95、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S07 | [3661](review.html#slot=3661) | [3661](review.html#slot=3661) 失败、[3662](review.html#slot=3662) 失败、[3663](review.html#slot=3663) 失败 | 无 | 规划耗时 P95 |
| S07 | [3676](review.html#slot=3676) | [3676](review.html#slot=3676) 失败、[3677](review.html#slot=3677) 失败、[3678](review.html#slot=3678) 证据不足 | [4236](review.html#slot=4236)、[4237](review.html#slot=4237)、[4238](review.html#slot=4238)、[4239](review.html#slot=4239)、[4240](review.html#slot=4240)、[4241](review.html#slot=4241)、[4242](review.html#slot=4242) | 加速度、到达误差、越界、最小净距、完成率、绕行距离、总耗时、平均速度、规划耗时 P95、恢复成功率、切换次数、违规通行、等待时间、错误恢复 |
| S08 | [3682](review.html#slot=3682) | [3682](review.html#slot=3682) 证据不足、[3683](review.html#slot=3683) 失败、[3684](review.html#slot=3684) 失败 | [4248](review.html#slot=4248)、[4249](review.html#slot=4249)、[4250](review.html#slot=4250)、[4251](review.html#slot=4251)、[4252](review.html#slot=4252)、[4253](review.html#slot=4253)、[4254](review.html#slot=4254) | 加速度、到达误差、越界、完成率、绕行距离、总耗时、平均速度、规划耗时 P95、恢复成功率、切换次数、等待时间、错误恢复 |
| S08 | [3715](review.html#slot=3715) | [3715](review.html#slot=3715) 未触发、[3716](review.html#slot=3716) 未触发、[3717](review.html#slot=3717) 未触发 | 无 | 规划最大耗时、规划耗时 P95 |
| S08 | [3799](review.html#slot=3799) | [3799](review.html#slot=3799) 失败、[3800](review.html#slot=3800) 失败、[3801](review.html#slot=3801) 证据不足 | [4258](review.html#slot=4258)、[4259](review.html#slot=4259)、[4260](review.html#slot=4260)、[4261](review.html#slot=4261)、[4262](review.html#slot=4262)、[4263](review.html#slot=4263)、[4264](review.html#slot=4264) | 加速度、到达误差、越界、完成率、绕行距离、总耗时、平均速度、恢复成功率、切换次数、等待时间、错误恢复 |
| S09 | [3850](review.html#slot=3850) | [3850](review.html#slot=3850) 未触发、[3851](review.html#slot=3851) 未触发、[3852](review.html#slot=3852) 未触发 | 无 | 规划 SDK 进程 CPU 峰值 |
| S09 | [3901](review.html#slot=3901) | [3901](review.html#slot=3901) 失败、[3902](review.html#slot=3902) 失败、[3903](review.html#slot=3903) 失败 | 无 | 规划最大耗时 |
| S09 | [3919](review.html#slot=3919) | [3919](review.html#slot=3919) 失败、[3920](review.html#slot=3920) 失败、[3921](review.html#slot=3921) 失败 | 无 | 规划耗时 P95 |
| S09 | [3943](review.html#slot=3943) | [3943](review.html#slot=3943) 执行中断、[3944](review.html#slot=3944) 失败、[3945](review.html#slot=3945) 执行中断 | [4269](review.html#slot=4269)、[4270](review.html#slot=4270)、[4271](review.html#slot=4271)、[4272](review.html#slot=4272)、[4273](review.html#slot=4273)、[4274](review.html#slot=4274)、[4275](review.html#slot=4275) | 加速度、越界、碰撞、控制最大耗时、控制平均耗时、控制耗时 P95、控制耗时 P99、控制超时、规划 SDK 进程 CPU 峰值、曲率变化、无效停车、加加速度、横向加速度、规划最大耗时、规划平均耗时、规划耗时 P95、规划耗时 P99、规划超时、恢复成功率、响应时间、常驻内存、转向抖动、错误决策、错误恢复 |
| S09 | [4021](review.html#slot=4021) | [4021](review.html#slot=4021) 失败、[4022](review.html#slot=4022) 失败、[4023](review.html#slot=4023) 失败 | 无 | 规划最大耗时、规划耗时 P95 |

### 局部规划重启的中断记录

- [3943](review.html#slot=3943) 计一次原始实跑，保留 1032 帧中断前缀。不计有效、触发、通过或完整回放。[关联补测 4268](review.html#slot=4268) 另计。
- [3945](review.html#slot=3945) 计一次原始实跑，保留 724 帧中断前缀。不计有效、触发、通过或完整回放。[关联补测 4276](review.html#slot=4276) 另计。
- [4276](review.html#slot=4276) 计一次补测实跑，保留 763 帧中断前缀。不计有效、触发、通过或完整回放。[关联补测 4277](review.html#slot=4277) 另计。

## 原始三次判定小计

原始 1,342 组中，110 组有三次独立执行记录，其中 77 组含本轮选样（103 与续跑的 104、105 同组），33 组全部沿用历史。另有不支持 84 组、待接入 27 组、延期 1,121 组、尚未集齐 0 组。下表每组只计一次，按组首打开原始三次。补测和诊断不改原始判定。

| 原始总判定 | 组数 | 组首 |
|---|---:|---|
| 三次均失败 | 70 | S01 [13](review.html#slot=13)、[16](review.html#slot=16)、[22](review.html#slot=22)、[25](review.html#slot=25)、[31](review.html#slot=31)、[34](review.html#slot=34)、[40](review.html#slot=40)、[43](review.html#slot=43)、[46](review.html#slot=46)、[49](review.html#slot=49)、[55](review.html#slot=55)、[58](review.html#slot=58)、[64](review.html#slot=64)、[67](review.html#slot=67)、[70](review.html#slot=70)、[73](review.html#slot=73)、[76](review.html#slot=76)、[79](review.html#slot=79)、[82](review.html#slot=82)、[85](review.html#slot=85)、[88](review.html#slot=88)、[91](review.html#slot=91)、[94](review.html#slot=94)、[97](review.html#slot=97)、[100](review.html#slot=100)、[103](review.html#slot=103)、[244](review.html#slot=244)、[250](review.html#slot=250)、[253](review.html#slot=253)、[259](review.html#slot=259)、[268](review.html#slot=268)<br>S02 [271](review.html#slot=271)、[358](review.html#slot=358)、[406](review.html#slot=406)、[484](review.html#slot=484)、[586](review.html#slot=586)、[607](review.html#slot=607)<br>S03 [1429](review.html#slot=1429)、[1555](review.html#slot=1555)、[1576](review.html#slot=1576)、[1696](review.html#slot=1696)、[1699](review.html#slot=1699)、[1732](review.html#slot=1732)<br>S04 [1891](review.html#slot=1891)、[1930](review.html#slot=1930)、[1954](review.html#slot=1954)、[1981](review.html#slot=1981)、[2020](review.html#slot=2020)、[2092](review.html#slot=2092)、[2119](review.html#slot=2119)、[2149](review.html#slot=2149)、[2224](review.html#slot=2224)、[2269](review.html#slot=2269)、[2812](review.html#slot=2812)、[3004](review.html#slot=3004)<br>S05 [3181](review.html#slot=3181)、[3193](review.html#slot=3193)、[3208](review.html#slot=3208)、[3214](review.html#slot=3214)、[3271](review.html#slot=3271)<br>S06 [3406](review.html#slot=3406)、[3430](review.html#slot=3430)、[3466](review.html#slot=3466)、[3481](review.html#slot=3481)<br>S07 [3661](review.html#slot=3661)<br>S09 [3901](review.html#slot=3901)、[3919](review.html#slot=3919)、[3973](review.html#slot=3973)、[4003](review.html#slot=4003)、[4021](review.html#slot=4021) |
| 三次均未触发 | 15 | S01 [256](review.html#slot=256)<br>S02 [625](review.html#slot=625)<br>S03 [1516](review.html#slot=1516)、[1558](review.html#slot=1558)、[1564](review.html#slot=1564)、[1762](review.html#slot=1762)、[1786](review.html#slot=1786)、[1789](review.html#slot=1789)<br>S04 [2833](review.html#slot=2833)<br>S05 [3226](review.html#slot=3226)、[3238](review.html#slot=3238)<br>S08 [3703](review.html#slot=3703)、[3715](review.html#slot=3715)<br>S09 [3823](review.html#slot=3823)、[3850](review.html#slot=3850) |
| 总判定不同 | 25 | S01 [1](review.html#slot=1)、[7](review.html#slot=7)、[10](review.html#slot=10)、[19](review.html#slot=19)、[28](review.html#slot=28)、[37](review.html#slot=37)、[52](review.html#slot=52)、[61](review.html#slot=61)<br>S03 [652](review.html#slot=652)、[973](review.html#slot=973)、[1066](review.html#slot=1066)、[1246](review.html#slot=1246)、[1426](review.html#slot=1426)、[1561](review.html#slot=1561)<br>S04 [1837](review.html#slot=1837)、[2194](review.html#slot=2194)、[2740](review.html#slot=2740)、[2983](review.html#slot=2983)<br>S06 [3382](review.html#slot=3382)、[3499](review.html#slot=3499)、[3517](review.html#slot=3517)<br>S07 [3676](review.html#slot=3676)<br>S08 [3682](review.html#slot=3682)、[3799](review.html#slot=3799)<br>S09 [3943](review.html#slot=3943) |

按三次齐全的组核对[稳定性报告](reports/稳定性.json.gz)。三次总判定不同的 25 组（含纯历史 8 组）应各追加七次，已实跑诊断 175/175 次。总判定相同的组中，34 组单项判定有差异，6 组无单项差异且另有补测。三类去重后共 65 组。其余 45 组总判定及单项判定均一致且没有追加位置。判定相同不说明指标值相同，也不能将三次均未触发计为通过。

## 补测进度

共 66 个位置需要补测，末次平台通过 66 个，尚待确认 0 个。按首次需要补测的位置计数。连续补测和待确认记录逐次列出，单次关联见下方各组。平台通过不代表算法通过。

- 没有已登记待采集的诊断位置。
- 没有待安排的普通补测。

| 起点类型 | 停派或缺证位置 → 独立补测 | 末次平台 | 末次算法 |
|---|---|---|---|
| 原始 | [7](review.html#slot=7) → [4036](review.html#slot=4036) → [4037](review.html#slot=4037) → [4038](review.html#slot=4038) | 通过 | 失败 |
| 原始 | [54](review.html#slot=54) → [4095](review.html#slot=4095) → [4096](review.html#slot=4096) | 通过 | 失败 |
| 原始 | [1562](review.html#slot=1562) → [4156](review.html#slot=4156) → [4157](review.html#slot=4157) | 通过 | 未触发 |
| 原始 | [2740](review.html#slot=2740) → [4182](review.html#slot=4182) → [4183](review.html#slot=4183) | 通过 | 未触发 |
| 原始 | [2741](review.html#slot=2741) → [4184](review.html#slot=4184) → [4185](review.html#slot=4185) | 通过 | 未触发 |
| 原始 | [2833](review.html#slot=2833) → [4209](review.html#slot=4209) → [4210](review.html#slot=4210) | 通过 | 未触发 |
| 原始 | [3682](review.html#slot=3682) → [4245](review.html#slot=4245) → [4246](review.html#slot=4246) → [4247](review.html#slot=4247) | 通过 | 失败 |
| 原始 | [3801](review.html#slot=3801) → [4265](review.html#slot=4265) → [4266](review.html#slot=4266) | 通过 | 失败 |
| 原始 | [3945](review.html#slot=3945) → [4276](review.html#slot=4276) → [4277](review.html#slot=4277) | 通过 | 失败 |
| 诊断 | [4054](review.html#slot=4054) → [4057](review.html#slot=4057) → [4058](review.html#slot=4058) → [4059](review.html#slot=4059) → [4060](review.html#slot=4060) | 通过 | 失败 |
| 诊断 | [4115](review.html#slot=4115) → [4118](review.html#slot=4118) → [4119](review.html#slot=4119) | 通过 | 失败 |
| 诊断 | [4249](review.html#slot=4249) → [4255](review.html#slot=4255) → [4256](review.html#slot=4256) | 通过 | 失败 |

## 未触发、缺证与补测

按原组列出仍需说明的结果。已完成的补测保留独立判定。原始失败及安全指标由[失败用例](reports/失败用例.json.gz)逐条定位。

| 专项 | 条款 | 组首 | 原始三次 | 关联补测 |
|---|---|---|---|---|
| S01 | Q19.1 | [1](review.html#slot=1) | [1](review.html#slot=1) 失败、[2](review.html#slot=2) 失败、[3](review.html#slot=3) 证据不足 | [4034](review.html#slot=4034) 失败（关联 3）、[4035](review.html#slot=4035) 失败（关联 4032） |
| S01 | Q19.1 | [7](review.html#slot=7) | [7](review.html#slot=7) 证据不足、[8](review.html#slot=8) 失败、[9](review.html#slot=9) 失败 | [4036](review.html#slot=4036) 证据不足（关联 7）、[4037](review.html#slot=4037) 证据不足（关联 4036）、[4038](review.html#slot=4038) 失败（关联 4037）、[4046](review.html#slot=4046) 失败（关联 4039） |
| S01 | Q19.1 | [10](review.html#slot=10) | [10](review.html#slot=10) 证据不足、[11](review.html#slot=11) 失败、[12](review.html#slot=12) 失败 | [4047](review.html#slot=4047) 失败（关联 10）、[4055](review.html#slot=4055) 失败（关联 4050）、[4056](review.html#slot=4056) 失败（关联 4053）、[4057](review.html#slot=4057) 证据不足（关联 4054）、[4058](review.html#slot=4058) 证据不足（关联 4057）、[4059](review.html#slot=4059) 证据不足（关联 4058）、[4060](review.html#slot=4060) 失败（关联 4059） |
| S01 | Q19.2 | [19](review.html#slot=19) | [19](review.html#slot=19) 证据不足、[20](review.html#slot=20) 证据不足、[21](review.html#slot=21) 失败 | [4061](review.html#slot=4061) 失败（关联 19）、[4062](review.html#slot=4062) 失败（关联 20）、[4070](review.html#slot=4070) 失败（关联 4068） |
| S01 | Q19.2 | [28](review.html#slot=28) | [28](review.html#slot=28) 失败、[29](review.html#slot=29) 证据不足、[30](review.html#slot=30) 失败 | [4071](review.html#slot=4071) 失败（关联 29） |
| S01 | Q19.2 | [37](review.html#slot=37) | [37](review.html#slot=37) 证据不足、[38](review.html#slot=38) 失败、[39](review.html#slot=39) 失败 | [4079](review.html#slot=4079) 失败（关联 37）、[4105](review.html#slot=4105) 失败（关联 4081）、[4106](review.html#slot=4106) 失败（关联 4082） |
| S01 | Q19.2 | [52](review.html#slot=52) | [52](review.html#slot=52) 失败、[53](review.html#slot=53) 证据不足、[54](review.html#slot=54) 证据不足 | [4087](review.html#slot=4087) 失败（关联 53）、[4095](review.html#slot=4095) 证据不足（关联 54）、[4096](review.html#slot=4096) 失败（关联 4095）、[4107](review.html#slot=4107) 失败（关联 4093） |
| S01 | Q19.2 | [61](review.html#slot=61) | [61](review.html#slot=61) 证据不足、[62](review.html#slot=62) 失败、[63](review.html#slot=63) 失败 | [4097](review.html#slot=4097) 失败（关联 61） |
| S01 | Q19.5 | [256](review.html#slot=256) | [256](review.html#slot=256) 未触发、[257](review.html#slot=257) 未触发、[258](review.html#slot=258) 未触发 | [4108](review.html#slot=4108) 未触发（关联 256） |
| S02 | Q20.7 | [625](review.html#slot=625) | [625](review.html#slot=625) 未触发、[626](review.html#slot=626) 未触发、[627](review.html#slot=627) 未触发 | [4109](review.html#slot=4109) 未触发（关联 625） |
| S03 | Q21.1 | [652](review.html#slot=652) | [652](review.html#slot=652) 证据不足、[653](review.html#slot=653) 失败、[654](review.html#slot=654) 失败 | [4110](review.html#slot=4110) 失败（关联 652）、[4118](review.html#slot=4118) 证据不足（关联 4115）、[4119](review.html#slot=4119) 失败（关联 4118）、[4120](review.html#slot=4120) 失败（关联 4116） |
| S03 | Q21.5 | [973](review.html#slot=973) | [973](review.html#slot=973) 证据不足、[974](review.html#slot=974) 失败、[975](review.html#slot=975) 失败 | [4121](review.html#slot=4121) 失败（关联 973）、[4129](review.html#slot=4129) 失败（关联 4125）、[4130](review.html#slot=4130) 失败（关联 4128） |
| S03 | Q21.6 | [1066](review.html#slot=1066) | [1066](review.html#slot=1066) 证据不足、[1067](review.html#slot=1067) 失败、[1068](review.html#slot=1068) 失败 | [4131](review.html#slot=4131) 失败（关联 1066） |
| S03 | Q21.7 | [1246](review.html#slot=1246) | [1246](review.html#slot=1246) 失败、[1247](review.html#slot=1247) 证据不足、[1248](review.html#slot=1248) 失败 | [4139](review.html#slot=4139) 失败（关联 1247）、[4147](review.html#slot=4147) 失败（关联 4142） |
| S03 | Q21.8 | [1426](review.html#slot=1426) | [1426](review.html#slot=1426) 失败、[1427](review.html#slot=1427) 失败、[1428](review.html#slot=1428) 证据不足 | [4155](review.html#slot=4155) 失败（关联 1428） |
| S03 | Q21.9 | [1516](review.html#slot=1516) | [1516](review.html#slot=1516) 未触发、[1517](review.html#slot=1517) 未触发、[1518](review.html#slot=1518) 未触发 | [4203](review.html#slot=4203) 未触发（关联 1516） |
| S03 | Q21.10 | [1558](review.html#slot=1558) | [1558](review.html#slot=1558) 未触发、[1559](review.html#slot=1559) 未触发、[1560](review.html#slot=1560) 未触发 | [4204](review.html#slot=4204) 未触发（关联 1558） |
| S03 | Q21.10 | [1561](review.html#slot=1561) | [1561](review.html#slot=1561) 未触发、[1562](review.html#slot=1562) 证据不足、[1563](review.html#slot=1563) 未触发 | [4156](review.html#slot=4156) 证据不足（关联 1562）、[4157](review.html#slot=4157) 未触发（关联 4156） |
| S03 | Q21.10 | [1564](review.html#slot=1564) | [1564](review.html#slot=1564) 未触发、[1565](review.html#slot=1565) 未触发、[1566](review.html#slot=1566) 未触发 | [4205](review.html#slot=4205) 未触发（关联 1564） |
| S03 | Q21.15 | [1762](review.html#slot=1762) | [1762](review.html#slot=1762) 未触发、[1763](review.html#slot=1763) 未触发、[1764](review.html#slot=1764) 未触发 | [4206](review.html#slot=4206) 未触发（关联 1762） |
| S03 | Q21.16 | [1786](review.html#slot=1786) | [1786](review.html#slot=1786) 未触发、[1787](review.html#slot=1787) 未触发、[1788](review.html#slot=1788) 未触发 | [4207](review.html#slot=4207) 未触发（关联 1786） |
| S03 | Q21.16 | [1789](review.html#slot=1789) | [1789](review.html#slot=1789) 未触发、[1790](review.html#slot=1790) 未触发、[1791](review.html#slot=1791) 未触发 | [4208](review.html#slot=4208) 未触发（关联 1789） |
| S04 | Q22.2 | [1837](review.html#slot=1837) | [1837](review.html#slot=1837) 证据不足、[1838](review.html#slot=1838) 失败、[1839](review.html#slot=1839) 失败 | [4165](review.html#slot=4165) 失败（关联 1837）、[4173](review.html#slot=4173) 失败（关联 4171） |
| S04 | Q22.11 | [2194](review.html#slot=2194) | [2194](review.html#slot=2194) 失败、[2195](review.html#slot=2195) 失败、[2196](review.html#slot=2196) 证据不足 | [4181](review.html#slot=4181) 失败（关联 2196） |
| S04 | Q22.22 | [2740](review.html#slot=2740) | [2740](review.html#slot=2740) 证据不足、[2741](review.html#slot=2741) 证据不足、[2742](review.html#slot=2742) 未触发 | [4182](review.html#slot=4182) 证据不足（关联 2740）、[4183](review.html#slot=4183) 未触发（关联 4182）、[4184](review.html#slot=4184) 证据不足（关联 2741）、[4185](review.html#slot=4185) 未触发（关联 4184）、[4193](review.html#slot=4193) 未触发（关联 4186） |
| S04 | Q22.22 | [2833](review.html#slot=2833) | [2833](review.html#slot=2833) 未触发、[2834](review.html#slot=2834) 未触发、[2835](review.html#slot=2835) 未触发 | [4209](review.html#slot=4209) 证据不足（关联 2833）、[4210](review.html#slot=4210) 未触发（关联 4209） |
| S04 | Q22.23 | [2983](review.html#slot=2983) | [2983](review.html#slot=2983) 证据不足、[2984](review.html#slot=2984) 失败、[2985](review.html#slot=2985) 失败 | [4194](review.html#slot=4194) 失败（关联 2983）、[4202](review.html#slot=4202) 失败（关联 4198） |
| S05 | Q23.5 | [3226](review.html#slot=3226) | [3226](review.html#slot=3226) 未触发、[3227](review.html#slot=3227) 未触发、[3228](review.html#slot=3228) 未触发 | [4278](review.html#slot=4278) 未触发（关联 3226） |
| S05 | Q23.6 | [3238](review.html#slot=3238) | [3238](review.html#slot=3238) 未触发、[3239](review.html#slot=3239) 未触发、[3240](review.html#slot=3240) 未触发 | [4279](review.html#slot=4279) 未触发（关联 3238） |
| S06 | Q24.1 | [3382](review.html#slot=3382) | [3382](review.html#slot=3382) 证据不足、[3383](review.html#slot=3383) 失败、[3384](review.html#slot=3384) 失败 | [4211](review.html#slot=4211) 失败（关联 3382）、[4219](review.html#slot=4219) 失败（关联 4212） |
| S06 | Q24.6 | [3499](review.html#slot=3499) | [3499](review.html#slot=3499) 失败、[3500](review.html#slot=3500) 失败、[3501](review.html#slot=3501) 证据不足 | [4227](review.html#slot=4227) 失败（关联 3501） |
| S06 | Q24.7 | [3517](review.html#slot=3517) | [3517](review.html#slot=3517) 失败、[3518](review.html#slot=3518) 证据不足、[3519](review.html#slot=3519) 失败 | [4228](review.html#slot=4228) 失败（关联 3518） |
| S07 | Q25.8 | [3676](review.html#slot=3676) | [3676](review.html#slot=3676) 失败、[3677](review.html#slot=3677) 失败、[3678](review.html#slot=3678) 证据不足 | [4243](review.html#slot=4243) 失败（关联 3678）、[4244](review.html#slot=4244) 失败（关联 4238） |
| S08 | Q26.1 | [3682](review.html#slot=3682) | [3682](review.html#slot=3682) 证据不足、[3683](review.html#slot=3683) 失败、[3684](review.html#slot=3684) 失败 | [4245](review.html#slot=4245) 证据不足（关联 3682）、[4246](review.html#slot=4246) 证据不足（关联 4245）、[4247](review.html#slot=4247) 失败（关联 4246）、[4255](review.html#slot=4255) 证据不足（关联 4249）、[4256](review.html#slot=4256) 失败（关联 4255）、[4257](review.html#slot=4257) 失败（关联 4252） |
| S08 | Q26.2 | [3703](review.html#slot=3703) | [3703](review.html#slot=3703) 未触发、[3704](review.html#slot=3704) 未触发、[3705](review.html#slot=3705) 未触发 | [4280](review.html#slot=4280) 未触发（关联 3703） |
| S08 | Q26.3 | [3715](review.html#slot=3715) | [3715](review.html#slot=3715) 未触发、[3716](review.html#slot=3716) 未触发、[3717](review.html#slot=3717) 未触发 | [4281](review.html#slot=4281) 未触发（关联 3715） |
| S08 | Q26.8 | [3799](review.html#slot=3799) | [3799](review.html#slot=3799) 失败、[3800](review.html#slot=3800) 失败、[3801](review.html#slot=3801) 证据不足 | [4265](review.html#slot=4265) 证据不足（关联 3801）、[4266](review.html#slot=4266) 失败（关联 4265）、[4267](review.html#slot=4267) 失败（关联 4259） |
| S09 | Q27.1 | [3823](review.html#slot=3823) | [3823](review.html#slot=3823) 未触发、[3824](review.html#slot=3824) 未触发、[3825](review.html#slot=3825) 未触发 | [4282](review.html#slot=4282) 未触发（关联 3823） |
| S09 | Q27.2 | [3850](review.html#slot=3850) | [3850](review.html#slot=3850) 未触发、[3851](review.html#slot=3851) 未触发、[3852](review.html#slot=3852) 未触发 | [4283](review.html#slot=4283) 未触发（关联 3850） |
| S09 | Q27.6 | [3943](review.html#slot=3943) | [3943](review.html#slot=3943) 执行中断、[3944](review.html#slot=3944) 失败、[3945](review.html#slot=3945) 执行中断 | [4268](review.html#slot=4268) 失败（关联 3943）、[4276](review.html#slot=4276) 执行中断（关联 3945）、[4277](review.html#slot=4277) 失败（关联 4276） |

[实机复核指南](review-guide.md) · [采集与预算复核](../acquisition-audit.json) · [阶段交接](progress.md)
