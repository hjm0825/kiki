# Change Log
1.0.05  复用既有 ObstacleInfoArrayMsg 作为优先的完整障碍物输入，保留感知预测和占用区域回退；补充障碍物来源、时效性、预测轨迹诊断日志及录包话题。增加与通信中间件无关的 S-T 安全包络源码和配置开关。在部署满足 NP=103、NH=2 的重新生成 ACADOS 求解器前，S-T 功能保持禁用；不修改 ld_local_decision_output_msgs 消息定义。
1.0.04  接入 /perception/prediction/objects 真实障碍物及预测轨迹；增加输入超时/坐标系校验、决策区域兼容回退、障碍物来源诊断日志和预测轨迹可视化录包；求解器侧以物理包围盒外接圆覆盖真实目标，安全校验与可视化保留真实长宽。

1.0.03  修复部署环境下 solver_settings.yaml 配置重名导致的 MPC_INIT_FAILED/bad conversion；增加旧版局部决策行为值与 decision_valid 缺省字段的 MPC 侧兼容，并补充原始值/有效值诊断日志。
1.0.02  增加mpc运行录包，仅观测但不启用输出
1.0.01  MPC默认后台shadow运行；增加enable_mpc_control_output=false正式出口安全锁；补充MPC输入、输出隔离和selector状态日志；确认统一录包覆盖MPC轨迹、状态、可视化与rosout。

mpc_planner
1.0.0  首次版本上传


