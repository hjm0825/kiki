# ET9 D3：B03同向慢车原生跟随

2026-11-10后续范围决定：用户明确先接入已有能力，算法问题记录后再优化。本轮保留实际后轴12米布局和FOLLOW失败，不改旧方案/原始证据，不为参考点文字偏差重造或重跑；D3-S02不再作为本期接入阻塞。下方原“等待确认”等表述为历史时点，不能据此宣称原actor原点布局已测。

2026-11-06，planning_sim，ET9-B03-RUNTIME-20261106-01。**本轮未通过FOLLOW验收，且存在布局参考点偏差；不能声明D3按原方案完整完成。** 用户已批准D3实施与整车验证；生产源码/算法/配置未改，只有一次任务，无重跑、提交推送或MPC-main操作。[批准方案及D3-S02说明](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。

## 实际结果与适用范围

- 真实ConfigureMotion、SaveScene/LoadScene及v6自动对象启动已执行，最终场景见[ET9-B03](../../../../scenarios/ET9-B03/README.md)。前车Tesla Model3，0.5m/s、60米同向路线，自车沿B01的40米任务。
- **布局偏差**：原方案误将ConfigureMotion车辆初始位姿写成actor原点。既有motion_runtime实际按后轴转换；采集传入12米，实际恢复两车后轴间距11.999997米，车体净距7.237466米。接口核对不足发生在本批方案/采集层，未改生产语义。不能冒充原actor原点12米试验；保留所有实际文件，不自行调整重验。D3-S02建议接受“后轴间距12米”的真实布局、保留失败且不重跑，等待用户确认。
- 本轮原生任务s8-4-1793954833072-1自然SUCCEEDED，执行83.9676秒，终点误差0.02944米。但任务期837帧LD输出中有效FOLLOW=0；566条有效KEEP与关联轨迹吻合，266条dynamic_skipped_detected_narrow、5条dynamic_skipped_map_narrow。LP原生日志FOLLOW=0；自然到点不能替代FOLLOW及实际跟随限速验收。
- 首个窄道帧实际道路宽18米，检测可用宽0.25000000036米、所需2.26345米，s约11～15.8米、need_stop=true，动态求解被跳过；随后进入KEEP并反复停车/前行。与B02有相同的“窄道识别优先抑制动态决策”表现，但本批未证明全部根因同一，未据此修改检测器、地图或失效策略。
- CSV逐相邻时间间隔统计：OBSTACLE_STOPPED约32.3秒，VEHICLE_MOVING约51.2秒；最高实测速度1.7300m/s，没有FOLLOW限速证据。原metrics的obstacle_stop_duration_sim_seconds=83.45是首末停车跨度，不能当累计停车时长。前车实际运动，预测XY速度0.0058～0.5261m/s（含起步）；最近车体净距6.9835米、碰撞0。
- 原档案通用obstacle_stop验收记录terminal_semantics失败（原生结果为SUCCEEDED）；原记录保留，不改判据/分类制造通过。D3本批失败依据仍为缺少有效FOLLOW及其执行证据，两者区分。

## 输入、启动、收尾证据

任务期837帧预测均指向实际actor37，101点、dt=0.1秒、10秒恒速外推。与837个同源时间戳MotionState逐帧匹配，预测框中心与实际footprint中心、速度误差均0；外推数学误差最大2.31e-14。预测来自实测状态，不来自完整脚本路线。[核验报告](verification.json)。

C3时序通过本次观察：录制ready单调时戳26343776133366 → 首次观察新motion RUNNING 26343943536817 → 自车执行接受26343944725147，未超原准备期限。准备场景由真实保存draft经既有SceneStore仅选择task_start_motion_ids产生；再真实加载并保存最终场景，未直接调用运动start代替C3。只经ControlMotion stop完成前车收尾。

任务录包38236条，SQLite quick_check、逐话题计数与metadata、SHA256均核对；碰撞/drop=0、writer无错。前车运动档案1708条，STOPPED、complete=true、drop=0且writer无错，两类档案分别关档。原stop返回0、launcher因SIGINT返回130，会话登记为空且端口2000/2001/2002释放，383项冻结来源未变，B01/B02定义保持。

总运行186.364秒；原会话1647178868字节（约1.53GiB）、逐消息观察38211606字节（约36.4MiB），在15分钟/10GiB/512MiB预算内。无生产构建，GUI交互/视觉未验证。

## 复核与保留

- [preflight.json](preflight.json)、[runtime-source.json](runtime-source.json)：版本、资源/来源身份与边界；父库fearture@9d3d3017及既有批准未提交差异。
- [probe-b03.py](probe-b03.py)、[collector-review.json](collector-review.json)、[run-command.json](run-command.json)：实际采集程序、接口边界和启动环境。程序包含本轮配置，不应未经新批次授权直接重跑；原run-01和场景目录存在时主动拒绝覆盖。
- [run-01/result.json](run-01/result.json)：原始失败AssertionError，未改写；[run-01/requests.jsonl](run-01/requests.jsonl)记录服务调用。
- [verification.json](verification.json)、[native-log-review.json](native-log-review.json)、[decision-samples.json](decision-samples.json)：实际计数、输入/输出、启动/退出及原生日志位置。decision-samples为原录包三类首帧，非重建输入或精确内部缓存快照。
- 原会话工程相对log/startup-20261106-164536；任务tasks/s8-4-1793954833072-1；运动motions/motion-1f84b5c885e142cca74715526910c3b9。日志/录包及run-01/events.jsonl仅引用，不默认进入Git。

小型场景/说明、采集程序、报告与必要样本随工程保留；原始未决失败保留至D3布局决定、跟随问题闭环、结论确认及无复核争议/恢复需求后审查。无自动迁移、归档或删除。B02原失败保持；B04/B05和第七地图gitlink仍未完成，ET9整体未完成。

交付自审：[link-review.json](link-review.json)核对383项来源及380个导航链接，B01/B02原件保持，并列小型Git携带与大型仅引用集合。无历史大包全量复核声明；D3-S02布局确认仍待用户回复。
