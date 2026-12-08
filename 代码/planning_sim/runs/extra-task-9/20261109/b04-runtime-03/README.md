# ET9 D4-R04：道路身份采集修正与B04补验

2026-11-09，planning_sim，ET9-B04-RUNTIME-20261109-03。用户直接批准D4-R04补验；**真实道路/场景保存加载与60米自然行驶已通过，B04窄道功能未通过：move_base向LD转换输入时丢失逐点路宽变化。** B01已实际恢复并停机，未改生产或算法。[范围与确认](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。

生产/算法与D4-R02冻结388项保持，只在新采集中将Preview/Apply身份取自同次GetRoadConfiguration响应并核对一致性；旧R03失败脚本/日志不改。原60米宽窄宽道路、任务判据、一次任务/独立B01恢复保持。R03已用117.986秒，新主阶段500秒/恢复250秒，累计最多867.986秒<原900秒；10GiB原始/512MiB观察同样累计，见preceding-budget.json。

原地图包/指针先保留在before-import/与active-map-before.json；原始会话/录包/观察流仅引用，小型代码/清单/报告及实际保存的场景/必要地图资源随工程；恢复副本在缺陷/争议/回退需求结束后审查，不自动归档/删除，无提交推送。不创建占位场景、不自动重试。

## 实际实施与结果

新[主采集](probe-b04.py)/[独立恢复](restore-b01.py)只改变R03请求身份来源、前置一致性核对与累计预算，原R03失败保持。Preview/Apply实际均使用道路读取响应的epoch=3和c946ed9f…身份，成功生成并切换新道路包；原SetInitialPose/SetGoal/SaveScene/LoadScene保存并恢复了[真实B04场景](../../../../scenarios/ET9-B04/scene.json)。来源/差异/审查与命令见[collector-provenance.json](collector-provenance.json)、[collector-review.json](collector-review.json)、[run-commands.json](run-commands.json)。生产源码、算法及388项冻结来源保持，无新构建、提交、推送或自动重试。

| 验证链 | 本次事实与结论 |
| --- | --- |
| 物理道路 | 三段30/20/30米，实际OpenDRIVE物理宽19.5/4.5/19.5米，世界哈希与生成包一致；真实车辆支撑/停稳通过 |
| 地图服务与GP | 地图服务4节点/3边，边属性分别6/6、1/1、6/6车道，lane_width=1.5；GP进程1014009真实读取4/3路网，生成60米路径。原录包RoutePath为1条合并curve、1203点，逐点属性按401/401/401点保留18/3/18米 |
| 真实场景恢复 | 原SaveScene产生schema6文件，map/spec按scene_directory相对引用；同世界LoadScene恢复后后轴误差8.79e-7米，空对象/运动保持。需要预先选择保存的精确地图包，GUI未验证 |
| LD/LP窄道链 | 任务内715条地图边界均18米，路宽观察也始终18米；自车实际位于窄段20～40米时201条路宽仍18米。LD任务期740条观察中is_narrow均false，LP无非空窄道安全中心线或NARROW_STATE/FUSION/RESTORE证据。窄道识别/实际采纳/退出恢复未通过 |
| 车辆/录制 | 唯一任务s8-5-1794213960444-1、epoch5，71.890秒自然SUCCEEDED，后轴进度0～60.0107米，终点误差0.010756米；碰撞/drop/writer错误0。[录包](bag-review.json)49话题31,349消息、逐话题/总数与metadata一致，SQLite quick_check通过 |
| 收尾 | 主阶段154.487秒、独立恢复55.597秒；原B01包选择、实际LoadScene、后轴位置/航向误差0、物理停稳后退出。两次原stop均0、launcher中断130，登记空/三端口释放。与R03累计328.070秒、会话959,507,658字节/观察31,650,044字节，在原预算内 |

[最终逐消息复核](verification.json)区分原始COLLECTED_PENDING_CAUSAL_REVIEW和本批窄道失败结论，不改写采集结果或原任务的自然到点状态；[主结果](run-01/result.json)、[恢复结果](recovery-01/result.json)、[原始任务档案](../../../../log/startup-20261109-164443/tasks/s8-5-1794213960444-1/manifest.json)。独立LP path观察保存Header及有序位置/四元数，未保存逐pose Header，该投影范围见采集来源；原生录包/日志未人工改写。

## 已确认缺口：逐点路宽未传入LD

证据链见[原始RoutePath解码摘要](route-payload-review.json)和[输入转换因果复核](width-causal-review.json)。GP合并连续路径后，curve.limit仍为首段6/6/1.5，而curve.llanenum、rlanenum、lanewidth数组准确保留中段1/1/1.5。move_base.cpp的convert_to_road_width_msg与convert_to_map_element_msg在曲线limit非零时直接使用整曲线属性，只在为零时退回数组首点，因此本次总路宽与全程边界都固定为18米，未读取自车附近/沿程逐点变化。当前原生RViz路径与真实行驶成功不代表LD已收到收窄输入。

这属于已有生产输入转换缺口；没有证据判定LD在正确3米输入下也会失败，本轮不调整算法/入口/地图来补偿。后续应先针对move_base两处转换形成独立子模块修复方案、记录和确认，再重验本场景；未实施修复，不扩大到无关算法。B02/B03原失败、D3布局待决及B05未测保持。地图子模块的真实新图加载/服务/GP消费得到补充正向证据；平台错误回滚与GUI仍未覆盖，ET9未验收。

## 场景、资源与保留

场景使用包2b624f3f…；地图SHA bd51834f…、世界SHA 9d7021e1…；[完整身份/7个必要文件清单](scenario-resources.json)，7文件共19,383字节，随有效场景保留。地图源仍为既有route-source.json。场景实际保存/同世界加载/运行均验证，可复现本版输入缺口；不承诺逐帧一致，不声称算法通过。具体启动前置条件和操作见[场景说明](../../../../scenarios/ET9-B04/README.md)。当前活动地图已经恢复B01。

原始会话[任务启动日志](../../../../log/startup-20261109-164443/one-click-launch.log)及恢复会话由recovery-01/result.json定位；log/下录包、run-01/recovery-01事件/服务流、observer-ros/仅引用。读取录包时沙箱无法导入ROS文件，改用宿主只读SQLite/ROS反序列化，未启动额外节点/任务；不影响原始数据。before-import/、活动指针备份保留至相关失败/争议/回退需求结束后审查。无删除、迁移或整批Git暂存。[最终入口审查](final-review.json)。
