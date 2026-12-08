# ET9 C2：启动、几何、诊断及录制接线

所属工程planning_sim，记录ID ET9-CHAIN-ENABLE-20261106-01，日期2026-11-06（Asia/Shanghai）。状态：已批准16文件实施完成，独立构建及节点范围验证通过；ET9整车与基本工况未验收。

权威修改/确认入口：[C2逐模块16文件方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。父库fearture@9d3d3017，decision_planning_sim_feature@935f131f；保留C1五文件、B批标记删除及全部其它已有修改。15个现有文件及一个新测试的清单见source-before.json，before/保存修改前小型副本；仅用于本批恢复，不自动reset、删除或提交推送。

本目录相对工程根runs/extra-task-9/20261106/chain-enable-01。独立build/install/log，源码仍在原模块路径；最多4并发，累计构建/验证15分钟和3GiB预算，超限停止分析。只执行原生测试、身份/录制/launch/Panel及独立LD节点验证，不启动CARLA或任务，不处理MPC-main。测试ROS域执行前检查占用，结束检查进程退出。

轻量报告、源码差异/指纹、命令/结果、XML及必要原始失败/成功日志随工程保留；build/install/log/tmp/ros-log为可重建过程产物，before是小型恢复材料，均保留至本批结果确认/回退需求结束后审查，不自动删除或外迁。通用忽略未覆盖本批全部生成树，不整目录git add，精确交付集合收尾列出。节点夹具不是可加载整车场景，不以离线接线通过代替D批基本工况。

## 实际修改与验证

- 主库adapter（C2-A01～06）：启动local_decision，按原生YAML→仿真覆盖→sim time顺序加载；开启MB输入桥与LP两消费开关；MB长宽/前后悬/轴距绑定当前Tesla后轴配置基线，1m/s限制保持；登记诊断身份并新增13项必需录制话题。未修改MB/LP/decider源码。
- decision_planning（C2-LD01～02）：节点添加初始化、输入等待、决策/发布及原失败分支诊断；链接已有carla_sim_msgs。没有改原生算法、失效输出、门限或测试预期，另77个LD文件与B批指纹一致。
- 主库Panel（C2-P01～03）：新增LD行、合法所有者和三类问题码；验证等待/故障/历史恢复及伪身份拒绝。合计16文件，见[source-change.diff](source-change.diff)、[最终指纹与安装来源](verification.json)。C1四个非package文件指纹未变，package保留C1依赖；B批隔离解除仍保留。

| 验证 | 结果与证据 |
| --- | --- |
| 三包非symlink独立构建 | 105.362秒，退出0；[命令](build-command.txt)、[日志](build-01.log)、[结果](build-result.json)。已有AddCell未使用及禁用字节码编译警告，无新增构建错误 |
| LD四原生目标 | 111例通过（9/13/20/69）；[命令](ld-tests-01-command.txt)、[日志](ld-tests-01.log)、[XML](test-results/) |
| Panel观察/真实渲染 | 7个身份用例及51个offscreen渲染检查通过；[命令](panel-tests-01-command.txt)、[明细](panel-test-details.log) |
| 安装态Python回归首轮 | 172通过、1失败；新节点夹具误用默认executor，尚未核验业务输出；[原始失败](python-tests-01.log)、[XML](python-tests-01.xml)保留 |
| 修正夹具后同组回归 | 173通过，2.91秒；仅在已批准新测试内显式使用独立Context的executor，生产代码未因测试失败修改；[命令](python-tests-02-command.txt)、[日志](python-tests-02.log)、[XML](python-tests-02.xml) |
| 实际LD节点无输入 | 独立安装可执行文件收到测试时钟后产生4帧need_stop=true、decision_valid=false、target_speed=0的原生结果；INPUT_NOT_READY原因是vehicle_state missing or stale，同时健康为DEGRADED/INPUT_WAIT；[观测摘要](node-observations.json)、[原始日志](node-local_decision.log) |

Python回归范围：身份、录制准备、安装launch/参数与预测契约、实际LD节点、诊断隔离/事件/来源、地图切换监督、任务录制、C1预测输入共9个测试文件。节点输入为受控时钟且无车辆/地图/障碍消息；不等于CARLA集成通过。实际节点未触发引擎正常成功或运行中故障恢复；Panel相关状态通过受控消息检查，不冒称整车已出现这些状态。

安装核验：三个包prefix均在本批install，四个实际Python模块从独立安装导入且与源文件相等；LD及Panel的build/install ELF Build ID一致。第一次核验用二进制字节相等断言中止，随后确认CMake安装删除build RUNPATH，按Build ID、构建日志和实际prefix核对来源；这不是产品失败，也未重写安装产物。ROS域189结束时无残留进程。构建/测试累计约116秒，本批约439MiB，低于15分钟/3GiB过程预算。

## 交付与限制

源码改动及小型新测试需随工程保留；本批精确轻量证据为README、source-before.json、source-change.diff、verification.json、根下*-command.txt/*-result.json/*.log/*.xml、node-observations.json、link-review.json、test-results/及before/。日志均保留首次失败与后续成功，不覆盖。build/install/log/tmp/ros-log为可重建过程数据，当前保留待C2结果确认及回退需求结束后审查；无迁移、删除、提交、推送或gitlink更新。

本批检查未发现覆盖范围内的新增生产问题；车辆尺寸仅与现有配置基线一致，尚无本轮CARLA物理复测，默认晴天环境语义及原生算法限制不变。活动ws未重建：其已有symlink安装可能直接读取源码中的启动/配置变化，但没有安装新LD；后续整车必须显式重建/选择经验证组合，不把局部来源混合当交付版本。

下一步：先完善动态场景恢复后随任务自动启动及地图路径可迁移的具体方案，按AGENTS确认后实施；再D批五基本工况和可加载场景，最终第七地图子模块固定与Git交付另行完成。MPC-main不处理。恢复只按before/逐文件与本次差异操作，保留C1/B及其它用户改动，不自动reset。
