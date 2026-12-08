# 安装制品、旧消息与公开 C++ 接口

固定 GP 提交为 `6e37572a92f76434b6ef6e21b580dba85d26f883`。在 amd64、Ubuntu Jammy、ROS 2 Humble 下从 Git 对象复制源码，运行原生 `route_planner/make.sh`。依赖输入逐包核对 [OFF 清单](off-02/execution.json) 和 [ON 清单](on-01/execution.json) 的 SHA。最初两次构建用于验证可执行程序和库。两份源码归档中 47 个文件内容正确，测试夹具漏保留两个 make.sh 的执行位。保留 Git 文件权限重建后的 OFF 和 ON 源码归档，其文件名、内容和执行位均逐项符合提交。[四份归档逐项核查](observations.json)

| 实测项 | 结果与直接证据 |
| --- | --- |
| 真实构建和交付 | 原生默认 OFF，显式 ON，均生成 `build_out/debs/ros-humble-leador-route-planner-3.0.3_jammy_amd64.deb`。规划与故障两个 ROS 包同在一份 DEB，control 中无 Depends/Pre-Depends，控制归档仅有 control 文件。公开版本号为 `3.0.3-r1.3.off`、`3.0.3-r1.3.on`。[OFF 控制文件](inspect-off-02/control.txt) · [ON 文件清单](inspect-on-02/payload-list.txt) |
| 安装态依赖和模式 | 两模式均实际使用 2.0.0 的旧日志消息，34 个头、库或消息文件逐个与依赖解包件一致，节点 ldd 指向各自前缀。两套库保留心跳和旧日志类型，扩展符号仅见于 ON。OFF 输入不含 GlobalPlannerFault。默认裸 colcon 在不设诊断变量时实际生成宏 1；缓存和环境冲突、非法变量分别被 CMake 拒绝。安装包启动描述经 `ros2 launch ... --show-args` 解析。[OFF 安装回执](inspect-off-02/runtime.json) · [ON 安装回执](inspect-on-02/runtime.json) · [colcon 配置](variants-01/installed-config.txt) · [配置正反例](variants-01/execution.json) |
| 编译期与 ROS 线上的类型 | GP 用到的 GetRoutePath、GetTspPath、GetRouteMap 以及心跳、MqttLogger 在提交 `messages@b8477f5` 和这两种依赖中的字段声明相同。两套依赖均缺该提交的 GetStaticObs，OFF 另缺 GlobalPlannerFault。八个同名通信消息共享库，OFF 的已定义动态符号名称在 ON 中均能找到。此比较仅覆盖名称与消息声明。[逐文件和逐库](interfaces-01/interfaces.json) |
| 可重复发布和失败路径 | 两模式各重跑原项目 12 项打包边界。另从默认目录真的发布 OFF，重复提供同一依赖时失败，先前 DEB、回执及源码归档三个 SHA 全部保留；随后成功重建，六个自有工作目录的旧标记消失，无关包标记保留。[真实重建与 SHA](off-03/republication.json) · [OFF 边界 12 项](sdk-off-02/packaging-boundaries.log) · [ON 边界 12 项](sdk-on-01/packaging-boundaries.log) |
| 安装态公开 C++ 接口 | 各用独立下游执行 CMake find_package(route_planner)，包含两包头及构建诊断头。编译链接规划器三个构造、析构和公开方法，含 ROS 回调；涉及 ROS 节点的入口在这里观察符号可链接性。可执行文件实际运行两种搜索、TSP 四种模式及非法模式、投影与拆边、方向、配置默认值、全部 55 个故障枚举和未知值 9999。TSP 三点固定首尾时，本例返回输入顺序，新的排序对象的展开数组为空。用 PlanFault 首先写入 OK 时返回 true，后续失败仍可写入。[消费者源码](consumer/sdk.cpp) · [OFF 原始输出](sdk-off-02/sdk-run.log) · [ON 原始输出](sdk-on-01/sdk-run.log) |
| 公开声明缺定义 | 两个独立下游目标成功编译至链接阶段，两种模式各报 18 个不同的 undefined reference，覆盖 tsp::setMap、Graph_DG 构造/析构和七个方法、tsp_sa 两个构造/析构及五个方法。重复出现的析构报错按符号去重。工程外车端有无直接调用这些符号仍未知。[输入](consumer/missing.cpp) · [OFF 链接原文](sdk-off-02/missing-link.log) · [ON 链接原文](sdk-on-01/missing-link.log) |
 
初次普通沙箱复制源码时拒绝写临时目录中的 CMakeLists.txt，两个首次解包尝试在写临时头文件时被拒绝，第一次消费者尝试也受沙箱限制。重试均在先获宿主批准后使用全新隔离目录，后续结果见上表。[消费者首次失败原文](sdk-off-01/configure.log) 测试只在临时根解包并重定位 CMake 元数据，适用范围为本机下游编译、链接、执行和文件布局。ARM 构建、实车升级和现场二进制安装仍缺目标设备证据。

## 重跑

在工程根执行以下命令，参数必须是新目录。每个阶段的输出、命令、输入 SHA 和原始返回码保存在该目录，失败的独立模式继续。源码快照、构建及解包数据分别在新建 /tmp 中，保留以便检查。终端运行者须可读本项目记录的旧依赖包及系统 Humble 环境。

