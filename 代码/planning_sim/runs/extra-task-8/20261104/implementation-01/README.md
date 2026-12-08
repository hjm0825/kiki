# ET8 实施检查点 01

2026-11-04后续记录归并：用户要求模块修改记录统一写入docs/06；本批LP急折补丁的当前修改说明与授权状态见[模块修改记录](../../../../docs/内环/模块/模块修改记录.md)。该条为事后补录，算法方案未事前确认，保留/撤回待用户决定；本批执行过程与原始失败/测试证据继续保留，ET8仍暂停、未验收。

所属项目：planning_sim。2026-11-04；进行中，未验收。用户授权推进ET8直到验收，必要内网操作由用户执行；最后由用户push各子库及父库。

恢复点为主库ab8c53cc，切换前六个目标模块Git状态无修改；范围外历史状态波动路径见state.json，原样保护；六个独立Git克隆逐文件匹配pending。原ws完整保留在[state.json](state.json)登记的before-ws目录，pending原件不动。初次沙箱克隆失败副本保留，后续经宿主克隆核实；不修改系统加密配置。主库master、B与模块副本分支不推进。

[已确认方案和验收范围](../../../../docs/内环/阶段/E/ET8/差异评估与实施方案.md)。本报告记录后续实际结果，方案或旧ET7结果不等于新组合通过。

资料边界：本报告、清单、必要测试结果随工程保留；临时源码原件和失败副本在验收/恢复完成后进入清理审查，不自动删除。构建产物可重建，失败日志保留到归因及验收闭环。

## 01：子模块切换与首轮合入

六个子模块已真实注册，Git管理目录均在A专属 `.git/worktrees/planning_sim-A/modules/`，开发分支与真实origin保留；父库已暂存.gitmodules及六个基线gitlink，尚未提交。后续补丁仍是子库未提交改动，不能将当前父库gitlink视为已包含补丁。用户负责最终远端push，子库先提交发布，父库再记录最终组合。

原ws通过同工程目录重命名保留在before-ws/（不纳入Git）；跨挂载rename失败时未改变原件，临时失败副本保留。范围外 `carla_sim_adapter/__init__.py` 和 `route_map_server/test/map3.txt` 的历史状态波动不修改。pending保持原始候选。

已合入104项必要文件增量/元数据，详见[integration-changes.json](integration-changes.json)。MB4处/LP1处三方冲突按候选业务＋原真实诊断解决；LP保留候选版本1.9.02712（目前colcon仅警告前导零），明确撤去旧1e-4归零。新增MB启动只读总开关防护端点/发布/回调/两消费，仿真覆盖false；LP两新adapter=false。perception复用原18msg新增标准ROS2入口，decision_planning的算法及ROS1目录加COLCON_IGNORE。

首轮构建：宿主加载ROS Humble及本工程venv，`colcon build --base-paths src --symlink-install --parallel-workers 4 --cmake-args -DBUILD_TESTING=ON`，每包最多4线程、限1200秒；不运行仓库make.sh、不安装系统包。包发现见[packages-01.txt](packages-01.txt)；构建原始日志build-01.log、退出码build-01.exit（完成后生成），内部日志位于ws/log/et8-20261104-01。预期日志小于50MiB，超限核查停止。源码指纹见[build-source-01.json](build-source-01.json)，只有源码身份声明，不等于构建或运行通过。

## 02：构建与测试反馈

build-01：30包全部完成；review发现MB上游障碍等待缺真实阶段、LP含旧机绝对include，两项修正后build-02的MB/LP通过。新增安装态桥接测试检查关闭时无8pub/4sub、默认开启时端点完整、原链端点保留、运行中改只读参数被拒绝及正常退出。

