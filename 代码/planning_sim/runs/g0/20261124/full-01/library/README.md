# 固定提交 GP 库级复验

GP 提交 6e37572a92f76434b6ef6e21b580dba85d26f883。amd64 ROS 2 Humble。ON 和 OFF 各运行 **101 个独立命名用例**，各含原库 56 例、本批 45 例。每种模式的 62 个纯计算用例和 39 个含节点的用例均完成，JUnit 失败、错误、跳过均为 0。两套二进制从工作区固定源码和对应诊断生成头编译，依赖使用本工作区已冻结的双模式依赖目录和系统 Humble，详细源 SHA、对象沿用链和完整实际命令见 [OFF 构建](suite-build-off/build.json)、[ON 构建](suite-build-on/build.json)。运行使用独立网络、IPC 和 PID 命名空间并只挂载本次证据输出为可写。

[101 项逐用例清单](cases.json)逐条关联测试源码位置、两次原始 JUnit 和实际记录的属性。原有用例覆盖故障模型 6、地图校验 14、方向解码 4、普通搜索故障 6、阿克曼搜索 7、几何 11、接入与点云封边 3、配置 5。不同层级共用算法时，不能仅凭库测推断 ROS 客户端如何填字段、完整服务结果或实车表现。

| 条件 | 双模式观察 | 原始证据（OFF 示例，ON 对应目录同名） |
| --- | --- | --- |
| 组装单边 1000 万；两边累计 1000 万；累计低 1 | 前两组都清空路段并报 GP8004，证据分别含 edge_weight、path_cost。低 1 得到 2 段，端点限制原值 77，中间两处置 255 | [Assembly.xml](suite-off-nodes/Assembly.xml) |
| 有效有向图上普通搜索距离初值上限 | 216 节点、215 条均可通行的边，累计 2,147,483,647 仍被普通搜索判 GP8005，两个可达标志均为 1，封路数 0；累计减 1 搜索成功。单测搜索层可独立于组装器复现 | [SearchBounds.xml](suite-off-numeric/SearchBounds.xml) |
| 搜索故障族与阈值 | 普通、阿克曼未初始化和索引越界都实测 GP5004、GP5005。源无出边普通报 GP5001，目标无入边 GP5002；对应阿克曼为 GP6001、GP6002。起步和后续转角差恰好 π/2 时可过，阈值减 1e−8 分别 GP6004、GP6003。GP5003、GP5006 原用例重跑通过 | [搜索边界](suite-off-numeric/SearchBounds.xml) · [已有关断用例](suite-off-numeric/DijkstraFailureResult.xml) |
| 搜索、拼接和组装的自环语义 | 同节点普通结构化搜索给 [1,1]，阿克曼给 [1]；用于 TSP 的带长度引用重载返回空，传入长度哨兵 137 保持。对单条无自环道路，差分有序点重复首点或末点都先得到含重复节点的索引，组装报 GP8003。阿克曼重复首点可得到有效的一段；重复末点在 unstop_segment_materialize 报 GP8003 | [索引与长度](suite-off-numeric/SearchBounds.xml) · [逐组结果](suite-off-nodes/AttachmentBounds.xml) |
| 动态区、点序与方向 | 闭合多边形加 d_out/d_back 时，出区、入区分别新增 87、121 个采样点的边；类型 1、direct=110、速度上限 0.75，入反向区时目标朝向反转。双端同时可接或少一个门户时原图不变；距离已有节点 0.39 米跳过，0.4 米可加边。四角未重复首角时，本例不触发；几何库会先移除最后一项 | [PlannerMethods.xml](suite-off-nodes/PlannerMethods.xml) · [早期四角输入原失败](nodes-off/PlannerMethods.xml) |
| 路段输出、倒车和选边 | 无指定边时同向平行边选先匹配，反走选最后一次合法匹配；指定索引时可得到另一路段。倒车限速开启得 [−0.5,0.5]，关闭保留图上的 [−1,2]。动态端点复制邻段方向后速度仍沿用复制方向之前的值。反走采样顺序、航向、左右车道及半径符号另有断言 | [Assembly.xml](suite-off-nodes/Assembly.xml) |
| 拆边临时节点数与接入故障 | 已有 65535 节点可插入索引 65535；已有 65536 节点再拆边报 GP3003，图规模保持，吸附已有端点仍成功。公开 updateGraph 可显式传入 GP4004 并从图外输入触发；这只是公开方法传参，Route 11 本身沿用起点 GP4001、终点 GP4002 | [AttachmentBounds.xml](suite-off-nodes/AttachmentBounds.xml) |
| 点云坐标、时间与高度 | 输入帧名不同于 base_link、戳为 3，缓冲里有 3、4 两次变换。原方法采用最新 map←base_link，实际订阅者在 map 中收到 (7,2,40)，旧缓存被覆盖、NaN 被移除，平面障碍保留 (7,2)。该例输入 is_dense=false。地图边界上单点封两条重合路段、投影范围外不命中另有对照 | [CloudTransform.xml](suite-off-nodes/CloudTransform.xml) · [原接入库测](suite-off-nodes/Attachment.xml) |
| 传统测距与配置 | 最近节点跳过 stop、wait、whistle、arm1 或 task_id=2，arm 本身保留，等距取先，全部排除得 −1/1e13。传统采样边方法返回到最近采样点的距离，直线投影另测。参数覆盖角度两端、NaN、正负、规则次序和 ROS 声明类型错误 | [方法](suite-off-nodes/PlannerMethods.xml) · [配置](suite-off-nodes/MoreConfig.xml) |
| TSP 公开库和随机停车 | 开放/闭合代价对照为 5/12。断路双点仍返回目标索引，展开可带中间节点且 id 标为 −1。四种锚定模式、无效模式与闭环等代价保序均有输入。只有 S 这个停车点时，直接 Route 12 返回 [S,S]，两个停车点含 S 时总选另一点 | [TSP](suite-off-numeric/TspLibrary.xml) · [停车](suite-off-nodes/PlannerMethods.xml) |
| 故障码分类 | 对枚举与一个未知码直接调用健康分类函数，完整记录每项字符串。例 GP5006 为 OK、GP7002 为 DEGRADED、GP8004 为 FAULT、GP8999 为 UNKNOWN。故障实际抛出与仅分类应分开计 | [分类映射](suite-off-numeric/HealthClassification.xml) |

