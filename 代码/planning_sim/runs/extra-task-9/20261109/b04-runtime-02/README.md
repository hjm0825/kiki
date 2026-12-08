# ET9 D4-R03：道路收窄场景与一次原生任务

2026-11-09，planning_sim，ET9-B04-RUNTIME-20261109-02。用户明确回复“批准 D4-R03 实施与验证”，本轮准备失败：采集请求用错schema1道路身份，被STALE_ROAD_BUNDLE正确拒绝；未Apply/保存场景/执行任务。B01已实际LoadScene恢复并正常停机。[权威方案与确认](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。

复用D4-R02修复后冻结388项源码/安装/输入，不修改生产/算法/地图源或B01/B02/B03场景；新增独立采集和原SaveScene产生的B04场景。原D4失败及R02结果保留，原平地包本次导入前副本在before-import/，初始B01指针在active-map-before.json。只跑一次60米自然任务，最多180秒；整车总900秒，主阶段含停机650秒、恢复250秒；10GiB原始/512MiB观察。失败停止、不调整输入/重试，独立零任务恢复分支仍执行安全收尾。

小型脚本/清单/报告、实际保存场景及必要内容身份地图资源随有效工程；原始事件/服务响应/启动会话/任务录包仅引用，恢复副本保留至缺陷/争议/回退需求结束后审查，不自动清理/归档。不整批git add，无提交推送。

## 本轮失败与恢复复盘

[身份错误复核](identity-failure-review.json)：GetRoadConfiguration已返回epoch=3及完整c946ed9f…道路身份，采集脚本却沿用了SimStatus.bundle_id空字符串作为Preview.expected_bundle_id。生产_require_road_base按active.identity正确拒绝；现有RViz road_editor本来就使用同次GetRoadConfiguration的epoch/bundle_id。这是我在新采集中沿用旧字段的错误，不是地图子模块或窄道算法失败；未绕过拒绝或改生产。

原入口B01加载与B04平地ImportMap各成功一次，预览被拒绝后按约定停止，不重试；ApplyRoadConfiguration/SaveScene/StartTask均未调用，B04仍无scene.json。主阶段62.158秒。独立恢复阶段55.828秒，原B01完整包选择、实际LoadScene、位置/航向误差0、物理停稳与正常退出均通过；合计117.986秒，零任务/控制授权/油门。388项来源保持，两轮原stop均0、launcher中断130，端口/登记释放。原结果分别见[准备阶段](run-01/result.json)、[恢复阶段](recovery-01/result.json)，[逐消息/版本核验](verification.json)。

原始会话/观察流和before-import原平地图包继续保留，不删除、不改写失败。活动指针恢复B01资源身份，仅原生选择提交时间更新；图源和B01/B02/B03场景保持。无任务录包是因为任务未启动，不能冒称完成录制验收。窄道算法和真实场景交付仍未验证。

下一步D4-R04只纠正新采集中的道路请求身份来源，沿原几何/任务/恢复流程；因本批要求失败停止、不自动重试，另行明确确认后才新建采集与运行。不改本批失败脚本或生产代码。

收尾[入口与范围核对](final-review.json)完成；[R04请求取值离线核对](r04-proposal-review.json)只复核已捕获响应与原生身份门的对应，未发请求、未创建下一批采集或执行重试。
