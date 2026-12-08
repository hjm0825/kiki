# ET9 D1：B01无障碍整车与场景交付

## 当前结论（2026-11-06，D1完成于服务/整车范围）

D1-R01获批后，两文件资源接线修复完成，adapter活动重建2.470秒、25文件522项安装态回归通过。真实保存/恢复的ET9-B01不再引用旧工程规格；自然到达与一次取消保护均通过。RViz进程启动过，但GUI操作/视觉未验证；ET9其余B02～B05及第七地图gitlink尚未完成。

| 验证项 | 实际证据与结果 |
| --- | --- |
| 原因复现与修复 | 原launch新增回归2项因缺project_root失败；补scene的project_root/vehicle_spec_path后2项通过，覆盖换目录且原位置可用/不可用。首次pytest缺临时父目录的2个setup错误也保留；生产只改launch4行及既有接线测试，见[r01-source-change.diff](r01-source-change.diff) |
| 自然B01 | [原始结果](run-03/result.json)保留collector误判。原生任务SUCCEEDED，执行52.055秒，终点误差0.02924m，已停稳且控制撤销；518条LD KEEP/轨迹/LP标记关联，原生RX和ALLOW各52条采样吻合，见[因果审核](natural-causal-review.json) |
| 采集误判 | LP实际执行门为ALLOW_ORIGINAL_PLANNING，采集器误期待NORMAL；错误结果未改写。按原生源码和既有原始消息另审，非放宽算法判据。原自然工况没有重跑；旧脚本保存于before/d1-r01/probe-b01-run-03.py |
| 一次取消 | [原始结果](run-04/result.json)、[审核](cancel-review.json)：任务进入VEHICLE_MOVING后公开取消一次，原生CANCELED、control_allowed=false、真实停稳。任务控制期间水平最大速度0.9105m/s，取消前仅起步约0.025m；属于起步后取消，未覆盖高速或长时取消 |
| 录制与碰撞 | 两次任务collision=0、drop=0、writer_error为空，manifest完整且rosbag正常退出。自然录包22685条、取消2064条，实际SQLite quick_check和逐话题计数均与metadata一致；[自然录包审核](natural-bag-review.json)、[取消录包审核](cancel-review.json) |
| 场景交付 | [ET9-B01说明](../../../../scenarios/ET9-B01/README.md)、[scene.json](../../../../scenarios/ET9-B01/scene.json)；经真实SaveScene、LoadScene及StartTask验证，恢复起点误差0。地图/规格运行资源均解析到本工程，旧错误场景原件保留于before/d1-r01/scene-failed.json |
| 范围与退出 | [最终核验](verification-final.json)：总构建99.630秒、四次会话总244.143秒，原始会话688219747字节、观察9081202字节，均在原预算内；只有一次自然任务和一次取消任务。会话登记为空、三端口释放、运行期冻结来源未变，无提交推送/算法修改/MPC-main操作 |

复现：按场景说明从原启动入口加载当前scene.json后开始；无需collector或手工摆放。当前probe-b01.py是取消续测版；自然轮精确版本在before/d1-r01/，各轮命令和源码manifest保留，不把当前脚本当作四轮共同版本。

当前保留边界：小型场景/说明、补丁、来源/恢复指纹、测试XML、审核报告随工程保留；约656MiB原始会话（含两录包）及逐消息观察留原位，待ET9阶段结论确认且无争议后审查是否归档，不自动搬移/删除。旧失败、错误场景和采集误判保持可追溯。以下为原检查点历史，不代表当前仍待批准。

