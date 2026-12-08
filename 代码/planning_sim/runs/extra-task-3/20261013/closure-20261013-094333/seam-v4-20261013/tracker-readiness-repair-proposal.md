# 切换后跟踪器就绪门修复建议（待确认）

## 已确认事实和证据边界

新版道路Apply在transition-apply-v4-2报告成功且world/bundle/epoch回读一致；随后transition-drive-v4-1在150秒超时。499个跟踪器快照中282次stale_state；received odom时间落后中位数约0.5秒、最大0.8秒，consumed与received stamp全部相同，未发生前帧回退。tick仍约20Hz。车辆反复制动，未跨缝。该失败保留，不能用重启后成功覆盖。

正常退出、DDS旧节点清空后，直接从同一正常入口加载同一v4 world，state-startup-v4-4中tracker输入同步，transition-drive-v4-2三次原生跨缝全部成功。独立receiver采样时段晚于失败，不证明DDS为唯一根因；输入滞后原因仍待同步复现。

源码中SceneManager._on_tracker在JSON解析/身份校验之前无条件刷新_tracker_wall；SimStatus.tracker_ready仅取心跳<1秒。协调器根据此ready判断应用提交，因此陈旧输入的活跃跟踪器仍可被当作就绪。

## 推荐修改范围

只修改仿真侧SceneManager的就绪计算及相应测试，不改消息结构、原生算法、输入输出、到点门或跟踪器fresh规则，不引入新状态所有者。tracker_ready要求：合法状态、当前scene_epoch、当前任务身份一致、几何就绪且无fault；心跳仍<1秒；状态sim_time与已消费/收到odom stamp均有限，与当前仿真clock一致，odom不在未来且年龄仍≤既有0.5秒。用状态中sim_time同时验证快照内部一致，不能只靠较早快照逃过当前clock。

StartTask入口复用同一健康判定，继续用已有PLATFORM_NOT_READY明确拒绝，避免状态显示未就绪却仍放行任务；不新增第二健康真相源。

无任务/无lease并不等于未就绪，但odom/geometry仍需健康；启动短暂不同步时不标ready，等待真实恢复；超过既有事务等待则拒绝/回滚，不靠固定重启延时或放宽门槛提交。此门只避免把陈旧跟踪器当ready，不承诺根治传输/调度延迟；延迟须在切换时同步留证，再按证据定位。

## 重验及完成定义

覆盖合法新鲜、陈旧、未来、非有限、错误epoch/任务、JSON异常、心跳超时和时钟停顿边界，且错误消息不得续健康心跳。回归安装态、真实切换后同步receiver/tracker/clock记录；候选world与消费者一致且控制输入健康才能提交。需要至少三轮切换后真实原生任务与接缝通行；持续陈旧必须不标ready、不得提交，保留负向及回滚制动证据。所有原失败、v4接缝三次成功和端帽4点失败分别保留。

## 用户决策

这会收紧公共SimStatus.tracker_ready和Apply提交门语义，按AGENTS.md第5节及PROJECT_CONTRACT公共接口/状态规则需确认；确认前不修改这一生产逻辑。推荐采用上述健康就绪门并同步复现滞后。

## 同步复现补充

同一启动会话完成桥接/急弯三次回归后，再应用非对称l104候选，切换前后timing-persistent-v4-1与切换后timing-fresh-v4-1在同一时窗记录。fresh receiver60秒收456条odom、约1189条clock；receiver年龄中位约0.45秒，tracker收到odom年龄中位约0.5秒、最大0.8秒，697次stale_state。asymmetric-reverse-drive-v4-1再次60秒超时；数据中tracker_ready仍持续true。传输/调度延迟确在同一时窗，仍未宣称DDS唯一根因。原Apply成功和后续任务失败分开留证，正常重启通行不覆盖本失败。

持续receiver在epoch2同时1830条odom均与clock同步，而新reader及tracker延迟，支持订阅读取路径差异；不是全部发布真值本身统一晚0.5秒。共享内存、重传、队列或调度仍需证据，不擅自修改DDS全局配置/安全阈值。

## 方案审查补充：墙钟停顿与即时撤销

健康门复用tracker自身现有fresh结果：stale_state、no_vehicle_geometry或任何fault均不健康；不能只比sim stamp，否则clock/odom同时停住而steady状态心跳持续会被误判。无任务也同样检查。当前epoch/任务的新不健康状态立即撤销ready，不能沿用仍在1秒内的旧健康状态；坏JSON/错误身份不刷新健康时间。新增测试覆盖clock不动+odom不动+tracker持续心跳、健康后即时故障、身份异常，原0.5秒sim/wall freshness不变。最终实现须按实际reason枚举核对，不以提案拼写替代源码事实。