首轮9包测试实际失败保留在[tests-01-summary.json](tests-01-summary.json)、tests-01-results/与tests-01.log。平台1004项pytest通过（colcon原stdout）；诊断共享库26项、decider18项、GP35项及Panel22项通过。首轮LP并行诊断断言失败待隔离归因，不先称产品正确；新桥接测试上下文错误已修。LP XML版本现规范为1.9.2712，未回写旧ws版本或改算法。地图测试不再依赖旧机器路径/失效cloudmap外部节点，改为真实服务加载与文件变更重载；原地图资产、生产服务实现未修改，异常map3.txt原样保护。

build-03三包通过；tests-02串行复核中。广泛历史风格lint问题原样保留，不通过关闭检查冒报全绿。新fixture有明确输入/输出及限定清理路径，失败和后续结果分开保存。恢复脚本新增子模块缺失/冲突前置检查，恢复指南说明先子库后父库发布、固定提交恢复和分支开发规则；本次不执行系统环境重建。

## 03：受影响测试与首个真实任务

[tests-02.exit](tests-02.exit)为0：LP两个真实诊断目标及xmllint、MB六个行为/诊断目标加四项定向lint、地图两个目标均通过。LP测试各自隔离真实Source话题后，[lp-tests-03.log](lp-tests-03.log)在原-j2并发下也通过；不改生产诊断、不放宽断言。首轮并发失败保留，后续通过不覆盖。旧全量风格lint并未全绿，不能宣称完整colcon test全部通过。独立审阅见[independent-review-01.md](independent-review-01.md)，所列两项源码修复与测试发现窗口/安装身份检查已落实。

真实10米任务：预声明[runtime-plan-01.json](runtime-plan-01.json)，结果[endpoint-01/result.json](endpoint-01/result.json)及[case-10m.json](endpoint-01/case-10m.json)。自然SUCCEEDED，原aggregate通过；最终位置误差约0.0172m、记录writer_error为空/dropped=0、无非忽略碰撞。源码执行期间未变，正常stop=0，注册表清空。原bag与逐帧证据在该结果登记的log会话，不随轻量索引自动进入Git。自动汇总及本次基本链路不等于静态绕障、候选差异或完整ET8验收。

当前状态：ET8未验收，后续范围以state.json.remaining_requirements及原方案验收表为准；所有补丁尚未提交，当前gitlink仍为候选初始提交，用户最终push前必须先提交各子库再更新父库组合。master/B保持原提交，不提前合并副本。

## 04：静态场景采集准备

预声明[runtime-plan-02.json](runtime-plan-02.json)，采集脚本[probe-static-01.py](probe-static-01.py)；三场景使用既有l_53道路和公共障碍/任务服务，不修改轨迹或控制。独立审查发现原包围盒索引取侧面而非平面，已改八顶点xy凸包，真实CARLA包围盒验证分离/重叠/倾斜通过；所需障碍消失即中止，关闭链注入保留实际帧并核验非零计数。原始aggregate及失败保留，采集成功也须后续因果审阅。输出static-01/与其登记的log会话；限时/容量/保留边界见计划。

static-01在客户端立即查询车辆时StopIteration，尚无场景执行；运行节点日志已确认车辆生成，因此采集脚本增加10秒身份发现等待/列表留证。原脚本存static-01/probe-source.py，原result/日志保留。正常stop=0、源码未变、注册表为空。static-02复跑同三场景和原判据，当前脚本身份见state.json.runtime_03。

static-02未通过：原生PlanningResult出现is_bypass，但车辆约3m后控制租约闭锁，未通过障碍。观察器在约120秒触达512MiB容量后取消，未计成功。原始bag完整、writer_error为空/dropped=0/无碰撞，源码未变，正常stop=0且注册表清空；两端LEASE_CURRENT证据见static-02/lease-diagnostics.json，根因待有界审计。JSON体积中PlanningResult路径373MiB、trajectory132MiB，重复原始bag，static-03改观察器保留标量/几何点数/轨迹首尾，完整路径只由原始bag留存；场景和安全门不变，旧采集源码在static-02/probe-source.py。

