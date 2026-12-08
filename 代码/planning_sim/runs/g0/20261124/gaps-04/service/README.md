# GP 服务补验（固定 6e37572）

第三层服务清单中 48 号起的 38 个遗留判断，28 项实测、3 项部分实测、7 项仅源码。每项的直接输入、观测边界及原始行号在 [matches.tsv](matches.tsv)，初始判定在 [冻结清单](../../source-03/service/independent.tsv)。本轮仅增加观察与回归材料，未修改产品。

## 运行与观测

固定 GP 提交为 `6e37572a92f76434b6ef6e21b580dba85d26f883`。发布包与 GCC 11 同布局插桩版本各跑诊断 OFF 和 ON，共四组。每组主消费者记录 61 笔具名状态或结果，其中包括 10 次经 ROS 客户端发给同进程正式 GP 服务的请求。另一组经独立正式节点发 4 笔动态接驳请求；独立 SDK 几何消费者每组另做 3 笔圆弧查询。时间、原消息、故障详情与配置保留在各组日志；[四组断言结果](summary.json)和[复算入口](verify.py)可从原始回执重新生成。

| 可核对的现状 | 原始依据 |
|---|---|
| 普通规划 10 把原始图 `history-a` 与初算索引 `[0,1,2]` 写入历史，规则重算将响应改为 SC、CB。随后同节点请求虽取得 `history-b`，返回 `same_mode`，旧图、旧索引全部保留。11 进入时仍可直接读到先前普通规划的历史；11 的正式求路用本次地图，返回 DIRECT 后写入 `history-b [0,2]`。40 的初算历史与规则改写后的响应也有同样差异。 | [连续实录](deb-off-03/execute.log#L720)、[11 返回与覆写](deb-off-03/execute.log#L796)、[40 对照](deb-off-03/execute.log#L868) |
| 地图、请求、其他参数相同，只把 `d_line` 从 0.0 改为 7.25。动态驶入与驶出两条路线各自所有响应字段相同（时间戳分别核验非零）；进入边 75 个、驶出边 168 个采样点。仅这两个配置和这组地图实测相同。 | [OFF 的完整字段比较](dline-deb-off-01/comparison.json)、[ON 对照](dline-deb-on-01/comparison.json)、[原始消息比较方法](dline.py) |
| 目标区只有 d_back，起点的另一区只有 d_out，两门点索引都存在，而两侧更新标志都保持 false；正式函数提前成功，输入图所有字段不变。起点与已有节点 L1 距离刚低于 0.4 时不增边，等于 0.4 时增边。 | [SDK 回执](deb-off-03/execute.log)、[877 行计数](counter-lines.jsonl#L2) |
| 同一地图、同一目标点，单位姿态正常；有穷非单位姿态通过请求和原图校验，动态新增节点后触发 GP3004，阶段为 after_dynamic_changemap，索引为 3。 | [正式 ROS 对照及故障原文](deb-off-03/execute.log)、[独立结果断言](verify.py) |
| 动态边的业务字段以带独立标记的完整 Edge 消息比较。控制点和采样几何单独验证。出入口朝向均为 π/2，反向区域改变目标侧贝塞尔控制点，两组实际 x/y 控制点及调用栈均可直接读取。 | [标记定义](../../full-02/response-fields/markers.hpp)、[命名对象朝向](debug-heading-01/debug.log)、[实际控制点](debug-02/debug.log) |
| 型别 3 圆弧用半径 1 的四分之一圆、合法端点及每侧 255 条车道。三次最近点索引 1、0、0，距离 0.2、0.2、0.721110255；几何构造逐行均命中 3 次。车道数是 uint8，无法令从 10086 起的遍历进入循环。 | [实际圆弧输入输出](geometry-deb-off-01/execute.log#L1)、[双模式计数](counter-lines.jsonl) |
| 停车候选按当前秒作种子。候选点与起点两轴都严格小于 0.1 时只顺移一次，同时另测恰等于阈值、两候选环回和紧邻三个候选。 | [种子和调用栈](debug-seed-01/debug.log)、[候选选择的原始记录](deb-off-03/execute.log#L236) |
| 初始化会清除既存的规则哨兵；中途坏相邻规则只留有效前缀，尚未清空的终点表仍有哨兵。终点规则文件含注释/空行，物理第四行坏规则给 GP1003，之前已解析记录仍在。 | [配置及成员观察](deb-off-03/execute.log)、[输入文件](deb-off-03/rule.txt) |
| TF 前三次立即报告不可用，GP 第四轮约 150 ms 后恢复；允许进入 lookup 但本地 TF 缓存确实无目标变换时，真实 Buffer 抛异常、GP 捕获并尝试 101 次。第三次查询时仅关闭本测试 ROS 上下文，返回 GP1002、retry_count=3。云回调使用受控 ROS 时钟，日志在 10、15、20 秒发出，邻近边界另外两笔仍更新缓存。 | [依赖控制和实际调用](sdk.cpp)、[原始时间与错误](deb-off-03/execute.log)、[四组节流序号](summary.json) |
| ON 初始化完成时传给真实 Work::complete 的 health 是 OK、result 是 INITIALIZED，但已留存正式主题的初始化窗口报告 INITIALIZED/UNKNOWN。成功请求、普通停车无候选 GP2009、空地图 GP3001 的健康参数和 condition 也逐类比对。 | [实参转发观察](watch.cpp)、[ON 事件](deb-on-03/execute.log)、[正式外发消息](../../full-02/audit/on-01/requests/observation.jsonl#L6) |

## 仍只能由上游契约说明的条件

- SVC-096、103、129 均要求 unStopPlan 同时成功并给出空点列，固定实现检查非空后才返回成功。
- SVC-118、134 分别要求动态改图、更新点云封路函数返回 false，两者在固定实现的正常出口均返回 true。
- SVC-131 的类型分派末尾已被白名单及前面的四个分支覆盖。SVC-138 要求搜索结果通过 ok() 却同时无路径，固定搜索结果类型的 ok() 要求路径非空。
- SVC-104、106、124 的实际失败和具体故障已有原始回执；额外的“失败且无故障，再补兜底故障”仍仅源码。各自下层在真实失败前已经设置故障。这三项保留部分实测。
- TF 异常及中途停机在公开 SDK 依赖边界受控构造。动态字段及进程历史用只读观察或公有函数；这些观察的入口在明细中逐项标识。读控制点、朝向和随机种子的调试器只启动自有子进程。第一次调试输出只打印 vector 的存储元数据，保留 [首次回执](debug-01/debug.log)，随后显式打印四个元素并用命名参数定位朝向。未将控制点未使用的 th 数值纳入断言。

## 复跑与覆盖率

从 A 根运行以下命令，输出选一个全新目录。默认先从同版源重建发布包、独立前缀、探针及插桩版；已有这四类产物可通过 `replay.py --help` 所列参数复用。需要本机既有 ROS Humble、GCC/gcov 11、CMake、bwrap、gdb 和工程对照依赖。真实 ROS 进程只在新建 PID、网络和 IPC 命名空间内运行，读入合成地图，私有 /dev/shm 与 /tmp。上层入口由本次逐阶段实际执行所用子命令组成，全部阶段单独留存回执；统一入口另核验语法/参数。

```sh
python3 -B runs/g0/20261124/gaps-04/service/replay.py /tmp/g0-gap-service-fresh
```

`deb-*-01/02` 与 `gcov-*-01/02` 保留范围较小的早期运行，最终计数使用每个模式唯一的主消费者 03、独立 d_line 服务 01、圆弧消费者 01。GCC 用 gcov-tool-11 合并同布局计数，8 个正式生产 TU 的未筛 JSON、原生 gcno、合并 gcda 及源文件归一化计数均保留。调试器的重复运行、早期运行均排除。仅汇总本批增量，跨批并集见经理主报告。

| 诊断配置 | 同布局归一化输入 | 原生计数与逐 TU 摘要 |
|---|---|---|
| OFF | [canonical.json.gz](export-off-01/canonical.json.gz) | [gcda](merged-off-01/counters/)、[摘要及指纹](export-off-01/summary.json) |
| ON | [canonical.json.gz](export-on-01/canonical.json.gz) | [gcda](merged-on-01/counters/)、[摘要及指纹](export-on-01/summary.json) |
