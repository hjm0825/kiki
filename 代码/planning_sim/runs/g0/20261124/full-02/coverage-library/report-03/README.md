# 库测试的生产代码覆盖率

GCC 11 对固定 GP 编译计数。每种诊断配置分别运行首批 101 个具名 GTest 和 1 个包含 6,804 个组合的 GTest。

| 诊断 | 唯一源码行 | GCC 分支实际取到 | 唯一函数 |
|---|---:|---:|---:|
| OFF | 1,793/2,757 (65.03%) | 2,161/8,804 (24.55%) | 111/155 (71.61%) |
| ON | 1,828/2,871 (63.67%) | 2,198/9,349 (23.51%) | 113/162 (69.75%) |

表内只统计构成正式产物的 8 个翻译单元及其归属于固定 GP 的头文件。未运行的节点入口按零计入。各个用例的独立判定和源码计数详见[主说明](../README.md)。

| 源文件 | OFF 行 | ON 行 | OFF 分支 | ON 分支 | OFF 函数 | ON 函数 |
|---|---:|---:|---:|---:|---:|---:|
| `planning_fault/include/planning_fault/plan_fault.h` | 11/11 (100.00%) | 11/11 (100.00%) | 29/228 (12.72%) | 29/228 (12.72%) | 16/34 (47.06%) | 16/34 (47.06%) |
| `planning_fault/src/plan_fault.cpp` | 93/107 (86.92%) | 93/107 (86.92%) | 90/134 (67.16%) | 90/134 (67.16%) | 13/13 (100.00%) | 13/13 (100.00%) |
| `route_planner/include/route_planner/Dijkstra.h` | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 |
| `route_planner/include/route_planner/diagnostic_classification.h` | 无计数点 | 10/10 (100.00%) | 无计数点 | 5/5 (100.00%) | 无计数点 | 1/1 (100.00%) |
| `route_planner/include/route_planner/direct_decoder.h` | 31/33 (93.94%) | 31/33 (93.94%) | 14/30 (46.67%) | 14/30 (46.67%) | 4/4 (100.00%) | 4/4 (100.00%) |
| `route_planner/include/route_planner/dji.h` | 23/24 (95.83%) | 23/24 (95.83%) | 18/24 (75.00%) | 18/24 (75.00%) | 9/9 (100.00%) | 9/9 (100.00%) |
| `route_planner/include/route_planner/plan_validation.h` | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 |
| `route_planner/include/route_planner/road_geometry.h` | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 |
| `route_planner/include/route_planner/route_planner.h` | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 |
| `route_planner/include/route_planner/route_planner_config.h` | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 |
| `route_planner/include/route_planner/tsp.h` | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 |
| `route_planner/include/route_planner/tsp_sa.h` | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 | 无计数点 |
| `route_planner/src/dji.cpp` | 439/547 (80.26%) | 439/547 (80.26%) | 478/1,384 (34.54%) | 478/1,384 (34.54%) | 20/24 (83.33%) | 20/24 (83.33%) |
| `route_planner/src/plan_validation.cpp` | 145/149 (97.32%) | 145/149 (97.32%) | 212/350 (60.57%) | 212/350 (60.57%) | 9/9 (100.00%) | 9/9 (100.00%) |
| `route_planner/src/road_geometry.cpp` | 95/95 (100.00%) | 95/95 (100.00%) | 95/148 (64.19%) | 95/148 (64.19%) | 7/7 (100.00%) | 7/7 (100.00%) |
| `route_planner/src/route_planner.cpp` | 761/1,518 (50.13%) | 786/1,622 (48.46%) | 1,011/5,667 (17.84%) | 1,043/6,207 (16.80%) | 23/40 (57.50%) | 24/46 (52.17%) |
| `route_planner/src/route_planner_config.cpp` | 89/90 (98.89%) | 89/90 (98.89%) | 121/208 (58.17%) | 121/208 (58.17%) | 4/4 (100.00%) | 4/4 (100.00%) |
| `route_planner/src/route_planner_node.cpp` | 0/73 (0.00%) | 0/73 (0.00%) | 0/386 (0.00%) | 0/386 (0.00%) | 0/5 (0.00%) | 0/5 (0.00%) |
| `route_planner/src/tsp.cpp` | 106/110 (96.36%) | 106/110 (96.36%) | 93/245 (37.96%) | 93/245 (37.96%) | 6/6 (100.00%) | 6/6 (100.00%) |

全表逐条包含 TU、源文件、位置、函数、真实执行次数，以及编译器分支序号和异常边标志。筛选 `hit=0` 可查看未执行项；`scope=production` 对应上表，`scope=fixture_headers` 单列在测试 TU 中编译出的生产内联函数。[OFF 完整明细](off-counts.csv.gz) · [ON 完整明细](on-counts.csv.gz)