2026-11-06，planning_sim，ET9-B01-RUNTIME-20261106-01。用户明确批准三包活动安装、采集程序/真实场景及有界整车运行。当前部分完成：活动三包构建成功、实际场景已保存；恢复未通过，B01与取消均未开始，等待D1-R01场景资源绑定修复授权。[D1批准方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。父库9d3d3017、LD935f131f及A/B/C1/C2/C3已记录未提交差异；不改算法、不注入决策/控制、不处理MPC-main、不提交推送。

构建5分钟；整车总15分钟、原始资料10GiB、轻量观察512MiB；最多一次自然到点，成功后一次取消回归，失败停止并保留，不自动重跑。启动器拥有唯一会话/停止控制，发现其它占用不复用或修改其世界。原始会话日志按启动器位置引用，批次保存身份/指纹、命令与结果，场景实际保存后才收录。

新采集程序与小型scene定义/报告/必要证据随工程保留，原始录包沿会话目录仅引用待审；生成的build/install可重建，结果确认及回退需求结束后审查。无自动删除/迁移或Git操作。

## 实际结果与停止原因

- 活动三包构建97.160秒成功（[命令](build-command.txt)、[日志](build-01.log)、[结果](build-result.json)）；LD一条未使用函数警告，无构建失败。活动Python实际解析到本工程源码，LD/Panel安装指纹见[installation.json](installation.json)。
- [run-01](run-01/result.json)：36.696秒，原入口启动/就绪、读取实际消费参数成功；新CARLA客户端首次角色查询为空，采集断言退出，无场景写入/StartTask。原程序保存在[before/probe-b01-run-01.py](before/probe-b01-run-01.py)。
- [run-02](run-02/result.json)：33.235秒，同一D1授权内修正只读快照等待；记录四次frame=0/空actors后出现frame=12420、Tesla actor25与原角色planning_sim_ego，支持首轮属于采集客户端初始快照未同步的判断；角色配置正确，未出现原生算法任务失败。
- 第二轮已实测长4.791779518m、宽2.163450003m，与已批准MB六位小数配置一致；三个消费开关实际为true，LD预测dt=0.1/horizon=10，活动地图身份及l_53左右6×1.5m符合方案。通过SetInitialPose、SetGoal、SaveScene得到真实[场景](../../../../scenarios/ET9-B01/scene.json)，没有手工编辑输入。
- 随即LoadScene被`VEHICLE_NOT_STOPPED`拒绝：首次EDITABLE状态至请求不到1秒；supervisor原门要求从状态观察持续低于0.05m/s满1秒。采集程序遗漏等待原稳定窗口；拒绝正确，不修改安全门。没有StartTask，B01及取消为**未测**，不是算法FAIL或PASS。
- 保存文件暴露实际接入缺口：vehicle.spec_path为`../../../planning_sim/ws/src/carla_sim_adapter/config/vehicle_spec.yaml`，解析到旧工程。`s7_infrastructure.launch.py`只给recorder传project_root/vehicle_spec_path，未给scene传；scene声明默认root固定旧路径，保存直接使用该参数。C3相对化保留了错误的参数目标，不能仅凭变成相对路径认为可迁移。此项阻塞场景可复现交付。

运行合计69.931秒，两个会话均由原stop入口正常退出（launcher受SIGINT返回130、stop返回0）；登记为空、2000/2001/2002端口释放，381项本轮冻结源码/配置/资源指纹一致。无任务录包，因为任务未开始；不能用进程就绪或话题数代替真实链通过。完整范围见[verification.json](verification.json)。RViz进程已启动/退出，但无GUI操作和视觉验收证据。

## 输入、原始证据与恢复

[首次源码清单](runtime-source.json)、[第二次清单](runtime-source-02.json)、[采集程序](probe-b01.py)、[命令1](run-command.json)、[命令2](run-command-02.json)。两个run目录保存原始events/requests、进度、launcher/stop日志和结果；requests含实际地图响应，报告不嵌整份地图。C3输入保持已验证版本。

原会话分别为工程相对`log/startup-20261106-152815`和`log/startup-20261106-153028`，原生日志留原位；每轮大小见verification.json。批次内轻量报告/指纹/采集程序/失败最小事实与scenarios定义随工程保留；原会话日志及逐消息观察保留至D1缺口闭环且用户确认结果后审查，未解决前不删除。build/install及根symlink_install_manifest.txt属于本次可重建产物，仅保留当前使用/恢复需要，不作为源码或验收通过证据，不自动清理或迁移。

恢复方式：本轮未修改生产源码；需要旧活动安装时按此前固定源码/配置重建三包，不回退C1/C2/C3。现scene.json保留为已保存但不可用的失败输入，未经另批明确方案不覆盖。后续D1-R01只拟新增两文件生产/测试修复，身份见[d1-r01-plan-inputs.json](d1-r01-plan-inputs.json)及[修改方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。没有提交/推送、地图gitlink转换或MPC-main改动。

交付自审：[link-review.json](link-review.json)核对340条现有导航/证据链接均可达，D1-R01两候选文件指纹未变。当前批次约1.8MiB，两原会话日志各约1.5/1.4MiB；未产生任务录包，未迁移、删除或隐藏失败。

2026-11-06接续停止点：D1-R01补充授权缺失已连续三个目标轮次出现（首次发现并提交方案、随后只读复核、本次阻塞审计）；没有新的具体批准。两轮运行均有终止结果，会话登记为空，无在途验证进程。已将持续目标标记blocked，等待D1-R01确认，不重复发问或重跑已完成检查。批准后先按已登记输入指纹与恢复方案实施，再继续剩余D1预算内验证；ET9整体未完成，MPC-main保持不处理。

D1最终交付自审：[link-review-final.json](link-review-final.json)核对364条入口/证据链接和381项最终来源指纹，均一致，旧失败场景原件保留。Git当前将基础launch差异显示为binary，本批按宿主可读r01-source-change.diff及精确指纹审查；未提交或改历史，后续Git交付仍需核对可携带表示。D2方案已登记并发出具体确认，尚未创建执行批次/场景或运行B02。
