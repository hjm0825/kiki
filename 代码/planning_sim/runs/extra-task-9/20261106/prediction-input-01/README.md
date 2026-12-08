# ET9 C1：同帧对象与恒速预测输入

所属工程planning_sim。记录ID ET9-PREDICTION-INPUT-20261106-01，日期2026-11-06（Asia/Shanghai）。状态：C1实现、受影响回归及独立安装验证完成；整车新链未接通。

修改权威入口：[C1五文件方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。父库fearture@9d3d3017，目标现有四文件修改前无差异，另新增test_prediction_input.py；其余已有修改保持。来源、修改前SHA256及小型恢复副本在本批before/及source-before.json。回退仅作用本批文件，不自动reset或删除用户资产，不提交推送。

本批相对工程根runs/extra-task-9/20261106/prediction-input-01。测试/构建预算累计10分钟、生成量2GiB，超限停止；build/install/log/tmp/ros-log仅过程产物，不入Git、不外迁，保留至本批结果确认和回退审查结束。当前忽略规则不覆盖全部生成树，后续只暂存精确小型证据集合。原始失败与成功分记，不覆盖失败。恢复副本与before清单于本批交付/回退需求结束后审查，不自动删除。

验证先纯函数和真实发布方法，再受影响回归与独立安装消费者。所有CARLA数据使用可控同帧snapshot夹具，ROS消息使用实际已安装定义；不启动CARLA、LD生产节点或整车链。测试夹具不作为可加载CARLA场景交付。必要系统ROS读取沿已核实的宿主权限路径执行，不修改系统策略。

## 实际修改与验证

本批仅修改批准的adapter_core.py、runtime_node.py、package.xml、test_adapter_core.py并新增test_prediction_input.py。[源码差异](source-change.diff)使用修改前副本生成可读diff，避免Git在沙箱中把既有受保护文本呈现为二进制而影响审阅；其它先存差异（包括__init__.py的呈现状态）未覆盖。四份[修改前清单](source-before.json)及副本均重新核对与父库原版本一致。

- adapter_core新增物理包围盒map转换和恒速点列，复用现有角点函数；非有限观测/非正尺寸拒绝，预测dt/horizon须正有限且构成完整均匀时间格。默认0.1秒/10秒共101点，静态为空、静止动态仍非空。现有几何/控制函数不改。
- runtime保持唯一tick及原点云/栅格，新增DetectedObjectArray；同帧snapshot取实测位姿/速度，动态身份从已注册actor集合取得，不读未来运动定义。数组/对象map坐标，包围盒中心/朝向/全尺寸、速度和每点时间戳同时满足两个既有消费者字段需求。仍是平面恒速模型，非完整三维旋转预测或真实感知算法。
- 缺活动对象快照/无效观测时拒绝整帧预测，不发布部分数组、不重盖旧帧时间戳、不伪装正常空场景；日志记录拒绝原因和恢复，重复相同原因不刷屏。不改上游/下游失效策略，不能据此保证车辆遇预测中断必然停车。
- prediction.dt/horizon在runtime初始化时读取并校验，修改参数后需重启以应用；C2须核对消费者dt一致。新增消息运行依赖仅为已有perception_fuse_msgs。

| 验证 | 结果与证据 | 范围 |
| --- | --- | --- |
| 初始聚焦测试 | [40例通过](focused-01.xml)，[日志](focused-01.log)、[命令](focused-command.txt) | 纯函数和实际发布方法；随后增加真实ROS通信测试，未改产品代码 |
| 最终受影响回归 | **112例通过，0失败/错误/跳过**；[XML](regression-01.xml)、[日志](regression-01.log)、[命令](regression-command.txt) | 7个测试文件：adapter_core、prediction_input、coordinates、runtime服务、诊断接线、计时及当前租约诊断；包含一次真实ROS发布/订阅和缺帧拒绝/恢复 |
| 独立构建安装 | 成功，3.027秒；[命令](build-command.txt)、[日志](build-01.log)、[结果](build-result.json) | 非symlink安装，仅carla_sim_adapter；提示禁用字节编译源于本次PYTHONDONTWRITEBYTECODE设置，不是构建失败 |
| 安装消费者 | **41例通过**；[XML](installed-01.xml)、[日志](installed-01.log)、[命令](installed-command.txt) | 从本批tmp目录运行，importlib模式；两个实际模块均来自本批install且逐字节等于源码，[导入身份](installed-imports.json)，未用源码PYTHONPATH冒充安装 |

[最终复核](verification.json)登记5文件指纹、所有XML哈希及范围。域189无残留，核查时生成量2,102,889字节（约2MiB），所有执行时间约8.3秒，未触发预算。源文件语法解析及本批差异检查完成。在上述受测范围未发现新增问题；没有CARLA实测、LD/MB/LP采纳证据、整车场景或ET9整体通过结论，112与41是不同验证范围，不相加冒充唯一用例数。

## 接续与保留

C2仍需真实车辆几何绑定、LD启动/三个消费开关、内部诊断/面板和录制；场景恢复启动/路径解析、D批五基本工况及地图第七子模块仍未完成。A/B原结果保持，未提交/推送。未验证的场景不生成占位scene.json。

精确小型保留集合为本README、source-before.json、source-change.diff、verification.json、installed-imports.json、各顶层command/result、三份测试XML及四份执行日志；before副本是有退出条件的恢复材料。其它生成树仅为过程数据，不整目录暂存，不自动清理或外迁。修改前副本能恢复本批四个原文件，新测试如需撤回另按授权处理，不恢复整个父库。