static-03同场景仍未到点，180秒预算结束后取消，源码未变、stop=0、注册表清空。只收到原生is_bypass不等于绕行通过；blocked_stop/clear_recovery未执行。独立审查[review-02](independent-review-02.md)确认static-02左轮RPC等待495.671ms与租约超时闭锁同窗，不归因旧writer stall。static-03同窗复核中。新增MB真实plan_global_path回归测试，覆盖已有第三方服务失败时非首曲线状态保留；目前仅构建测试，生产算法未修改。

## 05：真实失败重规划缺陷与修复

[replan-test-01.log](replan-test-01.log)实际失败：第二曲线current=1/last=1发起真实失败重规划后变为0/0，旧路径内容却保留且action继续。另核global_path_提前清空、current_index_归零会影响get_limit选段，不仅是显示问题。修复[replan-fix.diff](replan-fix.diff)延迟新路径执行状态初始化到成功；发布成功路径时在原锁内一起重置进度；失败不伪造lastcurve已发送状态，成功清障仅在真正成功分支。修前临时恢复源在merge-inputs/replan-before.cpp（忽略，不作交付恢复来源），正式差异与指纹随报告。

[独立审阅](independent-replan-review.md)要求有限覆盖空响应/非法curve/成功新路径/取消/same_mode；测试已补，构建中，未声称验证通过。reconfigure后半段其它缓存副作用不据本修复宣称完整事务性。static-03[租约独立复核](static-03/independent-lease-review.json)仍为慢左轮RPC同窗的安全锁闭，停顿服务端根因未证实，停止无证据扩查。static-03超时后取消实际CANCELED、关档完整、无丢记录/写错误/碰撞；探针finally重复取消返回TASK_MISMATCH已记失败并修复为等待首个取消终态，未覆盖原结果。

[build-replan-03](build-replan-03.log)构建/安装完成；[replan-tests-02](replan-tests-02.log)四项目标全部通过，原始详细结果另存replan-tests-02-detail.log，修前失败保留。覆盖真实失败空响应/非法curve的状态保留、合法新路径切换、实际取消与same_mode终态；原决策输入36case、服务等待/超时和关闭新链回归通过。当前源码身份[source-after-replan.json](source-after-replan.json)。此前物理仿真早于本次修复，不作为最终版本通过证据。

下一步：继续LP接管/空云/栅格与倒车专项，针对运行时慢RPC导致租约锁闭确定有界处置后完成静态绕行/阻断停车/清障恢复；最后复核独立恢复、提交组合与内网发布。当前ET8仍未验收，无活动仿真会话；六子库补丁和父库组合仍未提交，未推送、未移动副本分支。

## 06：LP候选方法专项

新增子库candidate_behavior_test，复用生产源码与依赖编译独立测试目标，不改生产入口或算法。真实initialize和Curve setPlan（Nav2空实现未用）；验证原始速度不归零和候选低通、偏心origin/旋转/边界/清格、有限云→空云/NaN清障→有限恢复、真实模式切换与两compute接管门、原5周期稳定后释放。两compute预置非空global_obs哨兵后实际清空，排除早退假通过。补充chassis20前向恢复非零/倒车负速度、独立近终点姿态规划停车与到达反馈终态。均为有限方法输入，不冒充物理行驶、物理倒车碰撞或全条件接管。

首轮fixture误把NavLimit direct写成内部forward1，真实外部forward3；修正后通过，原失败保留lp-candidate-test-01.log。NaN前补非空缓存避免假阳性，生产算法未改。当前完整目标已通过，两诊断回归结果见lp-candidate-tests-04.log；[独立范围审查](independent-lp-review.md)。

[lp-candidate-tests-04](lp-candidate-tests-04.log)三目标全部通过，详细原始CTest输出另存lp-candidate-tests-04-detail.log。安装MB修复后按[runtime-plan-05](runtime-plan-05.json)运行一次原40米三场景，static-04结果待完成；不是声称无关MB补丁修好了轮角RPC停顿。

