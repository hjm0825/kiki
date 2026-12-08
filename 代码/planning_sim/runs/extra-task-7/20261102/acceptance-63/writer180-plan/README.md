# writer180-01 预声明

沿公开obstype0移动前车场景，StartTask完成后完整180秒；首停仅记证，不提前取消。motion非RUNNING/error、scene fault、任务提前终态均失败并原样收尾，不重置挑窗口。正常期满后取消任务、停止删除自有前车、恢复原图并正常停机。一次完整观察；未复现不证明旧根因修复。独占会话，源码/安装/脚本冻结，1200秒/12GiB总界及另150秒停机。结果 ../writer180-01/；保留归属沿父README。

独立静态审查：[independent-plan-review.json](independent-plan-review.json)。已修正 MotionState.error 字段及停机前 launcher.pid 所有权核验；diff 保留于 independent-review-fixes.patch。仅 AST 检查，未启动测试。
