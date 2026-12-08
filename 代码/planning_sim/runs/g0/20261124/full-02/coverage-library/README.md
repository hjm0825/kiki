# 固定 GP 的库测试源码覆盖率

GCC 11.4.0 的 `--coverage -O0` 针对 `global_path_planner@6e37572a92f76434b6ef6e21b580dba85d26f883`。库层每种配置跑完首批 101 个命名用例和 1 个包含 6,804 个组合的阿克曼搜索用例。两种配置都得到 102 个 completed，失败、缺失、跳过均为零。逐文件、逐行、逐函数和逐分支结果见[率表及全明细](report-03/README.md)。[OFF 用例回执](off-03/run-01/results.json)和 [ON 用例回执](on-03/run-01/results.json)逐项关联 JUnit。

| 库测试覆盖的正式源码 | 行 | GCC 分支 | 函数 |
|---|---:|---:|---:|
| 诊断 OFF | 1,793 / 2,757（65.03%） | 2,161 / 8,804（24.55%） | 111 / 155（71.61%） |
| 诊断 ON | 1,828 / 2,871（63.67%） | 2,198 / 9,349（23.51%） | 113 / 162（69.75%） |

最终使用试次 03。首轮库驱动令故障库使用 C++17，正式模块采用 C++14，此差异使 `PlanFault::format()` 第 136 行的 GCC 分支数分别为 24、22。复验按正式编译命令重编该翻译单元，重新链接并运行整套用例。与服务层逐一核对后，OFF 的 3,013 个 TU 内行记录、184 个函数实例及 ON 的 3,127 个行记录、191 个函数实例全部对齐，零条分支布局差异。[首次发现](layout-first-01.json) · [正式口径复核](layout-aligned-03.json)

## 分母与可核验范围

- **正式组成。** 统计 planning_fault 的 1 个源文件、route_planner 库的 6 个源文件和节点入口 1 个源文件。节点 main 单独以与库匹配的正式源码/依赖编译；库层测试的入口是 GTest，因此专用节点入口对象没有链接、没有 gcda。该对象的有效 gcno 单独交给 gcov，在本层保留 0/73 行。原始 gcov 日志记录 “assuming not executed”。路线服务、入口和诊断行为可以通过另一组真正启动节点的计数再合并。[OFF 节点零执行回执](off-03/export-01/raw/route_planner_node.log)
- **生产头文件。** 正式对象中属于固定 GP `include/` 的可执行代码入表。每个固定公开头都有逐文件登记；仅声明、OFF 条件编译消去、未被正式目标使用或编译器未生成可执行记录的源位置标为“无计数点”。旧 `route_planner/src/test.cpp` 使用 ROS 1 接口，未进入本版 CMake 安装或运行目标。系统、第三方、生成头和 GTest 源码均排除在产品统计外。[正式目标清单](../../../../../ws/src/global_path_planner/route_planner/CMakeLists.txt) · [故障库目标](../../../../../ws/src/global_path_planner/planning_fault/CMakeLists.txt)
- **测试 TU 中的生产内联代码。** 首批和矩阵的每个夹具重新编译，GCC 通过 `-fprofile-filter-files` 只对 GP 的生产 `include/` 生成计数。将这些记录作为 `fixture_headers` 单列，可以识别 OFF 库所无、测试直接调用的分类函数。若合并所有 TU 的实际执行证据，OFF 为 1,811/2,775 行、2,169/8,917 分支、116/160 函数；ON 为 1,836/2,879 行、2,201/9,462 分支、117/166 函数。此口径的分支分母含测试单元内生成的额外边。源/头相同、实例化上下文不同可能生成不同边。[OFF 按口径拆分](off-03/export-01/summary.json) · [ON 按口径拆分](on-03/export-01/summary.json)
- **行与函数的判定。** 行以固定源码相对路径和真实源码行号去重，任一对应计数大于零即为命中。函数以源文件、GCC 修饰名、起始行列去重，入口执行数大于零记为已执行。执行了某一行可以仍有同一行的条件或异常路径没有走到。
- **分支的判定。** 分母为 GCC 在该模式的生产 TU 里报告的有向分支，分子为执行次数大于零的边。键含 TU、源文件、函数修饰名、源码行、同函数同一行的记录序号及 0 基分支序号。保留 `throw`、`fallthrough` 标志和全部零计数。C++ 调用的异常通路也属于工具报告的分支，因此该比例不能直接解释成业务规则命中率。OFF 与 ON 分开统计。跨层合并相同键时取命中并集，并检查边的布局和指纹；不能直接相加两层分母或两种模式。

## 原始证据与合并接口

每种模式保留原始程序输出、每套用例 JUnit、测试二进制 SHA、各对象编译参数、gcno 及 gcda 散列。原始 gcno 使用 tar.gz，gcda 在相应运行目录 `counters/` 原样保留；原始未删减 GCC JSON 和 gcov 控制台文本在 `export-01/raw/`。对应路径及 SHA 已记录在每种模式的 `summary.json.raw`。夹具 cloud_test.cpp 没有产生可执行的被筛选头函数计数，此 TU 的 gcda 空缺与正式节点入口空缺的原因各自独立。

`contexts.json.gz` 保留按 TU 拆分、限于 GP 生产文件的原始 GCC 数据字段，包含整个执行/未执行集合。根对象 `{mode,commit,contexts}`，每个上下文为 `{tu,scope,files}`。`scope=production` 的 TU 和 files.file 均相对 GP 仓根，`scope=fixture_headers` 的 TU 相对 A 工程根。每个源文件保留 `functions`、`lines`，每一行保留原始的 `branches` 数组、次数和属性。二进制和 gcno 对应 commit 均由构建回执固定。可直接使用[OFF 可合并数据](off-03/export-01/contexts.json.gz)和 [ON 可合并数据](on-03/export-01/contexts.json.gz)，或下载[OFF 全部位置 CSV](report-03/off-counts.csv.gz)和 [ON 全部位置 CSV](report-03/on-counts.csv.gz)筛选 `hit=0`。

## 重跑

在 A 工程根执行下面的命令，选择尚未使用的试次号。每次从固定源码、既有测试源、固定编译参数和 A 的只读依赖重新编译生产对象与夹具，不依赖此前 /tmp 中的测试对象或二进制。GCC、ROS 和冻结依赖须在本机就绪，缺少时按[首批库构建说明](../../full-01/library/README.md)恢复。正式节点入口仅生成用于分母的 gcno。实际测试进程只得到独立网络、PID、IPC、/tmp、/dev/shm 与本次证据输出权限；系统根只读。每个 GTest 套件限时 90 秒，命名空间总运行限时 270 秒。未连接现场设备或活动 ROS 会话。

```bash
cov_dir=runs/g0/20261124/full-02/coverage-library
python3 -B "$cov_dir/replay.py" off 4
python3 -B "$cov_dir/replay.py" on 4
python3 -B "$cov_dir/report.py" 4 report-04
```

首轮实际使用的编译和头文件驱动保存在 `build-first-01.txt`、`fixture-headers-first-01.txt`。重跑脚本去掉了首轮在生产对象编译完成后额外链接、但未运行的临时测试二进制。实际执行的测试二进制均由完整新夹具和插桩生产对象链接。独立的新目录试次 OFF-02 重建并重跑了全部 102 项，复现初次 C++17 统计。最终版本从归档的 `coverage-service/build-{off,on}-01/planning_fault-compile_commands.json` 读取故障库的正式 C++14 参数。保留初次结果仅供比较。[首轮库报告](report-01/README.md) · [独立重复](off-02/export-01/summary.json)
