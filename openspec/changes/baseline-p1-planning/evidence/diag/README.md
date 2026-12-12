# R8 模块诊断源隔离验证

仓库根目录运行 `python -X utf8 -B openspec/changes/baseline-p1-planning/evidence/diag/verify.py`。默认使用本机 LLVM-MinGW，设置 CXX 和 DIAG_BUILD 可指定编译器及临时构建目录。脚本重新编译、执行并覆盖 results.json，逐条记录期望、实测值、源码哈希与版本。27 项检查通过，按断言计数，多个断言共享场景。未统计覆盖率。

- 直接引入 P1 的 diagnostic_source.hpp。按行提取 module_diagnostics/diagnostic_source.cpp 第 26–219、281–443、452–495 行，涵盖 retain、completed_event、set_issue、snapshots、Source 的工作记录及 Work 生命周期。文件布局变化需重新核对行号。
- 时钟按纳秒手动推进。按两份原始 msg 声明生成零初始化结构，替换节点、发布器类型、Source 工厂与析构。工厂只建立单模块状态，直接调用 snapshots。未运行 ROS、DDS、发布线程、真实计时等待、并发或进程集成。
- 模拟 move_base.cpp 第 2852、2995–2996 行的调用，注入 500 ms 和同一组超时判定参数，原因与辅助证据简化。诊断输出 DEGRADED、DEPENDENCY_TIMEOUT、MB/9，活动条件与完成历史并存。其他工作成功未清除此条件，带 planning_response 的成功复查关闭活动事件，输出序号单独递增。未验证真实局部规划结果缺失能否触发该分支。
- 以候选 OK 为前提，连续 2 秒且至少 4 份快照后显示 OK，相邻间隔超过 1.5 秒重计。独立注入 1 秒周期预算，恰好到期仍 OK，多 1 ns 出现 WORK_PROGRESS_STALE，快照序号增加而工作完成序号不变。首轮先启用周期预算再补工作完成时，既有完成间隔已超预算，finish 会重置恢复窗口，故边界测试改为先补完成再启用周期预算。
- 进一步检查阶段推进不会重置整次预算、条件去重与替换、历史超过 256 条和阶段缓存超过 16 项后的 UNKNOWN、非法预算、异常继续传播。以上结果只验证诊断状态机，未判定车辆到达、控制成功或上游行为。
