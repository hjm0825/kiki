# ET7 检查点52：actor读取有界定位

所属planning_sim，fearture，96f17bb＋45/49/50/51修改。前序[51](../motion-after-detail-51/README.md)状态构建耗时496.679ms，publish仅0.357ms；仍无具体调用归因。

本批复用已有局部timer，将51第一组改为EDIT_PREPARE，再每个actor按LIVE_POSE_SPEED、OBSERVE_TRANSFORM_STATE、CONTROL_READ、CONTROL_FIELDS四段标记。只原地插入观测，不增加actor getter、不改变返回/异常/状态/控制/阈值。后续collision/publish/diagnostic保持，原父分区及before_truth十段语义不变。四对象20段≤原24上限，更多对象超限时明示invalid，业务不截断；历史51四段不改。

验证：观察剥离AST、受影响测试/构建和原条件单场重现。实际timer须valid且连续加和/父包含正确；观测有效不等于物理验收通过。原始证据保留fault-01，≤10分钟、≤512MiB；轻量报告脚本随工程，过程副本和争议失败原始证据到ET7验收/回退/争议结束复查，2026-11-29复查，不清理迁移提交。

定向初版49通过，增强版64通过0.53秒；包含18组合vehicle/walker真实after_tick夹具，正常/observer失败/原getter异常对象，4/6对象及消失continue。源码业务AST等价；51刚完成835全回归，本次受影响局部复核。原探针不变，源冻结852项。

独立启动前审查无阻断，计时工具孤立10000次：4段中位5.057us、20段19.757us（差14.700us），20段p99为29.043us；真实payload另核，工具基准不代表全部运行开销。见timer-cost.json。

第一轮fault-01：原物理持续停稳失败；probe收到13901帧，相比13900接收间隔571.8ms，第一ped仍stopped=true、其后三对象false，速度皆零。权威journal仅到13900；29份正常timing有效，但慢帧计时未捕获，不能用timing-audit.json的局部有效结论冒充慢调用覆盖，补充限定见fault-01-coverage.json。9进程退出、源码未变、registry空。

第二轮fault-02继续同源码及原探针判据。run-owned-case-v2.py只增加独立case目录及probe退出/恢复暂停后的2秒只读尾采集，observer保持监听后照常正常stop。失败判据/退出码不变，不隐藏首轮失败，不操作控制。用audit-timing-v2.py保存各case独立审计。

fault-02原探针收集通过，但不表示停顿修复：源seq287 tick0.412225秒，首ped1的OBSERVE_TRANSFORM_STATE为407.825ms/CPU345us，get_control13.926us。45份有效明细、429源帧，包含/加和/对象名检查通过；9进程退出、源码不变、registry空。此轮低于0.5秒停稳连续性门，不能覆盖48/50/51/52首轮失败。fault-02-summary.json记录实际payload体积及两秒尾采集源序号；物理raw审核与恢复尚未完成。

外部代码核对（2026-10-29，仅解释上游接口，不替代本机二进制行为证明）：CARLA 0.9.16 [Walker.cpp](https://raw.githubusercontent.com/carla-simulator/carla/0.9.16/LibCarla/source/carla/client/Walker.cpp)和[Vehicle.cpp](https://raw.githubusercontent.com/carla-simulator/carla/0.9.16/LibCarla/source/carla/client/Vehicle.cpp)的get_control读取actor snapshot，不能仅按Python函数名猜作同步服务RPC。实测该读取小，当前慢段仍含多个原调用，未唯一归因。
