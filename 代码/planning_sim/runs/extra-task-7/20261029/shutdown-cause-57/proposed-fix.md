# 57 最小修复方案（待确认生命周期变更）

本机真实 rclpy.take_message + GeometryGraph 转换夹具：正常消息成功；构造期间向自身发送 SIGINT 后产生与55/56完全相同的 RuntimeError；普通 ValueError 也被转换为相同错误；仅登记停机标志时转换成功且context仍有效。四项结果原样保留。说明已复现可导致现场症状的机制，不声称证明历史每次异常的唯一原因。

## 建议修改

只改 scene_manager_node 和 tracker_node 的 main 及一个小型共享信号辅助模块。启动时用现有 rclpy SignalHandlerOptions.NO，临时为 SIGINT/SIGTERM 安装只置本进程退出标志、不抛异常且不销毁context的处理函数。继续使用原单线程executor，在回调之间检查标志；空闲 spin_once 等待最多0.1秒。退出后按原顺序关闭诊断、destroy_node、shutdown context，最后恢复原信号处理函数。不改 launch/stop/supervisor 的信号目标、超时或升级顺序，不新增线程/进程或控制/世界tick入口。共享辅助模块只负责信号和spin边界，不接管任务、安全锁或进程组。

这将允许正在转换/执行的一个回调完成，再退出，而不是在其中异步抛 KeyboardInterrupt。若回调阻塞，仍由原launcher/supervisor超时升级并判失败，0.1秒只表示空闲等待上界，不承诺任意业务回调退出上界。SIGTERM也请求同一退出路径，不能绕过原SIGKILL兜底。重复信号只保持退出请求；真正回调/转换错误继续原样抛出，已有scene只读异常摘要保持；不按错误文本或context状态吞错。

## 验证与回退

修改前保存当前两main及测试副本。先检查正常与异常清理、初始化失败、重复SIGINT/SIGTERM、信号恢复、处理中信号、原错误对象保留；再用真实安装rclpy在隔离进程复现同一个转换触发点，确认进入退出路径、context顺序和exit0。普通错误负向须仍非零。构建适配器、运行受影响与完整现有测试，最后用已审查54/55显式恢复runner核两代scene及最终tracker正常退出/档案/所有权，保留所有失败。

新增测试仅定位/验证修复，不补偿原ET7被验收版本；修复后记录新源码版本再重验。仅撤回本批main和辅助模块可回退，先核对后续差异；不自动还原历史未提交成果。地图/算法/安全门/验收阈值保持原义。原运行停顿和S8混合自动分类仍独立开放。

确认依据：AGENTS.md §2.2 对运行控制/重大契约变化要求实质修改前确认；本方案改变两个节点的信号退出语义，先给具体修改面及证据供确认。没有修改生产或系统库。

参考（2026-10-29只读查阅，Humble分支不代表已安装二进制完全同源码）：[rclpy subscription.cpp](https://raw.githubusercontent.com/ros2/rclpy/humble/rclpy/src/rclpy/subscription.cpp)、[utils.cpp](https://raw.githubusercontent.com/ros2/rclpy/humble/rclpy/src/rclpy/utils.cpp)、[signal_handler.cpp](https://raw.githubusercontent.com/ros2/rclpy/humble/rclpy/src/rclpy/signal_handler.cpp)。本机复现为当前已安装库的直接证据。
