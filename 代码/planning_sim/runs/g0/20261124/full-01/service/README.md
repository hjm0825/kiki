# 固定版 GP 的真实 ROS 服务复验

在 ROS 2 Humble、amd64 上，分别运行从 GP `6e37572a92f76434b6ef6e21b580dba85d26f883` 新构建并解包的 OFF、ON 节点。测试端只提供地图、TF、点云和请求，规划、排序、规则判断及故障均来自实际 GP 程序。每一组启动一个新进程，组内按记录顺序连续请求。每批使用独立网络、PID、IPC、共享内存和只读根文件系统，网络只有回环设备。这里的地图应答器和任务请求都是合成输入。工程真实消费端及 CARLA 的覆盖范围在主报告另列。[OFF 制品](../deployment/inspect-off-02/runtime.json) · [ON 制品](../deployment/inspect-on-02/runtime.json) · [隔离回执](baseline-off-02/isolation.json)

每种模式 132 个请求均收到服务响应，两种模式共 264 条最终观察。首轮 94 个请求也在两种模式各跑一次，连同首轮共有 452 条响应。计数包含按预期报告故障的响应。逐条对照最终两种模式的路段、方向、速度、frame、TSP 位置与编号、allpath 数量及业务日志故障码，本次观察一致。诊断主题发布者、故障快照属于模式本身的差异。完整字段与 CDR 原始数据均可从各组 trace 读取。[逐条索引与对照](final-observations.json)

| 场景组 | 每模式请求数 | 输入、命令及原始观察 |
| --- | ---: | --- |
| 跨请求历史、12、40、TSP、两类规则、两底盘与倒车限速 | 42 | [OFF](baseline-off-02/) · [ON](baseline-on-02/) |
| 上游取图、TF、故障恢复、边界、平行边与重规划 | 32 | [OFF](extended-off-02/) · [ON](extended-on-02/) |
| 正确采样曲线与圆弧，边界过滤、失效输入与恢复 | 20 | [OFF](map-off-02/) · [ON](map-on-02/) |
| 规则与停车目标、排序接 40、阈值、航向、不同历史写入者及搜索失败 | 33 | [OFF](semantics-off-01/) · [ON](semantics-on-01/) |
| TSP 累计代价严格阈值和两个非起点停车候选 | 5 | [OFF](thresholds-off-01/) · [ON](thresholds-on-01/) |

## 业务结果