独立审查补强：drive恢复必须同时原compute返回true且当次清零后得到非零命令，防止生产消费者会拒绝的结果被当成功。最终[lp-candidate-test-05](lp-candidate-test-05.log)通过；方法输入与真实物理反馈的区别仍保留。

static-04当前版本物理失败：首次tracker横向误差超过原0.5m门后持续不ready15秒，map_switch_supervisor主动停止data plane；观察器随后ego消失/cancel服务不可用是后果。日志定位log/startup-20261104-181701/one-click-launch.log:21830，任务s8-1-1793787451811-4记录FAILED、完整且无writer错误/dropped/碰撞，实际最小采样bbox gap约0.208m，整车未通过障碍。源码未变，normal stop0，注册表清空；活动goal停机MB -6及CARLA停机Signal11原日志保留。首次CTE超限原因待原生轨迹/实测位姿有界审计，不能沿用前两次RPC归因。

## 07：static-04 原生折角追溯与真实方法复现

本检查点完成有界归因，**没有修改生产算法、放宽安全门或再次启动仿真；ET8仍未验收**。当前六个子库实际symbolic-ref均为各自开发分支，包括move_base_sim_feature；父库仍为fearture。原pending隔离目录和COLCON_IGNORE存在。

[独立原始录包复核](static-04/independent-cte-review.json)严格匹配tracker记录的实际消费stamp，8组故障前CTE重算与报告一致。误差持续增长段，完整963点原生路径和300点窗口距离相同，排除本次窗口截断假越门；真实command/applied steer均连续饱和约2.4秒。该证据尚不单独证明全部跟踪误差只有一个原因，旧轮角RPC租约失败也没有因此关闭。

[顶点来源审计](static-04/corner-origin.json)扫描624条原生PlanningResult到sim48.1秒：顶点275的24.876°折角首次出现在message7110、sim41.332854172秒，此后保持到故障前。对应原生日志`log/startup-20261104-181701/glog/20261104/local_path_planner/local_path_planner_20261104-181722.197224:8242`至8313记录near_idx=201、局部路径300点、障碍开始180、最后选中左偏移2.40m。录包数据库timestamp是仿真时间；初版派生字段bag_wall_ns误名已改为bag_timestamp_ns，数值和原始录包未改。

[偏移构造复算](static-04/corner-reconstruction.json)取message40为原生初始路线、7070为前一版本、7110为输出。按候选原实现27°最小变道角、0.1m相交容差、五点原地均值还原全部300点，与原生输出最大误差5.684e-14m；局部交接索引78，在旧负斜率和新正斜率偏移相接处形成急折，五点处理后仍有该折角。

进一步使用[真实C++方法探针](corner-method-probe.cpp)，复用当前CMake编译的生产对象，调用实际私有`check_line_ok`。输入为[300点最小复现样本](static-04/corner-input.csv)，生成来源与代码见[复算脚本](reconstruct-corner.py)；只提供明确的空栅格隔离几何问题，不冒充原障碍场景重放。编译/链接/执行均退出0，[原始输出](static-04/corner-method.log)显示accepted=1、与录包全部点误差**0**、折角24.876°、离散曲率8.117762m⁻¹。[源码与生产对象指纹](static-04/corner-method-result.json)绑定本次执行。退出0只表示缺陷复现成功，不是候选算法通过或物理可行性验收。

复核入口：加载当前ROS与本工作区install后运行`run-corner-method-probe.py`，它读取当前CMake flags/link并在独占临时目录编译链接；30秒方法执行上限，既有结果存在时拒绝覆盖。未来修复版复核使用独立结果位置，保留本次失败原生几何。探针不替代正式回归测试。临时对象/可执行文件已由工具清理；本节小型源码、CSV、JSON和日志随工程保留至修复、验收和恢复闭环，原完整bag仍属此前声明的会话证据。

