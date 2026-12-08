# ET9 M3：地图服务与GP实际消费

2026-11-09，planning_sim，ET9-RMS-RUNTIME-20261109-01。用户直接批准M3实施与整车验证；已完成一次现有B01自然任务，地图加载、真实服务、GP消费与整车到点在本批范围内通过。[权威范围与确认](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。ET9整体未验收。

固定地图子模块41d39299，父库9d3d3017及已记录未提交差异、M2暂存gitlink组合。只读复用现有B01场景，不改算法、场景JSON、活动地图或生产配置。新增probe-rms-runtime.py采集；一次自然任务，原LoadScene/StartTask/必要CancelTask与原start/stop入口，不直接控制自车或tick世界。

整车总15分钟、任务观察180秒、原始资料10GiB、观察512MiB；观察阶段最多600秒，余量保留原安全收尾。失败保留并停止，不自动重试。小型脚本、输入/版本清单、命令、结果及复核摘要随工程；events.jsonl、ROS日志及log/startup中的原始任务录包仅引用，保留至本批结论/相关ET9争议与回退需求结束后审查，不自动清理或外迁。场景原件与旧失败保持。当前不覆盖平台跨图切换、独立远端取回、GUI或B02～B05算法能力。

## 实施与结果

新增[独立采集脚本](probe-rms-runtime.py)，沿原启动/停止和LoadScene/StartTask入口执行；原脚本未覆盖。来源、授权及命令见[runtime-source.json](runtime-source.json)、[collector-provenance.json](collector-provenance.json)、[collector-review.json](collector-review.json)、[run-command.json](run-command.json)。实际一次LoadScene、一次StartTask，无CancelTask、SaveScene、设置位姿/目标或切图请求。复用[B01场景](../../../../scenarios/ET9-B01/scene.json)，恢复位置误差0。

- 地图实际进程977564运行M2构建的二进制，SHA256 `01fc1f52b10056cc10e7cc725d04f50666649dd624108ca3cfb583d5a3d6c5a4`；活动地图SHA256 `e39b805675fb7c0e352c24fa2b59a6b9e5a1fa8ceb3e5813437497b9939920bc`。真实/callroutemap返回231节点、212边、85区域；GP进程977566在任务规划时记录相同路网规模，生成40米路径，原生路径时间位于本次任务内。服务响应原件见[请求流](run-01/requests.jsonl)，GP原始日志见[会话日志](../../../../log/startup-20261109-160003/glog/route_planner_node_977566_1794211238482.log)。
- 任务 `s8-2-1794211258572-1`、epoch=2，自然SUCCEEDED，任务52.684秒；终点位置误差0.018154米、航向误差0.002069弧度、速度约8.66e-8米/秒。524条有效KEEP按序号与源轨迹时间戳对应LP实际消费；碰撞、记录丢弃、writer错误均0。原始结果保持COLLECTED_PENDING_CAUSAL_REVIEW，不事后改写；独立结论另记[verification.json](verification.json)。
- [实际录包复核](bag-review.json)：SQLite quick_check=ok，49个话题共22,803条消息，逐话题/总数与metadata一致，保存文件大小及SHA256。任务档案见[原始档案](../../../../log/startup-20261109-160003/tasks/s8-2-1794211258572-1/manifest.json)。录制ready前曾有节点尚未出现的观察错误，最终ready在任务接受之前，原10秒期限未改变，不将历史观察字段误称最终录制失败。
- 整轮112.843秒，会话629,810,540字节、观察26,317,946字节，均在批准预算内。原stop返回0；launcher接收中断返回130，进程登记空、2000/2001/2002端口释放。388项冻结文件保持；未新增生产修改、Git提交或推送。

## 有界异常核查与适用限制

一条控制拒绝为任务首帧sim_time=59.305759090、source_sequence=0、control_not_allowed，发生在CONTROLLER_ACTIVE=59.355759091之前；实际零油门全刹车，后续运动及到点正常。GP两条dis1/dis2的ERROR级输出来自route_planner.cpp的无条件距离打印，最近边距离0，未满足真正两距离同时超限的故障条件；同一次请求随后plan over。未修改日志等级、控制门或验收判据，原始记录均保留。

新组合加载/服务/GP/B01范围内未发现新增功能故障，不外推跨图切换、错误恢复、GUI或其他工况。地图已在ws作为第七子模块接入；父库转换仍仅暂存，独立远端取回因先前TLS失败待验，不能称已发布可独立恢复的七模块父库版本。B02/B03失败、D3-S02布局待决、B04出生点准备缺口及B05未测保持。下一步应针对B04准备根因与平台跨图验证另列具体方案，生产或测试代码扩展须再按已约定范围确认。

资料分类继续沿本批生成时约定：小型脚本/结果/复核摘要随工程保留；run-01原始请求/事件流、启动日志及任务录包保留供相关结论与争议复核，仅外部引用、不新增Git跟踪。当前无迁移、清理或删除；来源清单绑定的地图/场景为活动资产。最终入口与Git边界核对见[final-review.json](final-review.json)。
