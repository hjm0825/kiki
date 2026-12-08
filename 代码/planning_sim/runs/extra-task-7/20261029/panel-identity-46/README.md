# ET7 检查点46：实际Panel身份负向与恢复（预声明）

所属工程planning_sim，来源分支fearture，代码版本为96f17bb加检查点45获批地图引用修复。当前状态PREDECLARED_NOT_RUN，完整ET7仍OPEN。前序证据[45](../readiness-45/README.md)；本批不改生产算法、安全门、阈值或UI判定。

拟以唯一A空闲会话和真实安装Panel完成：缺少权威锚时不核验；正确锚新开Panel核验11源；短时暂停真实supervisor导致声明过期、恢复后新鲜声明恢复；暂停真实tracker导致其源过期并恢复；复制同一新鲜tracker声明但使用另一真实GID触发冲突，移除冲突源后仅原GID稳定恢复；将45旧session的11源原载荷从新测试GID重放，不能覆盖当前新session。只操作经过boot/PID/start_ticks/入口/祖先链验证的自有pidfd；SIGSTOP后无论成功失败都在finally向同pidfd SIGCONT，原正常stop入口负责会话退出。无任务、无motion、空对象、实际全制动、控制禁止为注入前提，不创建控制发布者。

同原GID的重复/乱序边界不通过另一个GID冒充；按原要求及批准测试分层核对生产消费者对象测试与真实DDS链路组合，未核定部分继续标待验证。每项必须明确实际方法/真实DDS/真实进程/Panel的证据层。

计划会话总时长不超过10分钟；单独原始采集上限256MiB，Panel每次90秒，按需新实例不续写旧结果。报告、脚本与轻量结果随工程；原始DDS/UI/运行日志至少保留至ET7验收、回退和争议关闭，2026-11-29复查。唯一原始负向失败保留，不因后续成功覆盖。无本次归档/删除；运行日志需在生成时登记工程根相对路径，历史绝对路径只作出处。

独立需求核对：原I02/I04/I05/T7-10/12未要求每字段均实际DDS且同原GID；31已批准代表性真实插件缺失/冲突/过期声明＋复用纯协议边界。因此新增生产ModuleDiagnosticObserver对象13边界（声明6、源7）使用正确当前GID，证明坏消息不覆盖/不续期、到期后仅合法更新恢复；代表性的实际DDS→Panel另测。缺anchor与缺声明区分：暂停supervisor时再晚开Panel，旧保留声明不能核验，恢复新鲜声明后恢复。46不单独关闭T7-10，真实失败回滚与旧请求隔离另核。

运行批次01已启动：launcher-01.json记录进程身份；startup-01.log为入口日志。生成的真实运行目录将在runtime-evidence-bindings.json登记。新增同GID对象测试已通过（observer-boundaries.gtest.xml），待真实DDS/Panel采集及独立审计。

首轮live-01为FAILED_OR_PARTIAL：前12个真实Panel检查完成并全部恢复，旧session消息重建时set_message_fields会原地替换嵌套issues，导致原字典比较断言失败。原证据保留；v2仅使用深拷贝输入并增加异常回溯，不修改业务载荷或判据；live-02重新完整执行。

## 实际结果（2026-10-29）

live-02完成13个真实安装Panel状态检查，24.750秒、5,164,036字节、零采集错误。audit-panel-identities.json逐源检查7个恢复/当前检查点×11源，真实权威日志对11条旧session原载荷全部拒绝，同时11个当前源继续被接纳；所有实际AppliedControl保持禁止和全制动。两项真实暂停均已恢复，3个探针Panel正常退出。源码冻结852文件无变化；正常stop返回0，入口返回130，exit-audit.json记录已登记进程均退出且注册为空。首轮live-01仍为部分失败，未冒充完整通过。

可采信结论：同GID对象层13边界＋真实DDS/Panel代表性缺锚、缺新鲜声明、过期、双权威端点、源失联、错误GID冲突、原源恢复、跨session旧11载荷隔离。机器审计PASS_REPRESENTATIVE_PANEL_IDENTITY_ONLY；独立审查review-panel-46.json已完成限定PASS。不证明任意历史字节仍从原GID延迟发出，不关闭真实失败操作人工重试/旧业务请求隔离、动态与道路组合、历史27/35/36、最终长稳及现场视觉。
