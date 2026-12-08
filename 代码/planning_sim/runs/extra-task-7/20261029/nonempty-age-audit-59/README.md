# ET7 检查点59：已有真实非空任务的输入年龄证据收束

所属planning_sim，fearture；本轮不启动仿真、不改生产/业务数据。检查56真实10m到点任务已留存的authority journal、任务rosbag及manifest，独立复算42批准的输入年龄门并核LP实际非空规划分支/decider非空路径与实际消息。58诊断未捕获慢帧，57当前时序失败仍开放；本批不是最终版本长稳或性能修复。

目标：核实际消费者完成证据（独立call_token去重），模拟clock有效性、header整型年龄250ms/未来100ms门、LP planning_input/decider_output及decider planning_result三路；核对应原消息header/compute元数据、真实非空路径与原任务身份。未记录的每次回调/测量内部年龄、无唯一request ID的消息精确配对、clock暂停的墙钟新鲜度不外推。若资料或身份不够，明确缺口而不补造。

输入均以当前root相对定位：log/startup-20261029-135157，任务s8-1-1793253155069-11；56 evidence-manifest既有文件SHA先核，新增rosbag/journal本次登记指纹。历史56source-after-tests对应本批相关C++观测实现，源码/已编译版本边界单列，旧实测不能替代后续新版本冻结门。

小型报告、脚本和输入定位随工程；原始bag/journal留56既有session不复制或改写，本次仅外部引用。保留条件同56，2026-11-29复查，未决性能/验收/回退争议结束前保留；不搬移、归档、删除或提交。缺口核对完后合并权威验收矩阵，避免重复运行已有有限成功分支。

## 审计结果：部分证据成立，录包启动覆盖存在缺口

独立原始复算见[review-final.json](review-final.json)，主审[input-age-audit.json](input-age-audit.json)保留FAIL_OR_GAP。约22.512秒观测任务窗口内，三路各45个实际完成缓存条目，按身份/phase/call_token去重且调用起止均在窗口；全部135项按整数纳秒重算年龄0～50,000,001ns，符合原250ms/未来100ms门。45次LP经过原非空global_plan分支、45次decider GENERAL_ROUTE有必要非空route，原bag419条非空PlanningResult与209条非空trajectory存在。这不外推全回调、绕障handler或最终版本。

**最早9个已观测消费条目（每路3个）的原始消息未出现在task bag。** bag首消息模拟时间24.422740149秒，TASK_ACCEPTED为22.872740126秒，差1.550000023秒；9个未匹配header均更早。原manifest.complete=true、进程exit0与queue drop0不证明此前已订阅/已录消息；原S8 aggregate=false仍保留，其原混合场景原因也不因此被改写。详见[startup-gap-analysis.json](startup-gap-analysis.json)。9是可证明的采样缺口，不是丢失消息总数。

根因链已有源码/原日志依据：scene发布TASK_ACCEPTED后立即send_goal_async；recorder收到context才创建任务档案并Popen rosbag，未等订阅就绪就发布recording=true；原日志显示rosbag另等待/clock约1秒后才订阅。这解释本次启动前缀缺口，不能用截去前缀、事后补造payload或外部探针补偿被验收版本。

当前相关C++四文件与56源冻结一致；没有本批核实的历史ELF指纹，所以只声明原实际消费者字段与消息的有限复算，不声称新版本/安装完整等价。PlanningResult消费观测未保存其header frame，候选只核stamp/stage/compute_seq/path_count；compute_seq不是规划请求ID；即使本次每个可配候选唯一，也不声称唯一因果配对。原数据、原全部窗口和失败结论未改。

下一步60：形成“原任务action开始前等待当前录包实际就绪”的最小协议/生命周期修复提案并取得确认。57同步RPC时序FAIL仍开放；58无重现不算修复。未进入最终冻结长稳或现场验收。

2026-10-29用户最新要求“这一阶段做完就先暂停”：58只读线程基线与59原始输入/录包覆盖审计完成并已独立复核，收尾后暂停。849生产源及原56输入校验保持；57时序FAIL、59录包起始1.55秒/9已观测消息缺口仍OPEN。60只有具体提案，未获实施确认、未改生产；未启动新道路用例或最终长稳。恢复后先读59 checkpoint与60提案，不重复同恢复短跑，也不将本阶段结束写成ET7验收通过。

[暂停前宿主核验](pause-host-check.json)：本次probe/observer/sampler均已退出0，正常stop0/launcher130，自有PID无残留、会话注册为空。[关键证据清单](evidence-manifest.json)登记本批输出与原始输入引用。
