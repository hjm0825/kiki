# P2 单 T100 闭环

这是 P2.0.0 全功能迁移前的内部里程碑。范围是新 S 平台中的单台 T100、P2 规划和独立 C1.0.0 控制。实车、完整九类专项和算法优化不在 MVP 范围内。正式 P2.0.0 仍须完成获批的全部迁移、九类专项和新 S 界面。

[阶段结论与逐次证据](../openspec/changes/implement-p2-mvp/evidence/acceptance.md) · [实施任务](../openspec/changes/implement-p2-mvp/tasks.md) · [接口契约](INTERFACES.md)

## 复核已有实录

[G3 冻结批次](../openspec/changes/implement-p2-mvp/evidence/batch-g3.md) 36/36 次符合，安全违规 0，双入口 72/72，另核对下一拍制动 18 次和 33 个决策点。Windows 原生证据待验，MVP 未整体通过。

在 P5 登录图形桌面，打开终端。以下命令仅打开已录批次。启动时先核对实录和地图，请等到工具栏可用。

```bash
cd ~/planning-sim-dev
./S/p2-review.sh S/runs/p2-mvp-agv71iqi
```

1. 默认进入场景编辑。点右上角「播放」，在左侧「项目录制」点「P2 MVP 验收报告」。在报告上方的搜索框输入 `m10`，选第 1 次，点「回放 · 5.00 s」。也可以从播放列表选择同一条。
2. 在验收报告对应行的「原因与证据」列展开「关键时刻与超限项」，点事件直接定位到该帧。进入回放后，打开右侧「时间线与证据」，检查 T100 在地图中的位置、全局路径、局部轨迹、决策、控制回执和曲线。
3. 在 M10 的 5.00 s 处，右侧「当前决策及原因」显示输入过期和控制实收。需要详细信息时可展开「保护与制动」。点「查看下一拍实际」，检查 5.05 s 的实测制动 0.1556438 与车速变化。点「时间线与证据」，向下展开左侧「本帧原始证据」查看上下文、授权、指令和实测值。窗口较小时可点面板右缘滚动条翻页。
4. 点「验收报告」返回，在该行的「原因与证据」列展开「六维指标与分段诊断」查看各项判定。M08、M09 的「用户暂停」对应原始码 `operator:user`，解除该项不会清除上游暂停。若右侧面板保留了上次的滚动位置，向上滚动到「当前决策及原因」可见暂停来源。M11、M12 的规划工作进程故障后不再产生有效计算回包，缺失的服务分段独立保留。查看 F 批超限时可点「定位」跳转对应时刻。状态、触发、停稳、指标、缺证分别判定。未录全、未运行和不支持的场景没有完整实录入口。

另一个便于核对的入口是 `m09` 第 1 次。报告定位到 10.00 s 后点「上一事件」，9.00 s 同屏显示用户解除请求已受理、上游暂停仍有效。再点「下一事件」到 12.00 s，最后的暂停已解除。点「查看下一拍实际」到 12.05 s，核对车体开始移动。[普通启动与窗口复核记录](../openspec/changes/implement-p2-mvp/evidence/engineering.md#g3-普通入口补查)。

用本机 G3 快照复算，无需启动新仿真。两项均检查已有文件，包括时限原件和实际调度包。

```bash
bash /home/leador/p2-sim-build.YIAPfc/G3-review/recheck.sh
bash /home/leador/p2-sim-build.YIAPfc/G3-review/recheck.sh playback
```

[G3 逐次运行索引](../openspec/changes/implement-p2-mvp/evidence/runs-g3.csv) · [同窗观测](../openspec/changes/implement-p2-mvp/evidence/pairs-g3.csv) · [G2 结果与历史复算入口](../openspec/changes/implement-p2-mvp/evidence/batch-g2.md) · [G1 原始结果](../openspec/changes/implement-p2-mvp/evidence/batch-g.md) · [首批 F 失败原件](../openspec/changes/implement-p2-mvp/evidence/batch-f.md)。在上述桌面启动命令中换用 `S/runs/p2-mvp-7gdrfgjj` 可打开 F，M04 第 3 次保留控制拒绝和原始录制。F 的离线复算使用原版隔离快照。

原始数据和桌面点验证据位于 P5 本机的 `S/runs/` 内。读取这批结果需要保留批次目录、复核目录、采集时的输入文件和已有 P1 冻结样本。不能用后来的工程测试替代本批证据。

## 构建独立核心

在仓库根目录运行以下命令。默认的 C++17/CMake 工程不需要 ROS 2 或 S 平台。选择一个新的构建目录。

```bash
cmake -S P2 -B build-p2 -DCMAKE_BUILD_TYPE=Release
cmake --build build-p2 --config Release
ctest --test-dir build-p2 -C Release --output-on-failure
```

跨平台对照方法和 Windows 待验证项见[移植记录](../openspec/changes/implement-p2-mvp/evidence/portability.md)。

## 代码位置

| 位置 | 职责 |
| --- | --- |
| `contracts/` | 公共业务类型、时钟、故障和版本约束 |
| `core/task_manager/` | `mission` 维护队列与状态机，`navigation` 和 `operation` 分别管理导航与作业 |
| `core/{map,gp,ld,lp}/` | 地图、全局规划、局部决策和局部规划 |
| `adapters/` | ROS 2、仿真与控制接入。C1 独立执行，底盘命令源唯一 |
| `apps/` | 组装和调度各模块 |
| `tests/` | 模块、接口、记录、指标和桌面集成测试 |
| `tools/` | 运行索引、证据核对、六维复算及回放验证 |

## 采集边界

仿真适配需要 P5 已安装的新 S、C1.0.0 与隔离的本机通信环境。运行命令和冻结依据见[采集前核对](../openspec/changes/implement-p2-mvp/evidence/freeze-g3.md)。正式采集只运行一个实例，采集期间停用其他构建、仿真和回放。新候选需重新核对输入并另建批次。保留原失败和缺证，禁止覆盖历史结果。
