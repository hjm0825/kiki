# GP 规划库源码判断与安装包对照

固定子库为 `global_path_planner@6e37572a92f76434b6ef6e21b580dba85d26f883`。先从本岗位的七个源文件单独提取 177 条判断，冻结清单后才开始匹配既有运行材料。覆盖范围为 `route_planner.cpp` 自 1663 行开始的有序规划、TSP 回调、心跳、路线组装、旧距离接口和道路吸附，以及 Dijkstra、TSP 实现和对应算法头。每行给出入口、条件、状态变化、返回行为与固定源码行。[独立清单](independent.tsv) · [冻结时刻、源码及清单 SHA-256](freeze.json)

逐条比对后，139 条有直接运行、输出或链接结果，26 条仅有部分条件或字段的运行证据，12 条仅由源码支持。每条列出实测的断言，未覆盖的条件单独写在同一行。“实测”中含 18 个公共声明的实际链接失败，含两条车道数上界实测与消息类型证明。单条判断状态不能换算为 GCC 行或分支覆盖率。[逐判断匹配表](matches.tsv)

本批新增 106 项独立断言、两项辅助观察。每项对照固定 OFF、ON 原生安装包及对应 GCC 11 插桩包。八次进程运行共取得 424 条结果相符的断言、8 条观察。逐项报告链接输入、条件和断言代码，列出预期以及每个进程的实际值，并定位每份原始 JSONL 的具体行。温度和原始弧线切向作为观察保留。[每项实测报告](case-report.tsv) · [首组选图与探针](consumer/source_probe.cpp) · [第二组针对性条件](consumer/additional.cpp)

## 可重现的源码行为

