# 第 11 组正式采集断点

2026-12-21 按用户要求，在 S01-03 的第 4,046 位补测收尾后暂停。OpenSpec 进度 73/86，下一项仍为 11.1。保留采集机的本地资料。仅续采当前变更，不启动 P2。

## 仓库与本机资料

Git 仅保留实现、测试代码、规格、审定配置与续采说明。本轮生成的冻结清单、场景快照、试跑与正式采集记录、数据库、归档及核验凭证保留在采集机。文中未标目录的本地文件均位于本说明所在目录。仅克隆仓库无法重放或接续本机实录。缺少原件时，依赖实测证据的测试和正式准入需要先恢复对应资料。可按[条件生成说明](../conditions/README.md)重建计划，不能用重建的计划代替实测依据。

## 已核验状态

- 最新只读来源为仓库根目录下的 `S/runs/s-q11-7de1vjsg`。来源链列在该目录的 `S/runs/tad-sim/prior-archives.json`。原件、前序目录及首测和试跑归档必须保留。不要在这些目录内重启、解锁或改写历史数据。
- 断点核验 `checkpoint-4046.json` 记录原库与服务、台账和清单指纹、20 次实际运行及下一批待派编号。已在临时副本验证恢复、逐条核对历史异常及补测，未发新车。启动前后的保护对象一致，没有未决尝试。
- 原始位置 252/4,026 已登记，其中 6 次实际运行，246 个位置为已核实的 82 组能力缺口 `capability-gaps.md`。另有 8 次诊断、6 次补测，均不计入正式分母。1 次初始化中断未产生实录。正式批次 ID 为 `Q28-formal-6da29a8093aa3406`。
- 部署 `deployment-4046.json` · 4,039 原始停派 `position-4039.json` · 补测依据 `repair-4039.json` · 4,046 实录与关键帧 `position-4046.json` · 采集记录 `collection.md`。4,039 仍为证据不足。首次无损封存因未合并 WAL 暂停，已核实日志合并 `wal-4046.json` 并复用同一运行号完成封存。进度中第二条开始记录为归档恢复。补测不得覆盖原判。
- 下一待派为 S01-03 第 2 次诊断，位置 **4,040**。该组尚余 4,040–4,045。随后按已核实场景续派。4–6、244–249 等位置仍需独立方向条件核验。S01 和 S02 的 208 组同向左借道例外不得外推，动态交通及其他专项仍需单独准入。

## 下次继续

在仓库根目录先读 `openspec instructions apply --change adapt-s-for-p1-baseline --json`，复查下列状态与断点一致。本次关闭后的台账 SHA-256 为 `8903c41f09180d1277707ab0d1bb6d9f8b93d73a227eda7bcc6353dc26359383`，无 WAL 或 journal。临时副本恢复只复制台账、地图、场景和未决尝试，已有录制按原来源读取。

```bash
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=S:S/maps:S/tools/tad_sim:S/tools/tad_sim/probes
src="$PWD/S/runs/s-q11-7de1vjsg"
df -h "$src"
sha256sum "$src/S/runs/tad-sim/batches.sqlite"
S/venv/bin/python -B S/tools/tad_sim/probes/formal_progress.py "$src"
```

确认没有其他仿真服务，复核磁盘预算，保留 50 GiB 和单车 1 GiB。80 GiB 以下预警。用独立 TTY 在本机启动以下命令。脚本会打印全新的隔离目录并持续运行。已有 4,039 → 4,046 关联，不重复传入 `--repair`。

```bash
ionice -c 2 -n 1 S/venv/bin/python -B S/tools/tad_sim/probes/formal_stage.py --resume "$src"
```

仅在新目录顶层（与 `before.json` 同级）创建空文件 `prepare` 作为标记，等 `progress.jsonl` 记录准入来源、逐项预检、历史场景和变宽场地重开、预检通过。重新核对正式计划 4,026 个原始位置、246 个未执行依据、两组既有绑定、10 份变宽场地、19 份历史绑定及当前版本，确认无未决尝试、无未闭合平台异常，下一待派为 4,040。核对通过后才在新目录独占创建 `dispatch`，内容为已审定的 `formal.APPROVAL` 和换行。不要移除已关闭来源目录的 `pause`，不要复用旧的 `dispatch`。保持磁盘和录制进度监控，停派按 采集记录 `collection.md` 处理。完成当前车后暂停，再退出本轮 TTY 并对新目录执行一次 `formal_stage.py --check`。

若版本、来源或指纹不符，先保留现场和原判，查明变化再恢复。独立复核历史 SQLite 时使用临时副本，避免改变准入原件的共享索引。
