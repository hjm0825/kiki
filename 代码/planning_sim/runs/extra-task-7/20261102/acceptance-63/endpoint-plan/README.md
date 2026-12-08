# 端点复验预声明（待主审、未运行）

父任务63的有界补证：本目录只准备脚本，不操作当前运行。`probe-endpoints.py`由公开服务探针60及62原接口模式整理，独占启动本工程A；拒绝已有注册或2000端口服务，正常launcher为唯一停机所有者。

顺序请求原初始位姿前方10m和150m两个真实目标，不修改速度、输入、轨迹、控制或安全门。10m观察180秒、150m观察240秒，自然终态优先；未终态记录`NO_TERMINAL_WITHIN_DECLARED_LIMIT`，之后才公开取消归档，不把取消记到点成功。每项结束需原平台停稳、禁控、关档、可编辑且无fault才能继续；故障不由探针复位掩盖。若第一项真实失败令平台保持FAULT，第二项明确未运行，需父任务据已知恢复流程另行决定。

总观察上限900秒、10GiB，旁路精简事件512MiB，正常停止另150秒。完整算法消息留原生产bag；旁路仅摘录轨迹点数/速度范围/目标及原里程计、控制、任务、状态，不能代替完整bag因果审计。所有输出独占创建，原manifest/metrics只读；过程失败及容量失败保留。

运行（须当前组合结束及主审确认）：工程根加载`/opt/ros/humble/setup.bash`与`ws/install/setup.bash`，`ROS_DOMAIN_ID=173 ROS_LOCALHOST_ONLY=1 venv/bin/python runs/extra-task-7/20261102/acceptance-63/endpoint-plan/probe-endpoints.py --output runs/extra-task-7/20261102/acceptance-63/endpoint-01`。预计启动约1分钟、观察至7分钟，最多15分钟加停机。退出0仅表示采集完成待审，不能证明两个到点均通过。验收取原Action/TaskContext终态、原档案判据以及算法→tracker→实际控制原始链。

所有路径相对工程根；输出受63保留策略约束，2026-11-30复查，不自动删除。当前只做AST语法检查，未导入ROS、未启动进程或测试。
