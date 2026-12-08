# 安装态 GP 的 Route 与 TSP 公开回调

外部 CMake 工程通过 `find_package(route_planner)` 和安装的 `route_planner::route_planner` 链接，初始化真实 `RoutePlanner`，直接调用 4 个公开 C++ 方法。原版 DEB 解包安装前缀 OFF、ON 以及相同提交的 GCC 插桩安装前缀 OFF、ON 均执行同一组 11 次调用。44 次都取得实际回调响应，并收到 44 次真实 ROS 地图服务取图请求。组内比较包含返回 bool、路径或任务 ID、对象的故障码/证据、旧日志订阅与 ON 诊断快照。测试图有 S、A、B 两段路和零个停车点，使用独立 ROS 域和私有网络。测试程序提供路网消息，规划结果由正式库生成。[逐笔测试报告](report-01/README.md) · [44 笔完整输入、输出与原始行号](report-01/cases.json) · [独立消费者源码](consumer/callbacks.cpp)

## 调用语义

| 入口 | 实际成功 | 合法业务拒绝及故障时序 |
|---|---|---|
| `route_path_callback_impl` | 类型 10 返回 true，路线 SA、AB。 | 类型 12 在图中找不到停车点，返回 false、空路线，`currentPlanFault()` 变为 GP2009。实现层打印 ROS/glog；该次旧 `/system/logger` 订阅没有收到业务错误。 |
| `route_path_callback` | 返回类型是 void。传入的共享响应对象写入 SA、AB，之前的 GP2009 被清为 0。 | 类型 12 返回空路线，把已有 GP2008 替换为 GP2009；旧日志实收 GP2009，ON 实收对应序号的 GP2009 快照。之后普通请求恢复，ON 实收清零快照。 |
| `tsp_path_callback_impl` | S、B 返回 true 和任务 `job-B`，目标为 (20,0)。对象已有 GP2009 时，直接调用仍保留它。 | 单个 S 是合法消息，有效点数不足。干净对象返回 false、空点列和 GP2008；已有 GP2009 的对象返回 false、空点列，故障码保持 GP2009，但给旧故障增加了 `effective_point_count=1`。这两次直接 impl 调用均未发布旧日志事件。 |
| `tsp_path_callback` | 返回 void，将 `job-B` 写入传入的共享响应对象，完整保留进入前的 GP2009。在先前已公布 TSP 故障后，ON 发布成功清零快照。 | 单点输入实际向旧日志发布 GP2008，ON 发布 `tsp_points` 的 GP2008 快照。返回后对象仍是原来的 GP2009，原来的 stage、证据键值和格式化结果逐项相等。 |

ON 实测的发布状态序列为 0（启动）、GP2008（TSP 外层拒绝）、0（TSP 外层成功）、GP2009（Route 外层拒绝）、0（Route 外层恢复）。同序号可由定时器刷新；内部 `currentPlanFault()` 和已发布的故障快照可以同时处于不同状态。原版 DEB 的两种模式与对应插桩版在这组 11 项的返回、路径、内部故障和旧日志事件上一致。[DEB OFF 原始输出](deb-off-01/trace.jsonl) · [DEB ON 原始输出](deb-on-01/trace.jsonl) · [ON 控制台原文](deb-on-01/execute.log)

## 覆盖率与复核

SDK 计数来自与服务层相同的正式 GCC 11.4.0 插桩安装库。每种模式有 7 个产品库 TU 实际生成 gcda，节点可执行程序 main 的 gcno 按本层零执行保留。完整上下文含固定生产头，结构为 `{mode,commit,contexts}`。8 个 TU 的源坐标、函数签名位置、分支边顺序与已有库/服务计数全部匹配（OFF 3,013 处 TU 行实例、ON 3,127 处）。分母保持一致。库+服务之外两种模式都各增 5 个源码行、11 条 GCC 分支、0 个函数。[OFF 增量计数](gcov-off-01/export/contexts.json.gz) · [ON 增量计数](gcov-on-01/export/contexts.json.gz) · [OFF 增量键和散列](gcov-off-01/export/summary.json) · [ON 增量键和散列](gcov-on-01/export/summary.json)

新增计数位于 `route_planner.cpp:432,436,439,440,441`。独立 SDK 初始化了规划库，未进入正式节点程序中初始化全局心跳的 main，定时器真实输出 `publisher is not initialized`。此处按实际日志判定该条件，编译器把跳转计数归到一行也不能单独证明其他业务分支命中。[原始运行记录](deb-off-01/execute.log)

每个模式的 `build.json` 记录原版安装包和实际安装库 SHA，`link.txt` 和 `ldd.log` 记录下游真实链接，`completion.json` 记录二进制、原始输出和计数散列。正式 GP 提交为 `6e37572a92f76434b6ef6e21b580dba85d26f883`。原生产源码、既有安装和现场环境均保留。

## 重跑

在 A 工程根运行，选未用过的输出号。运行依赖[固定包及解包安装记录](../../full-01/deployment/README.md)与本批 `coverage-service/build-{off,on}-01` 的只读安装前缀。必要时先按相应构建回执恢复专用前缀。外部消费者在新临时目录编译；每次使用只读根、专有 PID/IPC/网络、私有回环和共享内存，运行上限 60 秒。

```bash
callbacks=runs/g0/20261124/full-02/sdk-callbacks
for mode in off on; do
    python3 -B "$callbacks/run.py" "$mode" deb 2
    python3 -B "$callbacks/run.py" "$mode" gcov 2
    python3 -B "$callbacks/export.py" "$mode" 2
done
python3 -B "$callbacks/report.py" 2 report-02
```
