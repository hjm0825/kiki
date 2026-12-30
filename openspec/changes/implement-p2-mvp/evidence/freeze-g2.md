# G2 正式采集前登记 · 2026-12-28

G2 是本阶段第 3 批独立验收，固定单 T100、C1.0.0 和同一套新 S。按原计划 M01–M12 各 3 次，逐次重置、真实采集、逐帧核对。只计算本候选的完整 36 次。保留 F、G1、实况失败与工程探针的原件，不混入本批。

## 冻结输入与变化

| 项目 | 内容与 SHA-256 |
|---|---|
| 规划和控制 | [G1 构建和判据](freeze-g.md)原样复核。P5 `/home/leador/p2-sim-build.YIAPfc/G1` 的 84 个实现输入摘要 `181dd3b93813a5a2ae651564e4b5dbd813f3fb609ec84be5e5589005f7a6727e`。规划程序 `7ebb13ffd022edc5da68fcabdbcbc193825e989f95fb3095a8b4aa9cfb31806a`。C1 独立控制版本与全部参数不变。 |
| S、场景和判据 | 综合测试场、单 T100 牵引车头、初态、晴天、种子 55、真实故障分支、预算和规则沿用 G1。采集端验证正式 273 项输入，规范化摘要 `eae7e9d7d8d872457502a56bb9fbe8df7de97f1c9674ba2ad65eba3d07885110`。原安全及性能阈值未变。 |
| G2 变更 | 仅更新 S 桌面的 `entry.js`、`native-replay.js`、`p2.js`，采集清单 `capture.py`，物理事件核验 `comparison.py` 和 `terminal_event.py`。详见[技术决定](decisions.md)及[工程实测](engineering.md)。 |
| 独立留存 | P5 `/home/leador/p2-sim-build.YIAPfc/G2-review/inputs.json` 及 357 个实际文件。清单文件摘要 `9faae97c9787b01e1fa33431b6f8033451e7a1ae24f658a9e86a01d0afa835f3`，全部路径与内容摘要的规范化摘要 `1a110deb4f70d306f32ee61e2b64882a58ec1259992a6ecad14106397aeb9d26`。 |
| 同条件核验 | 明示 `m04-single-scene-with-verified-goal-stop-v1`。M04 到达时仅在严格证明唯一初始投放和唯一终态诊断同时成立后单独核对物理投放。保留完整原始运动帧和诊断。其余[同窗规则](comparison-method.md)不变。 |

## 执行与复核

```bash
cd ~/planning-sim-dev
./S/p2-mvp.sh --build /home/leador/p2-sim-build.YIAPfc/G1 --acceptance
```

上方命令发起新批次，不用于打开历史记录。构建路径保留原名，G2 的全部程序和新 S 身份由本批次 `freeze.json` 确定。单实例、正式性能锁、主机连续采样、无并发编译测试及仿真。禁止实车、重测 P1 或修改历史运行。安全异常停止派发。

采集完成后分别复算 33 项主指标与 16 项分段诊断。按每次真实触发、回执、指令及仿真反馈确认终态，逐次从原生报告与播放列表点击。未触发、缺证、失败、不适用分列。M11、M12 的故障不得虚构为规划输出。保留 P1 原判和 10.12 历史缺证。独立 Windows 原生证据未取得，不能以闭环结果替代双平台门槛。
