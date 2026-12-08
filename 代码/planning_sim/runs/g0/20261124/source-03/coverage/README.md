# GP 源代码覆盖率

正式 GP 代码固定为 `6e37572`。GCC 11.4、优化级别 O0，以真实执行计数合并库调用和节点服务。表内为命中数 / 可计数总数。本表同时计入第三层新增的同版插桩执行。

| 模式 | 8 个实现文件可执行行 | 分支弧 | 函数 | 生产头文件可执行行 | 含头文件的可执行行 |
| --- | --- | --- | --- | --- | --- |
| OFF | 2502 / 2689（93.05%） | 3669 / 8522（43.05%） | 103 / 108（95.37%） | 83 / 86（96.51%） | 2585 / 2775（93.15%） |
| ON | 2596 / 2793（92.95%） | 3885 / 9062（42.87%） | 109 / 114（95.61%） | 83 / 86（96.51%） | 2679 / 2879（93.05%） |

合并 OFF 与 ON 后，按生产源文件路径与行号去重，覆盖 **2680 / 2880（93.06%）**。不同模式编译进来的诊断分支有差异，分支弧和函数按模式分别报告。

计数包括正式构建的 8 个 .cpp，以及由生产程序或测试实际实例化的 GP 头文件。分支弧包括编译器产生的异常处理边；它不等同于业务场景数。一行只要有指令执行即算行命中，未走到的同一行其他分支仍被单独记录。

| 源文件 | OFF 行 | ON 行 | OFF 分支 | ON 分支 |
| --- | --- | --- | --- | --- |
| [planning_fault/src/plan_fault.cpp](../../../../../ws/src/global_path_planner/planning_fault/src/plan_fault.cpp) | 103 / 107（96.26%） | 103 / 107（96.26%） | 104 / 134（77.61%） | 104 / 134（77.61%） |
| [route_planner/src/dji.cpp](../../../../../ws/src/global_path_planner/route_planner/src/dji.cpp) | 498 / 547（91.04%） | 498 / 547（91.04%） | 615 / 1384（44.44%） | 615 / 1384（44.44%） |
| [route_planner/src/plan_validation.cpp](../../../../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp) | 145 / 149（97.32%） | 145 / 149（97.32%） | 224 / 350（64.00%） | 224 / 350（64.00%） |
| [route_planner/src/road_geometry.cpp](../../../../../ws/src/global_path_planner/route_planner/src/road_geometry.cpp) | 95 / 95（100.00%） | 95 / 95（100.00%） | 117 / 148（79.05%） | 117 / 148（79.05%） |
| [route_planner/src/route_planner.cpp](../../../../../ws/src/global_path_planner/route_planner/src/route_planner.cpp) | 1398 / 1518（92.09%） | 1492 / 1622（91.99%） | 2262 / 5667（39.92%） | 2478 / 6207（39.92%） |
| [route_planner/src/route_planner_config.cpp](../../../../../ws/src/global_path_planner/route_planner/src/route_planner_config.cpp) | 89 / 90（98.89%） | 89 / 90（98.89%） | 124 / 208（59.62%） | 124 / 208（59.62%） |
| [route_planner/src/route_planner_node.cpp](../../../../../ws/src/global_path_planner/route_planner/src/route_planner_node.cpp) | 64 / 73（87.67%） | 64 / 73（87.67%） | 122 / 386（31.61%） | 122 / 386（31.61%） |
| [route_planner/src/tsp.cpp](../../../../../ws/src/global_path_planner/route_planner/src/tsp.cpp) | 110 / 110（100.00%） | 110 / 110（100.00%） | 101 / 245（41.22%） | 101 / 245（41.22%） |

两层插桩在同一模式下按翻译单元、函数、行及分支顺序比对。首批插桩在 plan_fault.cpp 第 136 行的分支形状有差异。按正式 planning_fault 的 C++14 设置重编并重跑库测后，OFF 的 3,013 处与 ON 的 3,127 处共同记录全部对齐，才合并两层命中。各头文件跨翻译单元按物理行去重；含测试实例化头文件的行覆盖单列，分支汇总只计正式 .cpp。

正式项目还有未生成可计数行的声明头：Dijkstra.h、plan_validation.h、road_geometry.h、route_planner_config.h、tsp.h、tsp_sa.h。`route_planner/src/test.cpp` 未列入正式 GP 节点构建。测试源码、ROS 或标准库、生成代码、配置和文档均不进入生产 C++ 行分母。脚本和 CMake 的执行记录在部署章节。

**Python 单列。** 打包工具运行原 12 项边界测试，覆盖子进程；ROS 启动描述由实际 LaunchContext 加载，生成一个 Node，未启动整车。分母来自 coverage.py 对语句和分支的静态分析。历史原生成功打包运行没有 Python 插桩，其运行行数未推入本表。

