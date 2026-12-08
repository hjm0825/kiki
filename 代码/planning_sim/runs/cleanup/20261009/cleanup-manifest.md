# 2026-10-09 工程证据清理清单

- 状态：已执行并完成复核
- 工程根目录：`/home/leador/planning_sim`
- 清理前目标占用：约 5.1 GiB（`du -sch`）
- 原因：删除未引用的中间启动、重复通过、失败试跑、旧备份和可再生构建日志
- 恢复限制：工程根目录不是 Git 仓库；删除的原始运行数据不能通过 Git 恢复

## 明确保留

- `docs/Codex交通灯与强制复核工作流.md`
- `docs/Codex协作开发工作流复盘.md`
- 正式需求、设计、使用说明、S2～S8 与 Extra Task 1 验收文档
- `log/startup-20260928-160539`
- `log/startup-20260928-162655`
- `log/startup-20260928-163829`
- `log/startup-20260928-165959`
- `log/startup-20260928-171430`
- `log/startup-20260929-103958`
- `log/startup-20261008-165954`
- `log/startup-20261008-171755`
- `log/startup-20261008-173629`
- `runs/s7/glog`
- `runs/s7/simulation-traffic-fix-20260924-111312.log`
- `runs/field-analysis`

## 授权删除

### 文档旧备份

- `docs/CARLA_ROS2仿真平台详细设计与实施手册.md.orig`
- `docs/S7_RViz2操作面板与场景编辑实施记录.md.orig`
- `docs/S8障碍停车重复运行与交付验收记录.md.orig`
- `docs/archive/AGENTS.md.20260929-before-generic-template.bak`

### 可再生或重复的 runs/ws 证据

- `ws/log`
- `runs/recovery`
- `runs/.simulation-session`
- `runs/codex-workflow`
- `runs/s6/turn-retry-20260923-162321.json`
- `runs/s6/turn-retry-20260923-162321.jsonl`
- `runs/s8/startup-20260924-161646`
- `runs/s8/startup-20260924-171326`
- `runs/s8/startup-20260924-172601`
- `runs/s8/startup-20260924-172618`
- `runs/s8/startup-20260924-172650`

### 未引用的启动和任务会话

- `log/startup-20260929-180630`
- `log/startup-20260929-180712`
- `log/startup-20260924-181951`
- `log/startup-20260928-130732`
- `log/startup-20261008-162420`
- `log/startup-20261008-141936`
- `log/startup-20261008-171729`
- `log/startup-20260929-180810`
- `log/startup-20260924-181046`
- `log/startup-20261008-114149`
- `log/startup-20260924-181610`
- `log/startup-20260924-174048`
- `log/startup-20261008-172541`
- `log/startup-20260929-180641`
- `log/startup-20261008-172424`
- `log/startup-20261008-133918`
- `log/startup-20260929-180542`
- `log/startup-20260929-180758`
- `log/startup-20261008-141759`
- `log/startup-20261008-141756`
- `log/startup-20260929-180617`
- `log/startup-20261008-134953`
- `log/startup-20261008-135011`
- `log/startup-20260929-142728`
- `log/startup-20260929-180859`

`startup-20260929-180859` 含两个未被正式报告引用的 NOT PASSED 任务；用户在知悉项目默认保留失败证据的约定后，明确授权按清理建议删除。

## 执行结果

- 删除命令：成功，退出码 0
- 删除目标复核：全部不存在
- 用户指定的两份 Codex 文档：均存在
- 正式验收日志复核：9 个保留会话均存在
- S7 两套待归并原始证据和 `runs/field-analysis`：均存在
- `ws/log`：已清空并重建为空目录，后续 colcon 构建会重新生成内部日志
- 清理后占用：`docs` 320 KiB、`runs` 715 MiB、`log` 6.8 GiB、`ws/log` 4 KiB
- 按清理前目标统计，本次释放约 5.1 GiB
