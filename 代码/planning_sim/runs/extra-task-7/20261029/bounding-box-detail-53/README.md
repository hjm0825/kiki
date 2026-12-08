# ET7 检查点53：bounding_box单表达式定位

所属planning_sim，fearture，96f17bb＋45/49–52。前序[52](../actor-read-detail-52/README.md)首ped状态构建407.825ms，get_control13.9us，时序仍未修复。

CARLA0.9.16上游实现显示Actor::GetBoundingBox经Simulator转发到Client::GetActorBoundingBox，调用CallAndWait("get_actor_bounding_box")；这只是候选机制，不替代本机慢帧定位。出处：[Actor.cpp](https://raw.githubusercontent.com/carla-simulator/carla/0.9.16/LibCarla/source/carla/client/Actor.cpp)、[Simulator.h](https://raw.githubusercontent.com/carla-simulator/carla/0.9.16/LibCarla/source/carla/client/detail/Simulator.h)、[Client.cpp](https://raw.githubusercontent.com/carla-simulator/carla/0.9.16/LibCarla/source/carla/client/detail/Client.cpp)，读取2026-10-29。

复用现有timer，移动两处control mark至原box=actor.bounding_box前后，分别命名BOUNDING_BOX_READ与FOOTPRINT_CONTROL_FIELDS；没有增加读取/分段数量（4actor仍20）、线程、进程、共享状态、依赖或业务改变。旧52 phase语义及失败原始数据不改。单表达式耗时也包括调度，不推断服务端内部原因。

剥除观测AST、原属性调用/异常/输出、容量/失踪边界定向验证后，复用原物理探针和52-v2两秒只读尾采集。单场≤10分钟、采集≤512MiB，所有结果独立保存。轻量报告/脚本随工程，过程副本及原始失败到ET7验收/回退/争议关闭后复查，2026-11-29复查，不清理迁移提交。

首轮fault-01原探针收集成功且48份分区有效/474源帧，无>100ms慢帧，本轮未复现；不能取消旧失败。外层FAILED_OR_PARTIAL唯一原因是冻结在82项测试前，误纳入pytest缓存nodeids并发现其变更；source-freeze-classification.json逐项核847源码不变，另5项为测试缓存，原run-result不改。9进程正常退出registry空。

fault-02保持同源码/探针/两秒尾采集，再做一次有界重现，run-owned-case-v2.py仅case和冻结清单改为source-after-tests.json（847源码排除已明确5个pytest缓存），原清单/失败保留。若不复现不称修复，不无限重跑取成功。

启动前：82定向测试通过0.56秒、构建2.90秒通过，独立AST/实际property getter/异常/容量/runner差异复核无阻断。before保留生产源与测试修改前副本。

fault-02原探针收集通过、50计时分区/496源帧有效，无>100ms，847源码无变化、9进程正常退出registry空。两轮都未复现，bbox仅保留候选机制，不据此实现缓存或宣布根因已修复。后续先[54显式恢复](../explicit-recovery-54/README.md)，旧时序失败继续OPEN，在后续真实场景保留53明细采集。

独立raw审计fault-02有限通过，见independent-review-fault-02.json：101组持续5.020秒物理/控制锁存证据、4份连续原始档案与DDS逐字段一致、当前11源及真实Panel对应。资源观测窗口不足、GP成功不解锁和现场视觉不由此证明；旧时序失败保持。
