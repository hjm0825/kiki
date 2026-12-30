# G3 正式采集登记 · 2026-12-28

G3 是单 T100 MVP 第 4 批独立候选。依[批准范围和 12 项预期](../../design-p2-planning/review/mvp.md)，每项独立采集 3 次。保留 [F 失败](batch-f.md)、[G1](batch-g.md)、[G2](batch-g2.md)及[工程探针](engineering.md)，不同批次的对照和通过数不相加。

## 输入核验

- 本机 `/home/leador/p2-sim-build.YIAPfc/G1` 的 84 项实现、规划程序、场地、车型与独立 C1.0.0 同 [G2](freeze-g2.md)。实现清单规范化摘要 `181dd3b93813a5a2ae651564e4b5dbd813f3fb609ec84be5e5589005f7a6727e`，规划程序 SHA-256 `7ebb13ffd022edc5da68fcabdbcbc193825e989f95fb3095a8b4aa9cfb31806a`。不连接实车，不调用 P1 运行进程。
- 对照 G2，正式输入变更为 P2 的 `tools/catalog.py`、`tools/viewer.py`、`tools/assess.py`、`tests/native_review.py` 和 S 的 `tools/tad_sim/desktop/p2.js`。报告和录像独立核对，控制拒绝与规划许可分列。未证实的时限指标不得标作通过。保留先前真实失败的原始回执，参见[技术决定](decisions.md)。
- 单车初态、晴天、种子 55、场景、故障分支、时钟、原规则与安全门槛均与 G2 一致。正式入口还复核 M04 单对象及终态证据规则。273 项平台、验收与复核输入的规范化摘要 `107aa0b7cfad2b773d8cf93fd9c60850d160c85a7dbd35a16a0361302221fcf9`。全部 357 项独立保存于 `/home/leador/p2-sim-build.YIAPfc/G3-review/`。规范化总摘要 `af29b6fab16aa25ae54b59b0fbf733aa4f623cde6688e80275a507a2ef3407d3`，`inputs.json` 文件 SHA-256 `301a0f9226bdc5fa073bb17c160c5f0ef1eaad357783d5d4504b62f8abccd8f7`。

## 执行顺序

先完成反例、真实历史失败、缺录入口与实况点验。确认地图库、运行身份和历史快照后，核对本机没有其他构建、仿真、点验或性能采集。以下命令会新建候选批次，只用于正式采集。

```bash
cd ~/planning-sim-dev
./S/p2-mvp.sh --build /home/leador/p2-sim-build.YIAPfc/G1 --acceptance
```

1. 单实例，使用独占性能锁和主机连续采样。保留各次输入、实测车体和控制指令配对、时限回执、故障、失败原件及终态。检测到安全异常停止派发。保留实际触发状态。
2. 采集后按 [33 项主指标、16 项服务诊断](metrics.md)和[同条件规则](comparison-method.md)复算。停稳和动作起点按各自事件记录。历史 10.12 缺证不用于性能优劣归因。
3. 在同一新 S 打开全部已录制运行，逐次实点报告和播放列表。逐行读取屏幕判词、运行编号、按钮及录制状态，核对原因原码。另核撤权与下一拍施加制动。对 M04 障碍占用和回归、M05 请求停车及停稳、M08 用户暂停与恢复、M09 两个暂停来源，在固定时刻抽查中文显示与原始回执。额外诊断点不替代功能、触发和安全判定。
4. 未通过、缺证、未执行和未覆盖事项分别保留。须另核 [Windows 原生构建和对照](portability.md)。双平台证据齐备前不认定 MVP 通过，暂不启动正式版。