```bash
python3 -B runs/g0/20261124/full-01/deployment/replay.py /tmp/g0-deployment-rerun-01
```

逐项查看 `stages.json`、两份 `sdk-*/execution.json` 和 `build-off/republication.json`。SDK 负例的链接返回非零是要观察的原始结果。普通与随机 TSP 的具体返回都在每次 sdk-run.log 中。本批以文件名、点列、首尾约束及路径代价读取随机结果。

**重复目标的库级行为。** 在双向节点链 0–1–2 上，每段权重 10，调用长度引用重载搜索 1→1 得到空向量，预设为 −31 的长度引用仍为 −31，搜索器成员长度变为 0。固定首点的开放 TSP 比较三组输入，0、1、2 的代价为 20，0、1、1 为 100000010，0、0、0 为 200000000。三组均返回这些点。矩阵中映射到同一节点的点对保留 100000000。重跑时以解包回执目录和新输出目录作为 `repeated.py` 的两个参数。[完整代价矩阵与日志](repeated-off-01/step-2.log) · [独立 SDK 输入](repeated/repeated.cpp)

**同进程双实例。** 在独立回环、PID 和 IPC 命名空间中，用 OFF 安装库创建两个完整初始化的规划器，均为底盘 10。B 首先直接调用 11 报 GP2010；A 随后通过 10 得 0→1→2；销毁 A 后，B 在其自身的单边图上用固定 TF 和合法空点云直接调用 11，成功得 0→2。B 的 `currentPlanFault()` 此时仍为其第一次直接调用留下的 GP2010。手动清除该成员后重做 11，同样成功且故障为 GP0。ROS 外层入口另有每请求清故障步骤。重跑时给 `shared.py` 传入 OFF 解包回执和新目录。[原始输入](shared/shared.cpp) · [每次返回与故障](shared-off-01/step-2.log)

**SIGINT 退出。** 生产节点在执行器退出后尝试调用 `sendHeartBeat(SHUTTING_DOWN)`。本轮服务六套用例的 38 个节点进程均记录了 `rclcpp_ok=false`、尝试发送及返回值 false。发送库检测上下文有效性的位置在 publish 之前。这条停机路径实际没有发出最终状态。运行期间的定时心跳属于另一次发布。[38 个进程原文定位和指纹](shutdown-observations.json)

统一部署入口也从全新目录实际重跑，八个阶段走完。原生双模式与解包、消费者、配置、消息接口可重复运行，预期的 SDK 缺符号链接在两种模式各返回非零。重复目标与跨实例是可单独重跑的补充观察。[统一入口重跑回执](replay-check.json)

**构造与初始化。** 同一 OFF 安装库中实调三个公开构造。默认和仅名称构造后规划器未初始化；带 TF 构造返回时，两个服务、两个客户端、点云发布和心跳定时器句柄均已建立。默认实例调用 initialize 后也具有这些句柄；再换 TF 指针与名称调用 initialize，原指针和服务对象保留。随后两次 start_heartbeat 沿用已有定时器。使用 `shared.py --probe lifecycle` 可重跑。[生命周期实测](lifecycle-off-01/step-2.log)

## 重构前后如何逐字段对照

`compare_cdr.py` 使用 ROS 2 的 `rclpy.serialization.deserialize_message` 和旧版生成的消息类型，按服务组、同进程调用顺序和案例名配对。它先检查配置、规则、先前调用及输入一致性，再解码实际请求、实际取图回复中的路网与实际服务响应。只从响应对照中取出 `routepath.header.stamp`，两边的原值逐次列出。它保留数组次序、长度及完整嵌套字段，列出每个变动字段的前后值。地图服务两次都未返回时，相应无图事实也相同。采集过的 TF 和点云以及它们的时序可在对应 trace 中另查；这里比对其预设配置/输入。对照后的单次随机选择不可推为跨种子确定性。

此次 OFF/ON 共 132 组对应输入，涉及 109 个 Route 和 23 个 TSP。实际请求字段均一致，地图输入一致，132 对响应业务字段均相同。52 对 Route 的响应头时间戳出现差异。每条独立记录保留两侧原始 CDR 的行号和 SHA。同输入的负向测试只在临时副本中换入一份现存的其他真实响应，比较器准确指出唯一的案例及变动字段。[全量对照汇总](cdr-02/summary.json) · [逐例字段与时间戳](cdr-02/pairs.json) · [比较器负例](cdr-control-01/control.json)

示例从工程根运行，后两个输入目录可分别给重构前和重构后各自的服务证据目录。比较同一模式时给两侧传同一模式名。

```bash
d=runs/g0/20261124/full-01/deployment
s=runs/g0/20261124/full-01/service
python3 -B "$d/compare_cdr.py" "$d/inspect-off-02/runtime.json" "$s" "$s" /tmp/g0-cdr-check-01 --left-mode off --right-mode on
```

[独立证据复核](peer-check-02.json)从原始 JUnit、逐请求 CDR、两张场景地图及真实行动消息重建观察索引，可据案例名回查两种模式及真实调用方。测试端主动取消的行动在索引中保留了取消事件。
