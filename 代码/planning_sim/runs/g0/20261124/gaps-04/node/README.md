# GP 节点、诊断与原始 launch 的差项复验

本岗负责冻结清单中的 27 条服务判断、4 条核心判断和 1 条启动判断。32 条中，27 条实测、3 条部分实测、2 条仅源码。该分母按原判断计数。19 个最终试次包括 OFF 8 个、ON 11 个，全数正常退出。每个试次可以支撑多条判断。[逐条可查的条件、实际结果与定位](matches.tsv) · [冻结清单](../original-120.json) · [OFF 运行状态](off-04/progress.json) · [ON 运行状态](on-04/progress.json)

## 运行结论

| 条件与核验目标 | 观察到的实际表现 | 判定及原始证据 |
|---|---|---|
| 用安装包发布的 launch 创建节点，读回随包 YAML 的 9 项参数 | 两种模式均为日志目录 /opt/leador/logs/、倒车限速 false、车型 20、d_line 1.0、update_edge_dis 0.1、angle 1.0、turn_angle_threshold 1.57、curve_factor 0.3、d_plan_speed 0.5。图上可见两个规划服务、TF 和静态 TF、心跳、障碍云订阅与输出。 | D-35 实测。[实际启动命令](on-04/launch/launch-command.json) · [OFF 参数与图](off-04/launch/launch.jsonl) · [ON 参数与图](on-04/launch/launch.jsonl) |
| 查看初始化后 GP 自身持有哪些回调组、定时器和 TF | 两规划服务与障碍云订阅同属一个互斥组；取图与自由路径客户端同属另一个互斥组。三个受控普通定时器在这两个真实组中运行，同组最大同时执行数为 1，在第一个占用期间客户端组完成一次回调。实际 main 构造出的 TF 缓冲区使用独立线程，本机执行器配置 24 个线程。 | SVC-038、040、CORE-N04 实测。调度计数来自额外注册的定时器，业务服务和点云归属由实际成员直接查询。[组与调度](on-04/normal/sdk.jsonl) · [原 main 读值](on-04/file-main/driver.log) |
| 核对旧日志及 ON 诊断的真实元数据 | 旧日志深度 10，reliable、transient_local。旧订阅样本两模式均有 ROS 时间、level=2、from=route_planner 与 GP2008 中文原因。ON 快照深度 1，reliable、transient_local；独占组上的周期为 1 秒。实际健康消息中的 48 位 GID 与快照发布器逐位一致。 | SVC-006、011、018 实测。[旧消息 OFF](../../full-02/audit/off-01/requests/observation.jsonl#L20) · [旧消息 ON](../../full-02/audit/on-01/requests/observation.jsonl#L32) · [端点与 GID](on-04/normal/sdk.jsonl) |
| 令本进程旧日志主题与已有的异型主题重名；单独让健康源的主题发生同类冲突 | 旧发布器构造失败时输出 GP_LOGGER_INIT_ERROR，节点继续构造。单独使健康源建不成时，ON 快照发布器仍创建。依赖 Source::create 自己吞掉建源异常并返回空，GP 外层 catch 未直接命中。 | SVC-007 实测、008 部分实测。[旧日志故障](on-04/collision-logger/driver.log) · [健康源与快照结果](on-04/collision-module/sdk.jsonl) |
| 私有命名空间内让 UUID 文件返回空值 | 快照回退为 2-19749794392016，后半段与该快照真实的单调开始时间相同。此试次健康源为空、快照发布器仍有效。 | SVC-010 实测。[身份与两发布器](on-04/fallback/sdk.jsonl) |
| 在测试专属节点上持有 GP 的发布锁并让另一线程调用真实发布；随后释放 | 120ms 内调用仍等待且快照序号不动；解锁后序号加 1，单调发布时间增长。 | SVC-014 实测。[锁与快照观察](on-04/normal/sdk.jsonl) |
| 有序地置空测试实例的发布器、存储，或令单次底层发布返回错误 | 无存储或无发布器时快照直接返回；底层快照发布失败写 GP_DIAGNOSTIC_PUBLISH_ERROR。旧日志缺失及发布异常分别写 GP_LOGGER_UNAVAILABLE、GP_LOGGER_PUBLISH_ERROR，ROS 与 glog 均记，ON 仍收到内部 GP2008 状态。把 OK 故障传给失败上报，原对象仍为 OK，快照为 GP8999、stage=service_failure。 | SVC-015、016、017、019、020 实测。[断言](on-04/guard/sdk.jsonl) · [错误日志与状态序号](on-04/guard/driver.log) |
| 从测试边界让诊断存储的失败写入、成功清除各抛一次标准异常 | 原 GP 写 GP_DIAGNOSTIC_CAPTURE_ERROR、GP_DIAGNOSTIC_CLEAR_ERROR，两个调用均正常返回。 | SVC-024、028 实测。异常由试验链接提供。[错误记录](on-04/store/driver.log) · [返回结果](on-04/store/observation.log) |
| 读真实心跳定时器的空单例、发送成功/失败、异常重抛 | 上游空单例时原计时器记录错误并返回。节点句柄正常时第3次返回 true、耗时37µs，暂存本测试实例的上游节点句柄时第4次返回 false、耗时11µs。前两次发布错误分别经过标准与测试专用非标准 C++ 异常转换，原 GP 记下类型和序号并重抛，两次都由观察器接回。 | SVC-043、045、046 实测，空单例及异常均为限定依赖条件。[空单例](on-04/null-singleton/driver.log) · [发送和异常](on-04/guard/driver.log) |
| 以两种输入让原 main 在返回后跳过最后一次心跳 | 有实例但未初始化时打印 true/false；受控空实例时打印 false/false。两者均执行退出清理，程序返回 0。 | CORE-N06 实测。[有实例](on-04/skip-heartbeat/driver.log) · [空实例](on-04/skip-null/driver.log) |
| 助手与实例生命周期 | 四个偏航角的双向转换均匹配。非法规则缺任一必需符号时两个解析函数均保留原三个输出引用。无故障日志函数在双标记间无输出，正对照随后写出 GP1002。最后一个 GP 所有者释放后，心跳和 ON 诊断定时器的真实弱引用过期。 | SVC-002、003、004、033、034、036 实测。[直接调用与生命周期](on-04/normal/sdk.jsonl) · [日志双标记](on-04/normal/driver.log) |
| 检查正常日志滚动与写入回调 | 原 main 设置 10MiB、0 秒缓冲；同一标准日志经正常写入滚成 10,487,626 与 1,098,335 字节两个文件。直接调用原故障写入回调生成的标记在第一卷，最后一条普通业务标记在第二卷。 | CORE-N03 部分实测。保留完整压缩日志、摘要和哈希。未以真实致命信号触发第三方处理器。[滚动与标记](on-04/roll.json) · [运行标志](on-04/file-main/driver.log) |
| 同进程两个实例、原 TSP 文件级对象 | 历史试次 B 无历史先失败，A 成功并被销毁后 B 的 11 成功。本次直接读到两个实例存在时的文件级 TSP 消息初值为空；固定实现仅定义该对象，没有其业务读写入口。 | SVC-001 部分实测。[初值](on-04/normal/sdk.jsonl) · [独立历史试次](../../full-01/deployment/shared-off-01/step-2.log#L64) |
| 第二次 OK 兜底；超 INT_MAX 原始节点数 | 同一故障副本已经在第一次检查补成 GP8999；到第二次检查前没有改回 OK 的赋值。大图守卫要求原始输入至少 2,147,483,648 个节点且有边；本次有界资源没有运行该输入。 | SVC-022、CORE-V05 仅源码。[SVC-022 固定源](../../../../../ws/src/global_path_planner/route_planner/src/route_planner.cpp#L206) · [V05 固定源](../../../../../ws/src/global_path_planner/route_planner/src/plan_validation.cpp#L64) |

## 可重跑条件与方法

使用 GP 6e37572a92f76434b6ef6e21b580dba85d26f883；本岗沿用同提交的 OFF/ON GCC 插桩构建，其安装前缀、原始 main 对象及依赖来源由各自 execution.json 提供。正式 launch、随包 YAML 另对固定源校验哈希。运行命令从本目录执行，输出目录必须是新目录。重跑整套依赖固定构建的临时前缀仍可访问。[OFF 构建身份](../../full-02/coverage-service/build-off-01/execution.json) · [ON 构建身份](../../full-02/coverage-service/build-on-01/execution.json)

```bash
python3 -B replay.py off off-rerun
python3 -B replay.py on on-rerun
python3 -B ../../source-03/core/export.py off-rerun
python3 -B ../../source-03/core/export.py on-rerun
```

使用标准 ROS 2 launch 的 launch-prefix 将正式节点命令交给隔离监督器，实际 ROS 节点与观察器在独立网络、PID 和 IPC 命名空间内运行，仅有 loopback，并在自己的可写日志目录和计数目录落盘。Query 客户端通过公开参数服务与图 API 观察，SDK 试次读取真实成员，诊断异常采用仅链接到测试进程的替身。在正式 launch 用例中没有替换 GP 节点入口。日志滚动与退出守卫试次保留真实 main 对象，并在执行器边界加观察点，各条件见源码。[驱动](replay.py) · [SDK 测量](observe.cpp) · [原 main 测量](main_observer.cpp) · [原 launch 监督](launch_probe.py) · [参数观察器](parameters.cpp)

同布局导出已核对每个模式 8 个生产翻译单元的源行与 GCC 分支位置，可合并到统一覆盖率。SDK 注入及正式 launch 都在这两份计数内，直接构造依赖边界命中的源码行不表示产品自然产生过该异常。[OFF 图身份](off-04/export/identity.json) · [ON 图身份](on-04/export/identity.json)

保留先前试次。on-01 编译时发现 Humble 定时器 API 不符。on-02 在内层 Python 环境读取系统 rclpy 时遇到权限限制；两个测试专用心跳单例异常替身还导致专用观察器异常退出，退出码 134，未据此认定生产心跳异常行为。最终试次在正式 ROS 启动器的标准前缀接入私有空间，使用 C++ 参数客户端；心跳异常改在明确的 C++ 发布错误边界注入，由观察器接回。off-03、on-03 是这次修改后的中间观测，最终计数只取 off-04、on-04。[初次编译](on-01/build.log) · [早期试次状态](on-02/progress.json) · [最终 OFF 身份](off-04/run.json) · [最终 ON 身份](on-04/run.json)

交叉抽查还核对了其他岗位的 D-16、L-R1824、L-R1897。原打包工具确有缺 Humble、架构不支持的拒绝，夹具均读到相符信息。相同任务只改边界大小写，原 TSP 日志实际从过滤 0 条变到 1 条，后一种在目标接入产生 GP4002 并返回三个空数组；另一次服务调用在 TSP 真实入口读到 mode=1、type=0。该抽查涵盖上述代表性结论。[打包拒绝](../delivery/trial-05/observed.jsonl) · [过滤干预](../library/deb-on-02/execute.log#L670) · [完整空回复](../library/deb-on-02/trace.jsonl#L46) · [TSP 入口](../library/deb-on-03/execute.log#L755)
