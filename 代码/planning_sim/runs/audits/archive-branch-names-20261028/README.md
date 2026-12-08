# 2026-10-28 归档目录显式标注来源分支

状态：两批目录已按用户授权调整，当前契约/索引及通用规则同步完成。44 个既有文件（含 9 个归档包）改名前后 SHA256 一致，两个目录 inode 保持；从新位置各读取一个成员并核验成功。结果见 [verification.json](verification.json)。未改原始证据或 Git 分支，未提交/推送。

## 精确映射与读取入口

本机资料库根仍为 `/home/leador/hjm_ws/仿真归档数据`，两批归档操作来源分支均为真实拼写 `fearture`，工作区为 `planning_sim-A`。新目录表达工程、归档时分支、日期/批次号；不从任意工作区名推断分支，也不把归档时分支反推为所有历史数据的生成分支。

| 稳定记录 ID / 原目录 | 当前库内相对目录 |
| --- | --- |
| `planning_sim-A-20261027-933707d` | `planning_sim__fearture__20261027-001` |
| `planning_sim-20261028-001` | `planning_sim__fearture__20261028-001` |

旧目录现在不存在，没有建立兼容 symlink。当前定位必须由 [工程数据索引](../../../runs/GIT_EVIDENCE_SCOPE.md) 取得表中当前目录，拼接契约确认的资料库根，再按原清单 `archive` 和 `path` 查包及成员。原记录 ID 不变，不能继续把 ID 直接当目录名。

历史 `plan.json`、`result.json`、README、归档内备份中的 `archive_root`、`archive_relative_directory`、`batch_id` 及旧 `cd` 示例保持原字节，表示当时身份/出处，不作为当前路径。复核这些历史报告时，先由当前索引和批次内新增 `LOCATION.json` 找到现址，再执行包校验和独立提取。未来分支改名/合并/删除，不追改历史来源标签。

`LOCATION.json` 是本次改名事件的定位记录，不另建一套可独立更新的工程索引。已有 `SHA256SUMS` 和 `METADATA_SHA256SUMS` 原字节不变且仍全部通过，覆盖各自原文件集合；新增 LOCATION 的 SHA256 独立记在本次 rename-plan/verification 中，没有把它冒充原清单已覆盖的文件。

## 修改与核验范围

- 修改 `AGENTS.md`、`PROJECT_CONTRACT.example.md` 的命名规则：目录显式带归档时来源分支，安全处理特殊字符，记录身份/版本仍以元数据为准。
- 更新正式契约的当前任务、职责映射和第 11 节，以及 `runs/GIT_EVIDENCE_SCOPE.md` 的当前目录列、旧标识对应和读取顺序。旧历史记录不批量替换，保留条件不变。
- 只读查过原工作区和 B 的根 README、契约、数据索引及 docs 文档，未发现这两旧归档目录的当前引用；未修改其他 worktree。当前项目运行脚本也未发现引用，无需改业务入口或运行仿真。
- 执行前校验两目录非 symlink、新目标不存在、同一文件系统、两份工程/库内清单一致、44 个既有文件及其校验记录；可见占用检查未发现打开的归档文件。
- 改名后检查原目录不存在、新目录 inode 与原目录相同、文件集合仅各增 LOCATION、全部既有文件大小/SHA256 不变、原校验文件有效、两份清单与工程一致。
- 从新第一批读取 `s7.tar.gz` 内 `runs/s7/simulation-recovery-20260924-103736.log`；从新第二批读取其首个清单成员。大小及 SHA256 与原清单一致；未提取回工程，未重做所有包的逐成员解压。

独立只读审查见 [independent-review.json](independent-review.json)。其入口建议已落实；最终包级全量哈希与样本读取由主代理完成，未冒称独立 reviewer 重做了这些验证。

## 中间失败与接续

首次尝试 `renameat2(RENAME_NOREPLACE)` 被资料库所在 eCryptfs 以 EINVAL 拒绝，没有发生改名；后续验证在“旧路径应不存在”的断言处停止，也没有记为成功。已核对两旧目录仍完整、inode 一致、两新目标均不存在，见 [attempt-1.json](attempt-1.json)。

随后采用本机 GNU mv 8.32 的 `--no-clobber --no-target-directory`，逐批同盘改名，禁止覆盖既有目标；改名后 inode 保持，未复制后删除。各阶段追加记在 [rename-events.log](rename-events.log)，首轮失败没有被最终成功覆盖。

## 备份、恢复与保留

修改前四份治理文件位于 `before/`，来源分支/提交及指纹见 [before/manifest.json](before/manifest.json)。精确路径、44 个原文件指纹和新增说明指纹见 [rename-plan.json](rename-plan.json)。大归档没有复制第二份；同盘目录改名的恢复点是精确逆映射及现存完整数据。

如确需回退，先确认没有后续迁移或更新、旧名称未被占用、目录身份及全部原文件仍吻合，再按表逐项禁止覆盖地改回，定点恢复当前契约/索引；保留后续用户修改和已有迁移记录，不运行宽泛移动/删除。此为恢复说明，不授权自动回退或删除唯一归档。

轻量报告和映射长期保留。小型 `before/` 及 `prepared/` 说明副本用于本轮恢复/比对，保留至用户接受且有可验证的等价恢复点；2026-11-28 复查，日期与事件同时满足后再进入精确处置审查，不自动删除。两批归档原有到期/失败/回退条件不因改名重置或缩短。

## 最终审查

最终文档 diff、Markdown 表格/链接、当前目录映射、治理文件备份及目标外 tracked 状态检查见 [final-review.json](final-review.json)。本轮没有新增数据清理、修改源码/地图/当前环境、改动已有删除集合或运行构建/仿真；未消除既有 CSV、原始流来源或完整备份方面的未决项。
