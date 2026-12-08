# GP 库的 38 项剩余判断

固定 GP 提交 `6e37572a92f76434b6ef6e21b580dba85d26f883`。原清单的 38 条逐项复查后，30 条有直接实测，3 条部分实测，5 条仅有源码可达性结论。每行给出层级、观测和未验条件。52 项独立断言和 7 项辅助观察在 10 个消费者进程中形成 298 条相符断言和 38 条观察。另有两种诊断配置各 6,804 次合法图搜索和 18 轮独立随机序列复算。均为本机固定版本行为。[38项匹配表](matches.tsv) · [消费者逐项预期、实际值和原始行](cases.tsv) · [OFF 搜索矩阵](search-off-01/search.csv) · [ON 搜索矩阵](search-on-02/search.csv) · [随机逐轮核验](random-replay.tsv)

## 本次补实的行为

| 场景 | 实际结果 |
|---|---|
| 阿克曼有序点依次为 0、1、1，图上没有 1→1 自环 | 后段普通搜索产生重复节点。物化该段时找不到边，返回 false、GP8003、stage=unstop_segment_materialize、from=to=1，路径索引为空。[原始断言](deb-on-02/trace.jsonl) |
| 同一真实 TSP 服务，输入 S、A、B，只改第一条边的 linetype 大小写 | `Boundary` 时过滤0条，返回任务A、B；`boundary` 时过滤1条，S无法接入，记录GP4002且响应三个空数组。带真实服务的调试对照读到 mode=1、type=0、内部搜索器底盘10。默认及有图构造也均为10。[服务原始输出](deb-on-02/trace.jsonl) · [求解器实参及车型](watch-on-02/execute.log#L615) · [带图构造](watch-on-02/execute.log#L522) |
| 实际设置并订阅规划心跳 | 三帧身份均为route_planner_node、PLANNING、v3.0.3。sequence 1、2、3对应状态2、4、2。初始化单例返回同一非空实例。[帧数据](deb-on-02/trace.jsonl#L50) |
| 普通最短路有竞争路径，阿克曼使用相同图 | 普通搜索先按费用2确定节点1，稍后费用10的旧项被跳过。阿克曼分别扩展到节点1的两个不同入边状态；它们提出同一后继状态，102先写入、110不替换。两种结果均是0→2→1→3，成本102。[真实出队顺序](deb-on-03/execute.log) · [正常输入不变量](invariants.md) |
| TSP 同一四点，在1及2线程配置下建矩阵 | 16个矩阵格均与解析开路距离相符，双线程实际由两个工作线程分别计算0/1行和2/3行。使用普通输入及默认OpenMP调度。未测不同线程交错的全部后果。[矩阵取值](cases.tsv) · [实际线程与单元格](deb-on-03/execute.log#L85) |
| 可移动节点随机抽取；公开退火参数改变截止点 | 以现场日志秒值1795502787在进程外独立重放glibc，18次抽取逐个相符。同位置1次，不降温；更优1次被接受，等价4次、更差12次均保留原访问顺序。另一次E=.75、T=1、AT=.5，温度首次降为.5即退出，同对象下一次降到.25。[逐次区间、成本与温度](random-replay.tsv) · [种子核验](random-summary.json) |
| 非法方向116及一条合法平行边 | 裸库只给116时忽略该边、搜索为空；正式地图校验返回GP3007。加入方向108的第二边后裸库选择原边下标1，费用3、方向3。OFF、ON补充插桩中 dji.cpp 第62、63、64行各执行3次。direct_decoder.h 的公开 normalizeDirectMode(-1/4) 均返回0，消费者内联实例单独观测。[方向与库接口输出](deb-on-04/trace.jsonl) · [逐源行计数](guards-gcov.tsv) |
| 回溯与失败元数据 | 普通搜索7类失败各核 code、stage、11个诊断键；其中GP8005由216条可用边总成本超过旧距离哨兵自然触发。本轮三节点矩阵每个成功都核 candidate_count=1、constrained_reachable=true；失败均为0、false。两模式各2682次成功、4122次具名失败。[普通故障逐案](cases.tsv) · [阿克曼逐案](search-on-02/search.csv) |

另外实测了动态首段改方向但保留原限速，点云更新更换路径与姿态后仍封同一条边，离路与禁行分别计数，以及正负整周角差、±π归一化和弧线四个切向。序列化边界、原始消息和函数断言均可通过匹配表定位。白盒消费者使用 `-fno-access-control` 仅解除编译时私有访问检查，仍链接固定实现。度数/BFS保护在任何图访问前拒绝负或上界索引；旧递归使用合法、无环父数组。该层结果以私有原方法调用标注。[消费者源码](consumer/source_probe.cpp) · [解析切向精度与补充方向对照](consumer/directions.cpp)

## 尚余的 8 条

| 范围 | 具体界限 |
|---|---|
| 仅源码 R1777、R1940、R1969 | 有序成功首段必须非空且后续只追加；TSP的每个false出口均先设置或保留具体故障；心跳单例正常返回局部静态对象地址。缺少末尾空点、失败且无故障、正常返回空单例三种所需状态。 |
| 仅源码 D638、D715 | 合法非负固定图中，同一阿克曼键的最后一条边及其权重固定，父状态按成本非降序出队，同键不会由较低的新成本替换。已入队的键也不会被删除。回溯的边号与父状态由本次搜索写入，有界无环。没有观察到过期、更坏的入边或损坏父链。 |
| 部分实测 R1989、D694、D830 | 实际捕获并重抛标准bad_weak_ptr；没有可正常产生非标准异常的初始化入参。新键“写距离、写父、入队”及拒绝更贵重复键已见断点；已有键经严格更低成本重写不可达。普通回溯对合法树正常、对不同根的完整森林返回空；正常搜索不会生成循环父链。 |

这些行保留原有状态和正反对照。对无法形成的条件，报告给出源码约束及实际邻近条件。没有更改算法或篡改内存来制造守卫命中。[逐条理由和正式 GCC 计数](invariants.md) · [原代码和当前证据](matches.tsv)

## 重跑与覆盖

运行前保留 `full-01/deployment` 原生包收据与 `full-02/coverage-service` 插桩收据指向的本机前缀。脚本核对提交及已跟踪差异、制品哈希、实际链接。ROS或调试消费者只运行在独占的只读根、私有网络/PID/IPC及私有共享内存中，域201、仅回环。下面的编号须选用新目录。均从本报告目录运行。上批 SDK 参数接口仍可提供候选提交及本地制品收据。

```bash
python3 run.py on deb 11 --threads 1
python3 run.py off deb 11 --threads 2
python3 run.py on deb 12 --threads 2 --debug
python3 run.py on gcov 11 --threads 2
python3 run.py off gcov 11 --threads 1
for mode in off on
do
  python3 run.py "$mode" deb 13 --directions
  python3 run.py "$mode" gcov 13 --directions
  python3 export.py "$mode" 11
  python3 export.py "$mode" 13
  python3 search_run.py "$mode" 11
done
python3 audit.py
```

源码级 GDB 运行只对自有进程启用只读断点；从同一干净提交单独编译带符号 `dji.cpp/tsp.cpp`，其余模块仍使用对应正式 DEB 库。正式GCC计数来自未混入调试对象的独立 gcov 运行。可复用调试进程在当前本机的专属临时可执行文件，通过 `python3 watch_chassis.py 11` 单独抓车型；脚本校验原可执行 SHA，调试文件和进程日志均保留。迁机时先重建调试消费者，再选择其新回执。[主运行器](run.py) · [只读断点](inspect.gdb) · [车型观测脚本](watch_chassis.py) · [矩阵驱动](search_run.py) · [独立复算及报告生成](audit.py)

每组计数都校验 `TU/文件/函数/行/分支索引` 的布局，包含固定生产分母。小型补充消费者只链接4个TU，从已验证SHA的ELF匹配 gcda 路径，未链接4个生产TU使用原gcno并计0。四份上下文分别供总报告合并。额外调试构建、非插桩矩阵及消费者内联头实例没有并入正式生产计数。[第一组 OFF](gcov-off-01/export/contexts.json.gz) · [第一组 ON](gcov-on-01/export/contexts.json.gz) · [补充 OFF](gcov-off-02/export-02/contexts.json.gz) · [补充 ON](gcov-on-02/export-02/contexts.json.gz)

原沙箱配置/编译/新用户名字空间失败保留在 `deb-on-01`、`search-on-01`、`watch-on-01`。补充版首次导出因沿用了大消费者“只有节点main可不链接”的假设停止；重试改为按实际ELF验证4个未链接TU，首份不完整导出继续保留。报告没有把这些环境步骤算作业务断言。
