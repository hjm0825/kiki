# ET7-63端点独立原始审计

所属planning_sim，输入为63/endpoint-01及原始log/startup-20261102-104912，路径基准工程根。当前10m和150m各一次自然SUCCEEDED，原aggregate通过；原bag完整解码、tracker精确消费stamp/原到点几何、实际控制和源租约、独立CSV重算有限通过。权威结论为independent-final-review.json，逐项结果raw-audit-02.json、archive-frame-audit.json。

执行：工程根加载ROS与本工程安装环境，`timeout 300 venv/bin/python runs/extra-task-7/20261102/acceptance-63/endpoint-analysis/audit-endpoints.py --run runs/extra-task-7/20261102/acceptance-63/endpoint-01 --output <本目录新结果名>`，输出独占创建。第一轮沙箱读取系统ROS被拒绝，raw-audit-01.log保留；第二轮正常权限只读执行完成，raw-audit-02.log保留，不初始化ROS节点或控制会话。near-budget优化候选audit-endpoints-targeted.py仅AST检查、未执行，不算验证证据。

原27失败、60混合原生/平台租约失败仍保留，不宣称根因修复。当前通过仅对应本次版本/两个场景；不将主动取消当到点，不将稀疏源快照当完整回调轨迹。全过程未改生产或probe，未重跑仿真。小型报告和脚本随工程保留，大原始bag/JSONL沿63本机策略保留，2026-11-30复查，未删除/迁移/提交。
