# ET9 本地提交记录

2026-11-10，ET9-COMMIT-20261110-01。用户授权：先写清楚全部未提交修改，再完成git暂存及本地commit；push由用户人工执行。只提交既有成果及本记录，不实施任何待修改算法，不重跑整车、不删除资料。修改前父库fearture@9d3d3017；两份子库变更与各自基线见[inventory.json](inventory.json)。

## 提交内容与顺序

| 仓库 / 分支 | 本次修改说明 | 验证依据 |
| --- | --- | --- |
| decision_planning / decision_planning_sim_feature | 删除local_decision/COLCON_IGNORE以参与构建；CMake/package增加carla_sim_msgs依赖；local_decision_node在初始化、输入等待、引擎失败、决策及发布阶段接入原诊断。共4个路径，不修改LD检测/决策算法，保留ROS1 MPC隔离 | [B原生111例](../../20261106/ld-native-01/README.md)、[C2节点/诊断验证](../../20261106/chain-enable-01/README.md) |
| move_base / move_base_sim_feature | 修复LD路宽/边界输入：使用合并后逐点数组、自车附近匹配及沿程s；保留旧limit兼容并拒绝非法数组/几何；新增road_width_conversion_test及构建登记。共4文件 | [R05单包构建及8回归目标](../../20261109/pointwise-width-01/README.md)、[R06真实18→3→18输入](../b04-runtime-04/README.md) |
| 主仓库 / fearture | 接入真实对象预测、LD启动/诊断/录制与新决策消费开关及车辆几何；场景v6相对资源路径和任务动态对象启动/失败保护；schema1平地图安全出生、场景恢复资源绑定；RViz诊断/选择器及配套测试；route_map_server由父库文件转为第七gitlink，固定地图既有提交；新增B01～B05场景和所需小型地图资源，保留B01活动选择；AGENTS场景/简明记录约定、ET9完成确认、模块说明和ET8/ET9待提交轻量证据 | C1输入112+安装41项，C2诊断/LD原生验证，C3场景520项，D1修复522项，R02启动源码/安装各60项及真实恢复，M2/M3地图验证；均引用原批结果，本次不重复运行；另做语法与暂存对象审核 |

其它五个子模块decider、global_path_planner、local_path_planner、messages、route_map_server无未提交源码，不创建空提交；地图既有41d39299保持。B02/B03/B04/B05失败、速度问题、LD顺序截点及LP两套碰撞宽度问题继续待修改。ET9已由用户确认完成，不代表这些功能通过。

## 暂存边界与恢复

[精确清单](inventory.json)列本次新增纳入及原位保留的未跟踪文件与原因；已有已跟踪改动一并提交，保留原已暂存地图gitlink转换。原录包/逐帧流、构建安装、ROS运行日志、测试临时树、治理恢复副本及本机PROJECT_CONTRACT绑定不加入Git、不删除，未决失败继续按原批保留。必要报告和定向样本纳入，不把“已提交索引”当作原始录包已随Git携带。未新增忽略规则。

本机Git直接读取部分文件可看到TSZ封装，而Python可读取实际源码；按读取到的源码与既有验证指纹核对后，将相同字节写入Git对象并登记索引，逐项核对对象内容。无真实差异的lights/__main__.py和adapter/__init__.py不制造修改。保留原文件及源分支历史，恢复用提交前后差异或另行授权revert，不执行reset或覆盖工作区。

两个子模块已本地提交，实际对象及核对见[module-commits.json](module-commits.json)。主仓库提交由包含本记录的ET9提交确定，可用下方命令查询，不在提交内写入自引用哈希。先本地提交两个有修改的子模块，再由主库提交固定组合；用户手工push时先子模块、后主库，避免先发布不可取回的gitlink。

## 子模块提交与人工推送

| 子模块 | 当前提交 | 本次结果 |
| --- | --- | --- |
| decision_planning | b47a6566d5e55afa6062dfd2e96219a31f0e7b37 | 新提交：构建接入及诊断 |
| move_base | 603b1d7cddef5d53f4bf15efa07a8b34b498586e | 新提交：逐点路宽输入修复与回归 |
| route_map_server | 41d39299a6b898b3c750e9a8b152688ed59aa501 | 既有提交；本次仅父库登记gitlink |
| decider | c0d45ce037c355bd414c8985971691f4fa7a86fa | 无新改动 |
| global_path_planner | 055796de3f685f647266f993880b68dfbf4e28b0 | 无新改动 |
| local_path_planner | a8966135ea3652eeae9f9b324754dbf164922b71 | 无新改动，B05问题未修 |
| messages | b7abf199543735e7fb6905026b535ef6a2c06bc8 | 无新改动 |

在工程根执行，先逐个push需要发布的子模块，再push父库；这些是交给用户的命令，本批没有执行网络推送，也没有更新远端状态声明：

```bash
git -C ws/src/decision_planning push origin decision_planning_sim_feature
git -C ws/src/move_base push origin move_base_sim_feature
git -C ws/src/route_map_server push origin route_map_server_sim_feature
git -C ws/src/decider push origin decider_sim_feature
git -C ws/src/global_path_planner push origin route_planner_sim_feature
git -C ws/src/local_path_planner push origin local_path_planner_sim_feature
git -C ws/src/messages push origin sim_feature
git push origin fearture
```

父库本批提交查询：`git log -1 --format='%H %s' --grep='ET9-COMMIT-20261110-01'`。不使用force。若某个子库远端拒绝，先保留本地提交并报告该仓库的错误，不先发布父库组合。

## 本次提交审核

两个子模块暂存diff检查通过；主库活动源码、配置、场景和文档的暂存diff检查通过，67份相关Python文件语法检查通过。既有测试结果按上表复用，本次未追加功能测试或整车运行。历史测试输出、原始补丁及修改前快照有空白告警，保持原字节，不为消除告警改写证据。[暂存对象审核](staged-review.json)记录实际blob/子模块身份及核验范围；最终提交后再核对gitlink和工作区剩余项。

本机PROJECT_CONTRACT及其历史恢复副本均不随Git提交，治理说明和项目事实入口仍由已版本化文档提供；换机绑定沿原契约流程执行。未纳入的资料仅保留本机，没有归档或删除，精确原因见清单。