| 实际输入 | 服务实际响应 |
| --- | --- |
| 新进程先同节点，再发 11。随后在同一进程成功走 S→A→B，再发同节点请求，再发 11 且封住 SA | 第一笔同节点返回 `same_mode`，紧随的 11 报 GP2010。第二次同节点也返回 `same_mode`，此后的 11 成功走 S→C→B。将障碍移到 SC 后，11 返回 S→A→B。结合源码写入点，历史检查读取普通跨节点规划留下的记录，搜索使用本次图和云。[原始顺序](baseline-on-02/diff/trace.jsonl) |
| 新进程第一次搜索成功，终点规则找不到插入点，下一笔 11 改到 A | 第一笔服务报 GP7002，下一笔 11 返回 SA。仅 TSP 成功后再发 11 报 GP2010；单独 40 或 12 跨节点成功后再发 11 则能规划。[规则失败](baseline-on-02/missing/trace.jsonl) · [仅 TSP](semantics-on-01/tsp-history/trace.jsonl) · [40](semantics-on-01/many-history/trace.jsonl) · [12](semantics-on-01/park-history/trace.jsonl) |
| 类型 12 的停车候选为零、唯一非起点、仅起点、包含起点与另一点 | 依次可观测 GP2009、到唯一候选、`same_mode` 和到另一个候选。相同请求显式 goal=A、唯一 park=B；无规则时抵达 B，终点规则命中插入 C 后实际路线 S→C→B→A，最终终点取原请求 A。[停车选择](baseline-on-02/diff/trace.jsonl) · [无规则](semantics-on-01/park-reference/trace.jsonl) · [有规则](semantics-on-01/park-rule/trace.jsonl) |
| 普通请求和 40 原路线都是 S→A→B，经过 A 且终点 B 触发插入 C | 显式 goal=B 时两者返回 S→C→B，原必经点 A 不再出现。40 的目标只放在 points、goal 沿用消息默认值时，实际返回 S→C→S，此处原点恰是 S。两种规则相继命中时，第二次插入可再次改变结果。重复 S,S,B 在差分无相邻规则时返回 GP8003，有相邻规则时 GP7001。[终点规则](baseline-on-02/terminal/trace.jsonl) · [两类规则](baseline-on-02/both-rules/trace.jsonl) · [连续重复点](baseline-on-02/adjacent/trace.jsonl) |
| TSP 输入起点 S、被禁行区域过滤的 A 和可达 B，三个编号不同 | 返回 B 的坐标和 A 的编号。原首点过滤后同样观察到压缩点位与原编号错位。双有效点即使不连通也返回 B；将真实排序输出传给同组真实 Route 40 得到 GP5003。在可达图上，输入 S,B,A,C 得到 A,B,C 并由下一笔 40 返回 SA、AB、CB。本例用合成客户端衔接两次服务。[过滤](baseline-on-02/diff/trace.jsonl) · [排序接 40](semantics-on-01/tsp-to-route/trace.jsonl) |
| 混合方向图、两种底盘、开关前后对照 | 差分和阿克曼的类型 10、40 均返回第一段方向 2、第二段方向 3。倒车限速关闭时沿用地图的 (−0.17,0.31)，开启时第一段变为 (−0.5,0.5)，第二段仍用地图值。两条平行边共端点时差分输出先列出的 expensive、阿克曼输出搜索实际选中的 cheap。[差分](baseline-on-02/mixed-10-1/trace.jsonl) · [阿克曼](baseline-on-02/mixed-20-1/trace.jsonl) · [差分平行边](extended-on-02/parallel-10/trace.jsonl) · [阿克曼平行边](extended-on-02/parallel-20/trace.jsonl) |
| 两段权重总和 9,999,999、10,000,000；另作单边权重 10,000,000 | 前者成功，累计恰到阈值报 GP8004，诊断阶段 reconfigure_plan。单边恰到阈值由搜索先报 GP5006，阶段 normal_route_search。[阈值对照](semantics-on-01/weights/trace.jsonl) |
| 5.5 秒才应答取图或撤去地图服务，缺失 TF，初始化底盘 99 | Route 和 TSP 的取图失败均报 GP1001，阶段与 operation 可从 ON 快照区分。慢应答夹具的单线程观察端也在等待 5.5 秒，端到端计时包含这一等待。11 缺 TF 报 GP1002。错误底盘下 Route 报 GP2005、空点 TSP 报 GP2008，后续 Route 再报 GP2005，等待期间也收到了心跳。[取图](extended-on-02/map-service/trace.jsonl) · [TF](extended-on-02/tf/trace.jsonl) · [故障序列](extended-on-02/invalid-init/trace.jsonl) |
| 类型 201、相近两点、改变终点航向、阿克曼直角弯 | 201 报 GP2004。在测试图上采两组相近点分别得到 same_mode 和短路段。只改变请求目标航向时仍走 SA、AB，末节点姿态来自地图。阿克曼正向边反向起步报 GP6004；同一个直角弯，普通请求报 GP6003，明确给出两段的 40 可实际返回 SA、AB。[位姿和 201](semantics-on-01/orientation/trace.jsonl) · [阿克曼](semantics-on-01/ack-fail/trace.jsonl) |
| 同一节点重复 101 次和 102 次，给每个点不同的 ID，长度相等 | 101 个点返回 100 个目标；102 个点返回空的 id、tsppath 和 allpath，没有业务日志故障。随后发送双点正常返回 B。两个非起点停车候选 A、C 的另四笔 Route 12 实测均选中 C。随机分布未测。[TSP 严格阈值](thresholds-on-01/tsp-cost-boundary/trace.jsonl) · [停车候选](thresholds-on-01/park-candidates/trace.jsonl) |

## 定位与重跑

`final-observations.json` 的 `counts` 指向每个测试组的最终批次。`runs[].rows[]` 给出组名、预判、实测、故障、耗时、序列化摘要和 trace 行号。每组的 `input.json` 固定点位、图、方向、配置和请求顺序。`trace.jsonl` 保存真实 ROS 请求、取图结果、响应、心跳和业务日志；最终批次额外保存请求、地图、响应和处理后点云的 CDR 十六进制。诊断 ON 增加故障快照。`gp.log` 保留节点输出和请求之间的状态变化。每请求超时 15 秒，组超时 90 秒，整批 300 秒。重放时规划与 TSP 的输出由新启动的 GP 重新计算。

在工程根先通过部署套件生成新的安装回执，再传入两种模式的回执运行服务套件。命令使用全新的输出目录。需要当前工程记录的依赖 DEB、Humble 和具备回环隔离能力的 Linux。旧的 /tmp 可清空后从下列入口重建。

```bash
python3 -B runs/g0/20261124/full-01/deployment/replay.py /tmp/g0-build-repeat
python3 -B runs/g0/20261124/full-01/service/replay.py /tmp/g0-service-repeat /tmp/g0-build-repeat/install-off/runtime.json /tmp/g0-build-repeat/install-on/runtime.json
```

用下列入口与本批对照。差异记录到 `reference_differences`，服务业务故障照常保留。需要比较其他 GP 提交时，使用对应提交的安装回执及明确的 `--expected-commit`。两种模式要分别核对真实 GP 的包和依赖。[输入生成](cases.py) · [原生服务客户端](native/service.cpp) · [调度入口](replay.py)

```bash
python3 -B runs/g0/20261124/full-01/service/summarize.py /tmp/g0-service-repeat --reference runs/g0/20261124/full-01/service/final-observations.json --file comparison.json
```

早期 Python ROS 驱动在进入服务前因模块读取权限失败，三次尝试均未产生 GP 响应。早期普通沙箱也拒绝编译器试编译。用独立回环域和只读根运行原生客户端之后取得以上服务记录。[首次驱动错误](off-01/driver.log) · [快照驱动](off-02/driver.log) · [另一个私有环境](off-03/driver.log) · [首次试编译](build_off1/build.log)