| 条件 | 固定版本的实际结果 | 原始记录 |
|---|---|---|
| 直接传 `unStopPlan` 三个航点，首段可达、后段分量断开 | 两车型均 false，路径索引为空，GP5003，段号 1，出发航点 1、到达航点 2。差分保留 0 条选段，阿克曼保留已成功的首段 1 条。下一次调用入口先清输出和选段。 | [差分](deb-on-03/trace.jsonl#L9) · [阿克曼](deb-on-03/trace.jsonl#L14) · [同对象再次输入非有限点](deb-on-03/trace.jsonl#L11) |
| 首个航点在边中点 x=5，后一个点距路 y=1000 | 两车型都 false、GP4003，输出路径为空；传入的工作图多了一个节点。此结果属于传引用的库方法。 | [双车型](case-report.tsv) |
| 同一 TSP 对象先展开 0→2 得 [0,1,2]，接着调用三点模式 3 或非法模式 77 | 模式 3 返回本次点列 [2,1,0]，内部已展开路径仍为 [0,1,2]。非法模式返回空，内部仍保留旧展开。单点不重建三个展开数组。两点即使模式非法也重新展开并返回输入，之前的矩阵和路径成本可继续存在。ROS TSP 回调每次新建求解器。 | [三点与两点连续调用](deb-on-01/trace.jsonl#L30) · [固定回调](../../../../../ws/src/global_path_planner/route_planner/src/route_planner.cpp#L1897) |
| 裸 Dijkstra 输入单向无环、权重 -2 的边，或车型20输入90°折角 | 负权时普通长度引用重载返回 [0,1]、-2；正式地图校验拒绝 GP3006，显式阿克曼接口拒绝 GP6003。折角时旧长度重载返回成本20，显式阿克曼同图同阈值返回 GP6003。 | [负权和转角](deb-on-01/trace.jsonl#L16) · [显式负权](deb-on-03/trace.jsonl#L3) |
| 旧距离接口输入直线零宽、弧线端点或等距采样点 | 直线零宽仍写投影及航向，保留调用者Z。弧线只更新XY，Z与航向保留。采样等距取第一点，差分保留航向，阿克曼更新航向。采样距刚好1e6和全部节点距至少1e13分别保留各自哨兵输出。 | [零宽、弧线与节点哨兵](deb-on-03/trace.jsonl#L17) · [等距采样及阈值](deb-on-01/trace.jsonl#L53) |
| 左右车道数均取消息可表示的最大值255 | 距边、距点方法仍使用中心线和原节点。对应附加车道循环从10086开始，合法uint8消息到不了循环体。 | [最大车道数](deb-on-01/trace.jsonl#L40) · [消息定义](../../../../../ws/src/messages/sta_common_msgs/msg/NavLimit.msg#L8) |
| 外部 C++ 消费者在普通栈对象上直接调 `start_heartbeat` | 该方法记录标准异常并重抛 `std::bad_weak_ptr`；正常共享对象的部署入口成功初始化。非标准异常分支未命中。 | [捕获断言](deb-on-03/trace.jsonl#L20) · [错误原文](deb-on-03/execute.log) · [已部署节点启动](../../full-01/service/baseline-on-02/diff/gp.log#L7) |

来源顺序可在 [冻结收据](freeze.json) 和 [判断证据映射](mapping.txt) 复查。仅源码项包括三种内部不变量守卫、无正常调用的私有旧方法、防御性输入分支，以及 TSP 并行建矩阵时共享成员的写入。此轮固定 `OMP_NUM_THREADS=1`，没有观测到并行线程交错。已存在的阿克曼搜索矩阵，合法使用约束及故障分支证明见[守卫报告](../../full-02/guards/README.md)。

## 插桩、范围与重跑

两个阶段都对主服务相同编译布局的固定生产库运行。每一份导出保留 GCC gcno/gcda 哈希、逐 TU 原始 gcov JSON 和可合并上下文，未启动的生产节点 main 计入分母且计数为零。上层可用具体 TU、源文件、行、函数与分支序号取并集。四份是独立新增运行，不可把命中数直接相加。[首组 OFF](gcov-off-01/export/summary.json) · [首组 ON](gcov-on-01/export/summary.json) · [第二组 OFF](gcov-off-02/export-02/summary.json) · [第二组 ON](gcov-on-02/export-02/summary.json)

| 运行 | 本次命中行 / 总行 | 本次命中 GCC 分支 / 总分支 | 本次命中函数 / 总函数 |
|---|---:|---:|---:|
| 首组 OFF | 1096 / 2757 | 1174 / 8804 | 76 / 155 |
| 首组 ON | 1124 / 2871 | 1215 / 9349 | 77 / 162 |
| 第二组 OFF | 928 / 2757 | 957 / 8804 | 73 / 155 |
| 第二组 ON | 956 / 2871 | 998 / 9349 | 74 / 162 |

以下命令从本工程根执行。批次原生包、GCC 计数包与配套安装见 `full-01/deployment`、`full-02/coverage-service` 的构建收据；运行器会核提交、工作树差异、原包SHA与动态链接内容。示例的试次 11、12 须用尚未占用的编号。每个探针进程都在仅回环、独立 PID/IPC/网络、只读根及私有共享内存的命名空间内使用域201，不启动CARLA或接入宿主控制。原生包第二组 ON 的首次配置受沙箱阻止，已保留失败日志；第二组首次 gcov 导出受安装头读取限制，两种模式的成功复验保存在 export-02。[配置失败原文](deb-on-02/configure.log)

```bash
cd runs/g0/20261124/source-03/library
for mode in off on
do
  for kind in deb gcov
  do
    python3 run.py "$mode" "$kind" 11
    python3 run.py "$mode" "$kind" 12 --additional
  done
  python3 export.py "$mode" 11
  python3 export.py "$mode" 12
done
python3 report.py
```

脚本用隔离进程采集全部结果，再由 `report.py` 核对断言；历史运行不会被覆盖。仅重建阅读索引时可单独执行最后一行。[运行器](run.py) · [隔离核对](isolate.py) · [计数导出](export.py) · [证据行核验](report.py)

## 重构后的候选版本

保留当前 G0 记录。候选版本先在本机产出相应 OFF 或 ON 的合法安装包和收据，使用完整 40 位提交号及对应的清洁 GP checkout。以下参数可传给同一 `run.py`。未显式提供参数时仍使用 G0。使用显式制品时结果单独写入本目录的 `candidate-<完整提交号>/`。每次选择未使用的 trial。把两个 fixture 分别跑一次可复验全部 106 项断言。

```bash
python3 run.py on deb 1 --source-root "$GP_CHECKOUT" --runtime "$CANDIDATE_RUNTIME" --expected-commit "$GP_COMMIT"
python3 run.py on deb 2 --additional --source-root "$GP_CHECKOUT" --runtime "$CANDIDATE_RUNTIME" --expected-commit "$GP_COMMIT"
python3 compare.py "candidate-$GP_COMMIT/deb-on-01"
python3 compare.py "candidate-$GP_COMMIT/deb-on-02"
```

`CANDIDATE_RUNTIME` 的格式与 `full-01/deployment/inspect-on-02/runtime.json` 相同。对 gcov 制品将 kind 改为 `gcov`，另提供 `--instrumented "$CANDIDATE_BUILD"`，格式参照 `full-02/coverage-service/build-on-01/execution.json`。运行前可加 `--check-inputs`。校验覆盖提交及已跟踪差异、模式、DEB 哈希和库文件，插桩模式另外核对运行收据引用及节点哈希。正式运行再核对消费者链接的两个 GP 库和动态装载解析。G0 的两个 GP 库实际均为静态库。对照工具逐项保留变化、缺失、新增和纯观察。默认命令和显式参数的输入核对已用 G0 原始收据验证。当前没有重构制品供跨版本试跑；接口变化导致消费者编译失败时保留本次配置和构建日志。跨版本的 GCC 行、分支编号可能变化，G0 的 `export.py` 只支持已核实为同布局的 G0 收据。[候选逐项对照](compare.py)