**防御分支边界。** 阿克曼 GP6005 要求已找到终点、回溯中边索引或 parent 丢失，或回溯长度超过两倍有向边数加一。当前单线程有效图上，新状态的入边来自遍历到的合法边，每次入队同次登记 parent；非负权下仅严格变短才更新，每条有向边最多有两种行驶状态。未找到用有效请求触发该守卫的例子。图校验的节点数超过 INT_MAX 守卫未实测；前表的 65536 仅覆盖拆边的 uint16 限制。点云处理的 false 出口已经先写 GP1002，在这些前提下 Route 11 之后的无故障兜底 GP7003 未触发。故障枚举分类测试不会把未触发守卫计为真实故障。

**重跑。** 在项目根运行下列命令。第一步直接只读消费正式源码、已冻结的编译依赖和 Humble，输出新临时目录；第二步在只读文件系统和新的命名空间运行，输出独立回执。新实验须选择未用过的名字。后续比较其他干净 GP 提交时为 run.py 显式指定 --expected-commit；运行清单仍记录实际提交。复用标志要求当前提交和对象指纹都一致。受限宿主分别按实际权限放行只读构建与隔离执行。本批保留系统头读取受限的早期回执 base-off、base-off-02；随后将宿主只读编译与隔离运行拆开。原四角形夹具及其失败仍可在 [旧输入](build-off-02/characterization_test.cpp) 与对应 XML 核对。临时 ELF/对象可按记录重建。

```bash
python3 runs/g0/20261124/full-01/library/run.py replay-build-off --mode off
python3 runs/g0/20261124/full-01/library/replay.py replay-build-off replay-off
python3 runs/g0/20261124/full-01/library/run.py replay-build-on --mode on
python3 runs/g0/20261124/full-01/library/replay.py replay-build-on replay-on
python3 runs/g0/20261124/full-01/library/index.py replay-cases.json replay
```
