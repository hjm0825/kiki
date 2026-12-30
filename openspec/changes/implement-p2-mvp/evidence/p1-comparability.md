# P1 对照候选与比较边界

核查时间为 2026-12-27。只读核对 [P2 首轮输入](../../../../P2/adapters/simulation/scenarios.py)、[P1 冻结条件](../../adapt-s-for-p1-baseline/evidence/conditions/plan.json.gz)、[Q28-R1 末次凭证](../../adapt-s-for-p1-baseline/evidence/formal/snapshot-R1-4283/verification.json)和 584 份完整实录的原始清单。未加载或重跑 P1，未改原判。

**没有可用于六维全量直接相减的同条件批次。** M04 和 M05 有匹配物理输入的正式原始样本。保留同一外部事件下的实测子项对照，并逐项证明 P2 录制、触发、环境及统计窗口。M01 和 M06 缺少对应正式输入。

## 对照选择

| MVP | 既有录制或原始位置 | 用途和限制 |
|---|---|---|
| M01 直道 | [Q18 A](../../adapt-s-for-p1-baseline/evidence/first/s-q18-tohmrtp7/README.md) `4f25a123028290078e61b94bc2979efe` | 同起终点，首测场地指纹以 `2413a126` 开头，当前为 `29ddafbb`。正式同场地的无初始障碍样本 [259–261、268–270](../../adapt-s-for-p1-baseline/representative/review.html#slot=259) 均有行驶中投放事件，不能当作无障碍直达。 |
| M04 左绕 | [1–3](../../adapt-s-for-p1-baseline/representative/review.html#slot=1) · S01-01 Q19.1 · `S01-d983853d39861cfa` | 基础左绕回归义务相同。1、2 平台有效且触发，P1 均停车至时限，未完成绕行。3 证据不足。诊断 4027–4033 和补测 4034–4035 独立保留，禁止替补原始第三次。 |
| M04 相同物理输入 | [16–18](../../adapt-s-for-p1-baseline/representative/review.html#slot=16) · Q19.2 及 [103–105](../../adapt-s-for-p1-baseline/representative/review.html#slot=103) · Q19.3 | 均平台有效且触发。输入摘要与 Q19.1 相同，分别考察稳定绕行宽度、绕行侧别与切换。仅分组补充物理观测，不能替代 Q19.1 的通行义务。Q19.4 的 [211–213](../../adapt-s-for-p1-baseline/representative/review.html#slot=211) 无完整实录。 |
| M05 持续封路 | [250–252](../../adapt-s-for-p1-baseline/representative/review.html#slot=250) · S01-08 Q19.5 · `S01-19e1fc6a802158e2` | 均平台有效且触发。常驻全幅障碍，无清障事件。按相同观测长度或共同停车事件对齐，不能将未到达按普通导航处理。[13–15](../../adapt-s-for-p1-baseline/representative/review.html#slot=13) 和 Q18 C 具有停稳后移除事件，排除。 |
| M06 行人横穿 | [2983–2985、3004–3006](../../adapt-s-for-p1-baseline/representative/crossing-review.md) · Q22.23 | P1 在 (375,80) 到 (320,80) 之间，按车头距横穿线 5 m 或 8 m 触发，后一组还含停留、漏检。M06 在仿真 12 s 于 (160,324) 创建行人，向 (160,337) 行进。道路、触发机制及路径不同，禁止相减。 |

比对按 `verification.records[运行号].source` 查原件，限定正式地图、起点 (140,330)、终点 (220,330) 的误差各不超过 1 mm，检查初速、朝向、事件、持续时间及真实执行状况。M04、M05 对应样本均为单 T100 牵引车头，车型指纹以 `1305ec95` 开头。步长 50 ms，交通种子 55，感知种子 1，理想感知 20 Hz，前 25 m、后 5 m、左右各 10 m。直道限速 1.5 m/s，物理左界 4.5 m、右界 1.5 m。M04 在 (180,330) 放置 2 × 2 × 1 m 障碍，M05 在 (180,331.5) 放置 2 × 6 × 1 m 障碍。二者均从 0 ms 起静止，原生编号 1，朝向 0。

## 可复查的原始事件

时间为各自 SDK 仿真毫秒。P1 的 `visible` 取首次可见，`stopped` 为车辆已经起步后实速绝对值连续 1 s 不超过 0.05 m/s 的首次确认。该事件可用于两端对应物理时间线。P2 的任务停稳回执继续要求 C1 实测不超过 0.005 m/s 满 1 s。

| 原始位置 | P1 运行号 | 派发 | 首次可见 | 确认低速 | 可见至确认低速 |
|---|---|---:|---:|---:|---:|
| 1 | `924adeea053a48efb679539e257553fe` | 2300 | 19150 | 25500 | 6350 |
| 2 | `0ae2eca9e6ba47dfa86f862bb4296aef` | 2350 | 19250 | 25550 | 6300 |
| 250 | `df6219fd2f624608b5f6a367edd916f2` | 2250 | 19300 | 25600 | 6300 |
| 251 | `acb1734b0d2548d982d35687751ff528` | 2350 | 19150 | 25500 | 6350 |
| 252 | `2b1418bb94804cdcae1afc6afa8f53d3` | 2350 | 19450 | 25700 | 6250 |

- 在[基线版本报告](../../adapt-s-for-p1-baseline/evidence/formal/snapshot-R1-4283/reports/基线版本.json)查 `data.recordings[运行号]` 的 `key_frames`、`rep`、`kind`、`condition`。用运行号匹配 `data.attempts[].id`，读取 `result.platform`、`triggered`、`not_applicable`、`metrics`、`verdicts`。位置 1 有一次未产出录制的初始化中断，不能按位置取第一条尝试。可从[位置 1 逐次证据](../../adapt-s-for-p1-baseline/evidence/formal/position-1.json)及[原始清单](../../../../S/runs/s-q11-5pf6rjq9/S/runs/tad-sim/runs/924adeea053a48efb679539e257553fe/manifest.json)复核。
- 对齐同一事件后，按[正式指标公式](../../../../S/tools/tad_sim/campaign_metrics.py)和[静障适用性规则](../../../../S/tools/tad_sim/formal_review.py)复算。M04 的到达率只可用符合基础目标的有效样本，P1 未闭合绕行段的绕行距离、换侧次数和到达误差保留缺项。M05 只比较共同停车窗口内的实测量，180 s 持续观察与提前结束不能混算。无相同窗口时同列原值并说明差异，不算差值。两端的最近净距都需检查车辆是否实际通过，不能用早停获得的远距离推断绕障更安全。
- P1 的 C1.0.0 经 `t100-ros-v1` 接收旧接口，P2 经[新适配器](../../../../P2/adapters/control/frozen.py)加载冻结核心和配置。需要核对参数、车辆、实测天气、实际指令与回执。P1 宽度回读和独立方向授权的已知限制保留，不能从同一外部场地推断内部权限、输入话题和调度时延等同。
- [任务 10.12](../../adapt-s-for-p1-baseline/tasks.md)仍缺历史并行负载证据，保留 93/94。[采样复核](../../adapt-s-for-p1-baseline/representative/portable/sampling-review.md)中 250、251、252 均在存在交叠迹象的后车列表。历史 CPU、内存、时延、超时保留原值，不能将变化归因于算法。缺证、未触发、不适用和失败分别记录，不改 P1 原判，MVP 也不替代 P2.0.0 正式迁移验收。
