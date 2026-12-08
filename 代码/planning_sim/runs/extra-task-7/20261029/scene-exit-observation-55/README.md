# ET7 检查点55：scene退出转换异常的只读现场

所属planning_sim，fearture，96f17bb＋45/49–53；前序[54恢复](../explicit-recovery-54/README.md)业务链有限独立通过，两代scene收到受控SIGINT后take_message转换异常exit1。ET5既有登记不构成已修复或豁免，本批不猜测性吞错。

在scene主入口异常路径记录一条有界stderr JSON：context.ok、异常类型/文本、单调时间、仅rclpy.executors._take_subscription traceback里的订阅topic/type。最多16层，不读取payload/整份locals，不新线程/执行器/信号处理器/依赖/共享状态；原异常bare raise及原finally清理保持。观测失败隔离，不修改第三方ROS或全局配置。

实际main受控spin异常/KeyboardInterrupt/观测写失败测试、受影响包构建后，复用54原显式恢复用例和相同53-fault02输入；目的定位异常现场，业务/时序门不变。每场≤10分钟、采集≤512MiB，2秒只读尾采集后正常stop。修改前副本before，轻量脚本/报告随工程，原始失败及过程副本到ET7验收/回退/争议关闭后复查，2026-11-29复查；无删除迁移提交。

外部同症仅作检索线索：[ROS joint_state_publisher #117](https://github.com/ros/joint_state_publisher/issues/117)；不能据此认定本机同因或忽略错误。

独立审查补正：订阅名取本机Humble纯Python缓存字段sub.topic（输出configured_topic），不访问topic_name原生handle；context.ok是异常处理时的观察，不推断异常发生瞬间状态，不据此豁免。

定向47项通过，完整适配器878项通过23.01秒；新增7例实调main验证原异常对象、context true/false/不可读、stderr失败及KeyboardInterrupt原清理。本批源冻结847项排除明确pytest缓存，probe原样、runner仅批次标识变化；无新控制能力。

实际recovery-01业务探针收集通过，56份有效timing/555源帧，无>100ms慢帧；847源码未变，17记录实例退出registry空。首次LoadScene切换的scene受控退出捕获：/json_route_map、sta_nav_msgs GeometryGraph、handler观察时context_ok=false、原RuntimeError仍抛出；最终stop不复现。摘要executor-exception-findings.json，不能把handler状态推断成抛异常瞬间，也不能认定消息内容错误或据此免错。时序旧失败、scene退出错误均未宣称修复。
