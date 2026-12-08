# tracker里程计投递受控修复试验建议（待确认）

## 目标与证据

健康就绪门已按用户批准实现。正式功能版三轮切换后行驶仅2/3通过，第三轮StartTask明确PLATFORM_NOT_READY，无lease/任务执行；diag2独立复现系列第一轮也在应用后同样拒绝。不得将重启后成功或其他读者新鲜视为已修复。

真实tracker入口收到的odom相对于该节点sim时钟，diag2失败期中位滞后约0.45s；20Hz tick中位间隔约0.05s，诊断前计算中位约0.54ms，稀疏记录的诊断日志写入最大不足2ms。独立RELIABLE与BEST_EFFORT读者此前均可读到新鲜输入，因此尚不能把RELIABLE或DDS当作已证实唯一根因。具体数据：tracker-diagnostic-failed-cycle-summary-2.json、tracker-diagnostic-failed-cycle-2.jsonl及timing-diagnostic-2/samples.jsonl；原功能版失败为final-cycle-3-drive/result.json。

## 推荐试验与修改面

仅将现有TrackerNode对/chassis/odom的订阅，从整数depth=1默认RELIABLE，改为明确QoSProfile(depth=1, reliability=BEST_EFFORT)，保持默认VOLATILE/KEEP_LAST。这是新的生产接收版本，不在测试脚本中代偿输入，不丢弃/修改已交给回调的消息，不新增进程、状态所有者、服务或依赖。

高频里程计控制依赖最新有效状态，允许投递丢包；若没有及时新状态，仍按原0.5秒sim/wall双时钟条件陈旧制动、撤销公开ready、拒绝StartTask、不提交Apply并按原事务等待/回滚。发布者QoS、原生规划消费者、/clock、轨迹、状态、lease、feedback、到点距离0.15m/方向8°/停稳1秒、道路公式/原图/生成器均不改。日志版保留以同步观测实际消费者；只做一个投递变量的受控对照。

## 方案比较与风险

保持当前RELIABLE继续诊断不会改变行为，但当前已复现应用后不能稳定开始任务；修改DDS全局参数、线程/执行器或加入排空循环会扩大修改面并引入新的并发/输入跳过语义。推荐先做仅一个订阅策略的有界试验。BEST_EFFORT不保证每条odom可靠到达，丢包由现有freshness门检测并制动；不能预先承诺该试验会修复当前延迟。失败时保留所有证据并回退该单项QoS差异，不归为通过。

## 验证及版本归属

1. 保存源/安装hash与恢复patch；完整源与安装态347项回归及实际隔离Node冻结clock/odom、StartTask拒绝/恢复（无世界）。
2. 在正常会话中同步记录实际tracker入口/消费时间、独立truth/clock、公开ready、实际制动；不改变publisher或原native节点。
3. 新接收版本独立执行三轮正式Apply后原生跨缝行驶；每轮首个正式StartTask必须按原门接受并真实完成，验证GP→move_base→LP宽度、四轮/车身支撑、原始碰撞和到点。任何拒绝、陈旧导致失败、超时原样保留，不重复挑选成功代替该轮。handover严格限定为Apply尚未终结阶段；Apply SUCCEEDED后首个StartTask被拒绝或输入陈旧即该轮失败，不事后归为startup。任一轮失败即整个三轮系列FAILED，可停止但不自动重试。
4. 隔离Node以真实QoS发布受控缺帧/间歇输入及大于0.5秒缺口，验证原freshness的制动、ready/StartTask拒绝、缺口不能累计到点/取消停稳证明；恢复不得重开已关闭的lease。独立验证当前task取消、故障及晚到action结果，确认取消反馈/FAILED不被成功覆盖。此合成输入测试不归为CARLA物理验收。
5. 新接收版本复核真实输入短暂停止时ready撤销、StartTask/Apply拒绝、活动world/epoch不变及恢复；复核窄路物理启动失败的原180秒真实回滚及旧epoch/候选拒绝，恢复world+bundle+epoch+实际制动+健康均回读。observer可等待410秒，不改生产超时。
6. 回读恢复双流212条默认1/1/1.5配置和真实世界/空闲制动；原地图b170车身越界、双流l183端帽缺面、现场UI仍各自保留为ET3未完成，投递试验不能关闭这些项。

## 确认点

按AGENTS.md第5节及项目契约第7节，QoS改变属于公共输入投递/兼容性语义。请求批准仅上述单订阅受控修复试验及独立重验；未经确认不修改该QoS。接受试验不等于接受验收放宽或认定根因。

独立review已核对单变量、失包/长缺口/取消/故障/晚到结果及handover边界；待用户确认。tracker-input-delivery-trial.patch为按当前diag2源生成的合法统一差异，仅供review，尚未应用。
