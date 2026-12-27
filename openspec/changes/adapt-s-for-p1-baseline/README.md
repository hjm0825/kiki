# P1 代表性基线复核

2026-12-27 的末次快照为 `snapshot-R1-4283`，唯一关闭来源为 `s-q11-hqhb4u4e`。采集、诊断和末次复查均已关段，无下一待测项。[平台适配任务](tasks.md)完成 93/94，[节点 6.3](../design-p2-planning/tasks.md)待用户实机签认。请勿按历史操作记录恢复派车。

## 先看哪些材料

1. 从[验收入口](representative/portable/acceptance.md)和[复核指南](representative/portable/review-guide.md)了解原判与证据边界。优先核查[四组共 16 个位置](representative/portable/delivery4283/priorities.md)的违规通行和错误恢复证据。追加调查后仍有 [17 组未核清](representative/portable/critical-review.md)。重大安全缺证未解释前不能签认。
2. 从 Git 检出本分支后，用浏览器直接打开[逐位置索引](representative/portable/review.html)或[实机点验清单](representative/portable/desktop.html)。可离线筛选 4,283 个位置，查看原判、关键帧时刻、补测关系和点验记录。GitHub 网页只显示 HTML 源码。标注“采集机”的文件须在原目录查阅。
3. 对照[关闭凭证](evidence/formal/checkpoint-R1-s-q11-hqhb4u4e.json)、[实录与六表摘要](evidence/formal/snapshot-R1-4283/verification.json)、[540 项实机回执索引](representative/desktop-review.json)及[交付核验记录](representative/portable/delivery4283/README.md)。540 项包括 26 个演示时刻、440 个失败入口、64 个缺证入口、7 类不支持依据和 3 份中断说明。后两类仅核查依据。
4. [任务 10.12](tasks.md)仍未勾选。早期 360 次实发缺少统一的作业区间登记，[48 对相邻采样](representative/portable/sampling-review.md)存在交叠迹象。现有证据无法排除并行工作对性能采样的干扰。[性能时序复核](representative/portable/delivery4283/cpu-order.md)保留原值。后续重测也无法补证历史作业状态。

## 口径与报告

[冻结选样](representative/selection.md)保留 1,342 组条件，每组 3 次，共 4,026 个原始位置。实发 330 次，平台有效 301 次，触发 253 次，算法通过 0 次。其余为 252 个已证不支持、[81 个待接入](representative/waiting.jsonl)和 [3,363 个延期](representative/deferred.jsonl)。另计 175 次诊断和 82 次补测。共 584 份完整实录及 3 份独立中断。3943 → 4268、3945 → 4276 → 4277 保留各次记录，补测不覆盖原判。

| 六份正式报告的 Git 副本 | 查阅内容 |
| --- | --- |
| [基线总览](representative/portable/reports/基线总览.json.gz) | 分母、覆盖与状态 |
| [九类专项](representative/portable/reports/九类专项.json.gz) | 分项条件和结果 |
| [失败用例](representative/portable/reports/失败用例.json.gz) | 失败位置与回放依据 |
| [能力缺口](representative/portable/reports/能力缺口.json.gz) | 不支持、未触发与缺证 |
| [稳定性](representative/portable/reports/稳定性.json.gz) | 重复、诊断及补测 |
| [基线版本](representative/portable/reports/基线版本.json.gz) | 版本和配置 |

六表和[选样起点](representative/portable/checkpoint-103.json.gz)仅将本机工程绝对路径替换为 `@PROJECT_ROOT@` 后用 gzip 压缩。可用 `gzip -dc 文件名.json.gz` 查看。报告内的原始路径和哈希对应采集机原件。[副本清单](representative/portable/manifest.json)分别记录原件、替换后的 JSON 及压缩文件的 SHA-256。页面副本另做链接和截图占位处理，保留源页摘要。

## 在仓库根目录核验

```sh
r=openspec/changes/adapt-s-for-p1-baseline/representative
python3 -B "$r/portable_review.py" --check
node "$r/test_review_page.mjs" --portable
```

Python 3.10 以上标准库可核验副本、冻结条件、待接入和延期明细、六表与关闭凭证的一致性。Node.js 另测逐位置页面的离线交互。两条命令都不启动平台。核验只覆盖已交付的文件与摘要，无法代替原生窗口点验、逐帧复算或用户签认。

### 离线回归的原件依赖

以下 157 项检查使用[项目 Python 环境](../../../S/README.md)，需 pytest、PyYAML、pyproj 等依赖。Git 不包含虚拟环境。先按上文设置 `r`，再从仓库根目录用 Bash 执行。

```bash
export PYTHONPATH="S/tools/tad_sim:S/tools/tad_sim/probes:$r:S/adapter:S:S/maps"
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 S/venv/bin/python -B -m pytest -p no:cacheprovider -q \
  "$r"/test_{review_desktop,desktop_review_receipts,sampling_review,stability_summary,critical_review,acceptance_review,stage_review,recovery_review}.py \
  -k 'not first_cases_and_frozen_inputs and not forecasts_are_pinned_to_closed_head'
```

另有 8 个依赖本机原件的用例。仅在采集机上移除上述 `-k` 筛选，原样运行全部 165 项。

- `test_first_cases_and_frozen_inputs` 读取[七项首测准入](evidence/first/s-q18-tohmrtp7/campaign-evidence/admission.json)、19 份回执以及[冻结依据](representative/prerequisites.json)。43 份首测底稿含 21 张截图，底稿原件留在采集机。随附[正式采集冻结配置](evidence/formal/preflight.json)和[判定范围原稿](evidence/formal/README.md)，原稿状态按当时保留，最终确认见[范围凭证](evidence/formal/scope-approval.json)。
- `test_forecasts_are_pinned_to_closed_head` 的 7 个预算反例直接读取原版 `evidence/formal/checkpoint-103.json`。Git 保留路径替换后的压缩副本，不能直接替代原件的 SHA-256。

## 采集机原件和恢复条件

Git 未包含 `S/runs/`、数据库、SDK 日志、临时环境、截图、原始录制、逐车回执和中间快照。历史设计、试跑、交接、诊断文档及脚本沿用原采集目录结构。文档中指向这些材料的相对路径依赖本机。缺档时应从受控备份恢复原目录并校验摘要，不能从 Git 副本补造凭证。

- 从[末次断点](evidence/formal/resume.md)进入本机 `representative/acceptance.md`、`representative/review.html` 和 `representative/desktop.html`。原始六表位于 `evidence/formal/snapshot-R1-4283/reports/`。这些路径相对于本变更目录。
- [逐位置原件清单](representative/portable/links.json.gz)保留 2,415 个文件路径和 SHA-256。另见 [desktop-review.json](representative/desktop-review.json) 中 1,610 个点验文件的路径和摘要。两份路径均以原始 `representative/` 为起点。原始录制按各自来源及运行号分布在多个本机归档中。
- 仅在原采集机工程和依赖齐备时运行 `python3 -B "$r/portable_review.py" --check-source`，额外逐文件核对上述两份清单、还原六表路径并对比原件摘要。原生复核仍需本机 TAD Sim、已部署模块、原始归档和桌面环境。停止状态及剩余预算不构成新增采集授权。
