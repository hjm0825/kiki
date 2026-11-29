# 插件对话操作

从 tools/workbench.mjs cli 进入以下命令。先读取已绑定的正式账本。

- `state`：持仓、纪律、已采纳未完成决策、新闻覆盖及独立告警。
- `context <对话ID>`：该对话任务、报告及待确认预览。新对话先 state，再 search 找相关历史，不要求用户重述账本。
- `search <关键词>`：文档内容检索；按标的、日期、决策编号或关键词找证据。
- `run <任务ID>`：状态、角色产物、实际模型线程与用量指标。
- `trace <决策ID>`：事前建议/报告/挑战、采纳版本、成交与复核。

写入操作接收 UTF-8 JSON 文件路径，不把 JSON 拼入 shell 字符串。文件用工具直接写入；不得把真实凭据写入。所有投资业务确认原话必须来自用户的实际对话，开发授权和假设讨论不构成确认。

## 派工与续接

`start <文件>` 输入 `{message, conversationId, optimizationRequested:false}`。普通对话不需要先选择分类；总监模型决定任务依赖；正式研究必须研究员、策略师、独立风控三岗实际交付，日常问答和发现阶段按需派工。模型仅取得本地证据查询和公开资料工具，不取得写账本、确认或下单工具。运行返回 ID 后用 run 查询直到结束，不把启动成功当完成。

追问在当前对话直接回答并保留原任务；明确要求停止时 `cancel` 输入 `{id}`。异常恢复用 `resume` 输入 `{resumeId}`；已完成员工产物复用，失败节点重做。审计记录和直接告警可从 state/run 读取。只有用户明确要求优化团队，才在 start 中设置 `optimizationRequested:true`；故障和收尾不能暗中开启优化。

## 一次对话确认

用户贴图后，将用户提供的本地图片用 `upload <图片绝对路径>` 归档；返回 sourceId。随后 `extract <JSON文件>` 输入 `{kind:"positions"或"trades",sourceIds:[...],conversationId,message}`，用 run 查询结构化草案。识别不会写持仓，含糊数字或日期只核对对应缺项。已知的起点日期和已确认资料可以在对话里补齐，不能把上传日当成交日。

1. 用 `prepare` 输入 `{kind,input,context:{conversationId,messageId,summary}}`。summary 必须清楚展示实际变更、数量、日期、来源、重要不确定性。返回完整预览与 digest；此时未入账。
2. 在对话向用户展示该预览。等待用户明确确认；不能代填“同意”。
3. 用 `confirm` 输入 `{proposalId,confirmation:{digest,conversationId,messageId,userText}}`，确认消息须与提案消息不同，userText 保留真实原话。相同确认重放只返回原回执。
4. 将回执告诉用户，刷新 state 即同步看板。业务版本变化或预览过期，重新核对；行情刷新不使无关账务预览失效。

支持的 kind：

- `positions`：`input.rows` 为核对后的同一日期起点。金额单位元、份额单位份；未知历史成本用 null，sourceIds 关联截图。
- `trades`：`input.rows` 包含 positionId、type（buy/sell/dividend/reinvest）、status（submitted/confirmed/cancelled）、amount、fee、shares、date、confirmationDate、orderRef、fillRef、sourceIds；关联采纳决策时带 decisionId。申请与真实成交分开；部分成交以 fillRef 区分。
- `conversion`：同一确认提交不同持仓的已确认卖出与买入两腿，不猜换入份额或费用。
- `new_position_trade`：`input.position` 为新产品身份，`input.trade` 为第一笔已确认买入。创建零起点和该成交同一事务完成，不拿已持有资产冒充新买入。
- `decision_adopt`：recommendationId、positionId（或尚未持有的 instrument）、action、unit（amount/shares）、quantity、executionCondition、rationale、uncertainty、nodes。节点包括 date/price/event，需明确具体验证条件。
- `decision_update`：id、status、reason、可选 followUpDate/replacement。延期、取消和改数量/日期仍须用户确认。不能无凭证标 completed。
- `discipline`：完整 plan、policy、reason、evidenceIds 一起核对；现有计划参数由 planning.mjs 校验，数值阈值由 discipline-review.mjs 校验，展示卡由同版本参数生成，不单独改卡片文字伪装规则变更。

## 证据、新闻与建议

`archive` 输入 `{kind,entity,body}` 保存不可变版本，用于真实原件摘要、报告、用户意见或修正缘由。不得把模拟测试混入正式知识库。角色研究工具自动保留原件及工具结果。

`recommendation` 保存结论、uncertainty、evidenceIds。重要建议必须提供 reportId 和对应独立 challengeId；原作者不能独自审核。建议不产生待执行卡。未采纳和原因留文档，不进入待办。

`news` 输入事件身份、事实、评论、传导、日期、相关等级和带归档 evidenceId 的来源/上游；同一事件更新评论版本。`news-coverage` 单独记录采集成功、部分或失败，不能因无新条目宣称没有新闻。日常检查还需明确复核全部未完成决策，包括未到期和剩余量；未知结论不得标已通过。

## 查仓与复核

日常查仓读取 progress <运行编号> <游标>。首份净值和纪律边界送达用户后才调用 price-delivered。继续跟进正式行动及本次已触发的核查。正式报告通过 report <运行或报告编号> 读取。
备份和恢复命令见插件 README。