下一步修改面已缩小为LP原生候选路径连接：需要保持连接位置/切向连续，依据已有车辆几何验证候选可行性，再走原碰撞判断；无法生成合法路径时保留真实阻塞停车。仅增加拒绝而始终不绕行、适配层改轨迹、降低场景要求或放宽CTE门都不能完成ET8。先用此录包样本和真实方法验证修复，再重跑原静态绕行/阻断停车/恢复。尚未实施该算法修复；原RPC停顿处置、最终提交组合和独立恢复仍未完成。

## 08：LP连接修复的方法验证完成，按用户要求暂停

用户更新要求“完成当前这一步的工作就先停止”。本步限定为LP修复、构建、方法回归及独立审查；现已完成并暂停，**未启动新的物理仿真，ET8未验收**。本节为最新状态；第07节“尚未实施修复”是此前检查点。

修复位于local_path_planner开发分支：共用五次多项式按参考弧长连接旧偏移与常偏移尾段，保留起点位置及旧曲线一、二阶导数；移除check_line_ok破坏端点的五点原地均值。四处左右候选沿原偏移搜索顺序使用连接器，以六次有界长度尝试提前起点；creatBackLine保留原清障距离，使用同一连接器在现有前视区内延长回归段。原碰撞判断和车体范围不变，越界或无合法曲线仍返回失败，失败不覆盖已有输出。

新增几何判断只对Ackermann20依据已有轴距3.004646m及转角0.758rad检查最终XY曲率（有拖挂沿既有较小转角）；差速10不套汽车转弯半径。检查执行窗口及近车保留前缀，不能把窗口外全局后缀当作已验证的连续路线。原tracker CTE与控制租约门没有改变。正常无障碍decider目标前视由现有pre_distance默认10m决定，小于本场景15m规划窗口；未因此证明全部参数/场景的窗口契约。

[本次生产cpp差异](lp-corner-production.diff)与[最终源码/安装/测试指纹](lp-source-after-corner.json)记录变更；[模块完整工作树patch](lp-module-working-tree-after-corner.patch)包含此前ET8迁移及本次修复、新头文件和测试样本，可配合清单恢复未提交修改，但本轮未把它冒充已验证的独立clone恢复。修改前cpp在merge-inputs/lp-before-corner.cpp，SHA256见第07节方法结果；临时恢复源码继续保留，不自动删除。

验证：[build-lp-corner-01](build-lp-corner-01.log)构建安装退出0；[lp-corner-tests-01](lp-corner-tests-01.log)的candidate_behavior、diagnostic_input、diagnostic_trajectory三目标全部通过，详细原始输出另存lp-corner-tests-01-detail.log。新夹具一处误导缩进告警修正后，[build-lp-corner-02](build-lp-corner-02.log)及[lp-corner-tests-02](lp-corner-tests-02.log)受影响目标复核通过。不是完整历史lint全绿。

真实方法测试覆盖：录包样本及左右镜像均生成可行连接，最大离散曲率0.160872m⁻¹；原碰撞检查拒绝生成路线中的真实占用格，全阻塞时保留旧输出；横向越界/长度不足拒绝；实际creatBackLine返回可行零偏移路线。此前微小速度、接管、空云/NaN、前后向输出、终点反馈专项随同回归通过。小型CSV及其来源说明已放入子库test目录，模块恢复不依赖pending或仿真原录包。

[独立审查](independent-corner-review.md)未发现已确认必须修复的生产逻辑错误。范围限制明确：窗口滑移夹具只验证已回归路线的近车前缀连续性，**未验证原2.4→0前视尾接缝经下一周期真实延伸逻辑消除**；四处业务分支只静态核对统一调用，未分别驱动。以上测试不证明真实车辆绕行或跟踪能力。

暂停后的待办：恢复后先核对本节版本，再验证实际滚动规划、原静态绕行/阻断停车/清障恢复；继续处理原慢轮角RPC租约闭锁、其它ET8受影响验收、子库提交与父库指针、独立恢复及用户内网发布。六个子模块仍在各自开发分支；所有补丁未提交/推送，master、B和副本分支未推进。此前物理证据均早于本次LP修复，不能作为本版通过证据。
