# ET9-GP-DIAG-20261116-01

所属planning_sim / ET9补充兼容修复。状态：已实施，本机amd64范围验证通过；现场ARM/系统安装待验证。

[修改前逐模块方案](../../../../docs/内环/阶段/E/ET9/全局规划诊断开关兼容修复.md#et9-gp-diag-20261116仿真故障快照边界修复修改前登记)。输入来源、修改点、恢复及数据保留边界均以该方案为准。现场触发资料见[外部报告](../../../../project_issues/rcs201-gp-build-20261116/README.md)。本目录路径以自身为基准；工程相对输入以四层上级工程根为基准。

## 执行检查点

已按计划修改GP两个源码文件和说明。OFF只去掉GlobalPlannerFault投影，logger发布在条件编译之外；业务故障路径和心跳代码原样保留。旧包原件未改，messages没有新增修改。

环境失败保留：两次沙箱内旧输入准备因/tmp源码写权限拒绝，留下/tmp/et9-old-communication-yhbjs0h2、/tmp/et9-old-communication-nsjuoi2j的少量空文件，未删除；需恢复复核结束后审查处置。正常权限审批后重建成功，成功输入的临时位置和原始文件SHA256见old-input-identity.json。第一次ON构建在source系统ROS时因_local_setup_util.py读取拒绝而失败，见on-build-01.log，未进入GP编译；审批后另用on-02保留失败原件。

独立make.sh构建：OFF/旧communication_msgs成功，ON/扩展消息成功。两模式各56个gtest用例通过；colcon汇总62含测试套件计数，不把62写成独立用例数。SDK及节点验证执行中，尚不记最终通过。

## 最终结果与复盘

[结构化结果](summary.json)、[源码身份](source-identity.json)、[源码差异](gp-change.patch)。GP仅两源码文件和tools/README.md改变，未提交；messages/planning_fault及其它模块源码未修改。无算法、消息格式、安装依赖策略或版本号变更。

- OFF：[结果](off-result-01.json)，[真实节点](off-node-01/result.json)，[单测](off-tests-01.log)，[构建](off-build-01.log)。旧communication_msgs没有GlobalPlannerFault头/生成类型，静态库无GlobalPlannerFault或et7_diagnostics符号，SDK包含完整route_planner.h编译成功。两个诊断话题发布器均0，旧心跳收到；故障日志每请求一次、周期不重复；故障后规划恢复及初始化失败日志通过。
- ON：[结果](on-result-02.json)，[真实节点](on-node-02/result.json)，[单测](on-tests-02.log)，[构建](on-build-02.log)。两个诊断话题发布器各1，故障码/状态序号/成功清除、规划/日志/心跳回归通过。两模式各56个gtest用例、25项真实节点检查，三子进程均正常退出0。
- 两模式产物都由实际make.sh生成，DEB无Depends/Pre-Depends且无安装检查脚本；源码回执逐项匹配当前GP文件。OFF旧communication_msgs的57个头/消息/共享库文件与原重建输入逐字节一致，未在验证外围补入扩展。两模式旧logger2.0.0的34个相关文件也保持一致。
- 自审：业务PlanFault处理/请求返回、心跳及logger发布未落入关闭分支；包含、成员、初始化/定时回调/析构完整关闭；ON保留原逻辑。范围内未发现新增行为问题。编译既有符号比较/可能未初始化等warning未在本批修复，不由本次通过声明其安全。系统安装、ARM现场及完整CARLA未验证；ET9其它已知算法失败保持。

### 重现入口及保留

[prepare-old.py](prepare-old.py)从已登记Git提交提取原ROS2输入至独立/tmp并生成仅用于验证的旧DEB；运行需要原仓库提交可用，不以暂存目录作为唯一身份。旧输入文件指纹见[identity](old-input-identity.json)。原件不归档，临时输入及失败空文件保留至本次复核结束后审查。

[build-gp.py](build-gp.py)核验[OFF输入](off-inputs.json)/[ON输入](on-inputs.json)的SHA256并调用生产make.sh；[verify-gp.py](verify-gp.py)解包真实DEB、跑单测、编译[SDK消费者](consumer/CMakeLists.txt)及[节点探针](probe_r1.py)。从工程根执行 `python3 runs/extra-task-9/20261116/gp-diagnostics-boundary-01/build-gp.py off <新trial>`，随后同一trial执行verify-gp.py；ON同理。不要复用已有trial，以免覆盖证据。首次输入准备也必须在新批次目录运行，现有输出拒绝覆盖；ROS访问受沙箱限制时走正常审批。

节点探针沿用R1输入和断言，唯一行为适配为OFF不导入不存在的扩展消息、改为断言无发布器；保留故障日志检查并增加失败请求空路径断言。ON继续检查真实快照状态及故障清除。它不向GP注入故障结果或替代规划。

轻量报告、脚本、JSON结果/输入身份、patch及必要小型日志随工程保留（尚未提交）。old-build/old-payload、off-01/on-02、runtime/consumer构建目录及失败on-01、DEB/源码制品属于本机可重建验证产物，当前保留以便复核，阶段交付及恢复需求结束后审查；不自动归档删除。__pycache__属可重建过程数据；原始节点/测试/构建日志不改写。实际体量见本批收尾记录，低于4GiB预算。

收尾自审见[review.json](review.json)：本批约168M；GP diff格式通过，公共messages及pending/messages工作树保持干净，必要文件引用核查结果见该记录。未归档、删除、提交或推送。

## 本地Git交付

用户授权提交，push由用户执行。[本批范围与提交结果](git-commit-record.md)。上文未提交为验证时点状态，最新以此记录为准。
