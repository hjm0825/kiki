# 真实任务端如何请求和消费 GP

本批从固定提交编译 move_base 和地图服务，GP 取本轮 ON 单包，三者运行于私有回环、PID 和 IPC 命名空间。观察器在任务端与 GP 之间逐字段转发同一条消息，保存动作输入、双方的 Route 消息、反馈和终态。一次故意扣留回复以核对调用方的超时策略。没有下游执行的走行用例在观察到规划完成后由观察器取消。结果码 4、5、6 分别表示行动成功、取消和中止。每次动作中测试发起取消的位置有单独事件。

| 条件 | 任务端与 GP 的实际表现 | 原始证据 |
| --- | --- | --- |
| ET9-B01 原图，目标与当前位置重合；同一路上目标改为相距 0.2 米 | 第一笔在 move_base 直接成功。第二笔已经向 GP 发出 10，返回 l_53；走到规划完成后测试取消。 | [动作与逐笔响应](observed-04/reference/events.jsonl) |
| 合成站点把 p_109 的固定朝向标志置真，车辆位于该站点 | move_base 记录 just rotate，发出规划完成反馈；没有 Route 服务调用。 | [行动事件](observed-04/station/events.jsonl) · [任务端原始日志](observed-04/station/move_base.log) |
| 针对同节点，关闭任务端 0.1 米近距提前结束，给相同起终点 | 真实 GP 返回 same_mode，任务端成功结束；另一个真实任务端方法测试保留了取消和失败的对照。 | [消息与终态](observed-05/rules/events.jsonl) · [真实调用方方法测试](observed-01/replan_state_test-runner.log) |
| 40 点列相对起点的 X 偏移依次为 −0.25、−0.5、−0.9、−12，最后到场景终点 | 实发四点。起点、−0.5、−12 和最后目标被保留，−0.9 距上一个保留点 0.4 米。goal 是默认 Pose，位置 (0,0,0)，四元数 (0,0,0,1)。GP 返回三段 l_53。 | [完整原请求](observed-04/reference/34-forward_request.yaml) · [返回三段](observed-04/reference/35-forward_response.yaml) |
| 40 没给目标；所有目标均距起点小于 0.5 米；目标在路网外 | 第一种在任务端中止。后两种实际发往 GP，收到空曲线后中止。 | [三组事件](observed-04/reference/events.jsonl) |
| S=(10,0)、A=(20,0)、B=(30,0)、C=(20,8)，普通请求及真实 40 经过 A 再到 B，终点规则要求经 C | 两笔都触发。普通路线是 S→C→B；真实 40 的 goal 在原点，路线是 S→C→S→原点，路段 ID 依次为 SC、SC、SO。 | [点列和终点](observed-05/rules/18-forward_request.yaml) · [最终路段与首尾节点](observed-05/rules/19-forward_response.yaml) |
| 任务行动编号 12 | 无缓存时中止，向缓存话题发布两段真实 GP 曲线后可进入规划完成；两笔均无 Route 服务调用。 | [对应输入与行动反馈](observed-04/reference/events.jsonl) |
| 真实 11 的成功响应在观察器被扣留 | 任务端等待超时后对同一目标发 10，该次正常转发并得到 l_53。已收到失败响应时保留旧路线、当前段和执行状态见独立调用方测试。 | [11 和 10 的相邻请求](observed-04/reference/events.jsonl) · [状态断言](observed-01/replan_state_test-runner.log) |

每个事件中的 payload 文件在同一目录。地图输入、进程、实际参数和退出结果登记在各场景 run.json。初次编译时的临时文件权限失败、三次 Python 驱动的导入失败均按原样保留。原有 C++ 消费者的 3 个可执行程序结果见[执行清单](observed-01/results.json)。本轮重跑从 [replay.py](replay.py) 启动，参数为本目录下的新批名和当次解包的 ON runtime.json。

**528 要素地图的本机测量。** 使用同一场景起终点，每种底盘各发 13 次 Route 10 和 13 次双点 TSP。进程刚启动后的第一笔单独保留，后 12 笔的客户端往返时间中位数分别为差分 8.97 / 9.74 毫秒、阿克曼 18.35 / 18.11 毫秒。Route 请求交替改变终点朝向，均返回前进方向的 l_53。TSP 均返回一个目标。退出前 GP 的 VmHWM 分别为 118800 和 118760 kB；这是整进程高水位，含初始化和真实取图。CPU 的用户态和内核态时钟滴答数随同一次运行留存。此测量条件为本机 amd64、ON 模式、合成 TF 和无运动反馈，耗时保留为观察值。[原始样本及摘要](measurements.json) · [差分进程](observed-07/profile-diff/run.json) · [阿克曼进程](observed-07/profile-ack/run.json)