| Python 源文件 | 可执行语句 | 分支 |
| --- | --- | --- |
| [route_planner/launch/route_planner.launch.py](../../../../../ws/src/global_path_planner/route_planner/launch/route_planner.launch.py) | 9 / 9（100.00%） | 无可计数项 |
| [route_planner/tools/package_gp.py](../../../../../ws/src/global_path_planner/route_planner/tools/package_gp.py) | 234 / 256（91.41%） | 149 / 167（89.22%） |

Python 首次试验在临时目录写入源码副本时遇到权限错误，在专用目录取得授权后完成。[逐行数据和未覆盖语句](../../full-02/coverage-python/measure-02/coverage.json) · [打包原始日志](../../full-02/coverage-python/measure-02/packaging.log)

### 各实现文件未覆盖行号

| 文件 | OFF 未覆盖行 | ON 未覆盖行 |
| --- | --- | --- |
| plan_fault.cpp | 54、57、63、135 | 54、57、63、135 |
| dji.cpp | 62–64、98、101–109、111–112、134、290–291、296–297、404、495、522、613、617、640、714–715、729–730、745、775、777、780–784、787、790–791、793–794、837–839、848、850–851 | 62–64、98、101–109、111–112、134、290–291、296–297、404、495、522、613、617、640、714–715、729–730、745、775、777、780–784、787、790–791、793–794、837–839、848、850–851 |
| plan_validation.cpp | 65–67、208 | 65–67、208 |
| road_geometry.cpp | 无 | 无 |
| route_planner.cpp | 131–133、196–197、199–202、427、430–431、464–465、469–473、476–479、684、687–690、692–693、877、1295、1297–1300、1374、1376–1379、1388、1402、1492、1494、1499–1500、1524、1571–1573、1587–1589、1649–1651、1779、1781–1783、1970、1972–1973、1997、1999–2001、2383、2385–2387、2389–2390、2393、2399–2402、2404–2405、2407、2435–2438、2440、2447–2450、2452、2643、2645–2648、2652、2654–2657、2662–2668、2670–2674、2676、2678–2682 | 131–133、146–147、177–178、196–197、199–202、207、231–232、249–251、427、430–431、464–465、469–473、476–479、684、687–690、692–693、877、1295、1297–1300、1374、1376–1379、1388、1402、1492、1494、1499–1500、1524、1571–1573、1587–1589、1649–1651、1779、1781–1783、1970、1972–1973、1997、1999–2001、2383、2385–2387、2389–2390、2393、2399–2402、2404–2405、2407、2435–2438、2440、2447–2450、2452、2643、2645–2648、2652、2654–2657、2662–2668、2670–2674、2676、2678–2682 |
| route_planner_config.cpp | 129 | 129 |
| route_planner_node.cpp | 56、58–60、165–167、172、175 | 56、58–60、165–167、172、175 |
| tsp.cpp | 无 | 无 |

[逐文件度量](metrics.json) · [未命中分支与函数明细](uncovered.json.gz) · [合并程序](../../full-02/coverage/merge.py)

库内 101 项原套件及 1 项参数化搜索都在插桩版执行。每个模式的服务还执行了主套件 132 笔、守卫与排序 22 笔、诊断 12 笔、历史与长度边界 6 笔，主套件与前述续测合计 172 笔。另合入每模式 11 笔公开回调调用、14 笔字段与 201 优先级试验的同构计数。主套件与前述续测的 344 笔请求和原始节点对应请求逐字段一致；4 笔随机停车返回另一个合法候选，原响应和插桩响应分别保留。[服务响应比较](../../full-02/coverage-service/compare-01/requests.json) · [两层分支布局核验](../../full-02/coverage-library/layout-aligned-03.json) · [库层插桩报告](../../full-02/coverage-library/report-03/README.md) · [服务插桩报告](../../full-02/coverage-service/README.md)

对上一轮的 338 个未命中 C++ 可执行行逐行复核。本轮有 138 行新增运行计数，仍有 200 行在两种配置中均缺少执行证据。[按文件列出新增命中和剩余行号](source-line-delta.json)

第三层新增前 C++ 合并行数为 2542 / 2880（88.26%），本轮新命中 138 行。各次额外计数均单独与原八个翻译单元对齐后合入。[OFF gcov-off-03](../core/gcov-off-03/contexts.json.gz) · [OFF export-off-01](../service/export-off-01/canonical.json.gz) · [OFF export](../library/gcov-off-01/export/contexts.json.gz) · [OFF export-02](../library/gcov-off-02/export-02/contexts.json.gz) · [ON gcov-on-03](../core/gcov-on-03/contexts.json.gz) · [ON export-on-01](../service/export-on-01/canonical.json.gz) · [ON export](../library/gcov-on-01/export/contexts.json.gz) · [ON export-02](../library/gcov-on-02/export-02/contexts.json.gz)

Python 表同时计入本次原生包装入口、参数和依赖夹具。[Python 合并计数](../delivery/python-03/coverage.json)
