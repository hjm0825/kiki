# ET10-P1 GP共用源码实施与本机验证

后续提交状态（2026-11-10）：用户已批准本地commit，四模块及主库版本组合见[提交批次](../commit-01/README.md)。下文“未提交”保留为实施验收时状态；制品receipt仍记录打包时原HEAD和未提交源码指纹，不回写伪造已用新HEAD打包。源码内容与提交对象另行核对，ARM/CARLA验证边界不变。

2026-11-10，状态 **P1_LOCAL_VALIDATED_ARM_PENDING**：批准的62路径已实施，本机独立构建、仿真兼容回归、九包DEB解包运行及活动安装升级完成。ARM原生make.sh、系统安装和车端联调待现场验证；ET10整体尚未完成。用户已批准P1并明确要求“ok ,那你开始修改吧”。[具体方案](../../../../docs/内环/阶段/E/ET10/全局规划解耦评估与方案.md)；[部署说明](../../../../docs/外环/使用指南/ET10全局规划构建与部署.md)。

## 身份、改动和边界

主库fearture@92809c5e；GP route_planner_sim_feature@055796de；messages sim_feature@b7abf199；MB move_base_sim_feature@603b1d7c；LP local_path_planner_sim_feature@a8966135。均为修改前提交，当前修改未提交。实施前核对见[preflight](preflight.json)，62路径前后SHA见[文件清单](implementation-files.json)。源提交、完整九包工作树内容指纹在[制品身份目录](release-receipts/)中。pending八仓分支/HEAD/工作树及119文件指纹保持，[最终核验](pending-final-check.json)。

- GP增量合入车端3.0.21端点及心跳日志，保留道路边ID、Route/TSP故障隔离及内部观测，改依赖公共module_diagnostics。
- messages仅一份公共Source/Work实现，保留et7_diagnostics命名空间/库名；默认诊断话题改为/diagnostics/module_health。旧carla头转发公共实现并导出依赖，旧两种消息仅历史解码；LaunchIdentity/C接收桥和仿真时间年龄工具保留。
- adapter/RViz迁移Health/Issue类型；五C++节点诊断remap，GP六业务名称映射留在仿真launch。MB/LP仅修改六个诊断测试与测试依赖，未改生产算法。
- 九个make.sh保留各包入口，共用module_diagnostics/make.sh中的原生打包实现；顶层CMake/package是ROS2真相源。控制模板成为实际输入，原生架构/ELF一致，精确自研Depends与系统库依赖保留。未引入额外服务或交叉编译。
- 不改pending、地图/场景/速度参数、ET9待修改算法；无CARLA/运动任务、Git提交推送、系统安装或ARM操作。

## 验证结果

| 范围 | 当前结果与证据 |
| --- | --- |
| 独立GP闭包 | [9包构建](isolated-build-02.log)通过，仅系统Humble+显式九包，未source活动ws，无carla_sim_msgs。测试[isolated-tests-02.log](isolated-tests-02.log)：colcon汇总319 tests、0 errors、0 failures、69 skipped，覆盖迁移的26项Source测试及GP/fault等；不把skip算通过 |
| 兼容构建 | [compat-build-04.log](compat-build-04.log)：30包通过；旧转发头真实消费者可编译。Release+PIC用于静态planning_fault进入共享消费者 |
| 兼容原生回归 | [compat-tests-01.log](compat-tests-01.log)：5包汇总64 tests、0错误/失败，含MB/LP诊断、RViz observer/history/render、LD相关门及地图测试 |
| Python安装接线/身份 | [独立兼容安装101项](adapter-tests-01.log)、[活动安装同101项](adapter-active-tests-01.log)均通过，重复运行不另算新增覆盖 |
| 独立真实GP节点 | [native-02/result.json](native-02/result.json)：无ET7_SOURCE环境、受控地图服务，Route/TSP失败恢复、初始化首因隔离、平行边ID/正反向几何/宽度、心跳、公共Health、故障关联、实际库加载和短录包解码通过 |
| B01实际地图与重映射 | [remapped-real-map-02/result.json](remapped-real-map-02/result.json)：显式当前B01有效地图、真实route_map_server与仿真端点映射通过；未修改活动地图选择，无CARLA |
| 打包保护夹具 | [packaging-entrypoint-tests-03.log](packaging-entrypoint-tests-03.log)：8项通过。含九入口成功、错误版本、ROS环境冲突/不支持、正式定义缺失、构建失败、打包失败、拒绝覆盖；每次校验源码及临时staging。stub仅证明流程 |
| 当前九包DEB | [packaging-run-02.json](packaging-run-02.json)九入口退出0；[deb-inspection-03.json](deb-inspection-03.json)确认九个amd64包、来源组合相同、无交叉载荷冲突、199依赖均可由本机amd64/all或本组合精确版本满足；含公共消息/Python/CMake/实际诊断库，无CARLA载荷 |
| APT只读安装模拟 | [apt-simulation-01.log](apt-simulation-01.log)：--simulate --no-download解析九包成功，退出0；未下载或实际安装 |
| 当前DEB实际节点 | [deb-native-02/result.json](deb-native-02/result.json)：仅解包后的合并前缀+系统ROS，实际GP服务、消息导入、公共库加载、故障恢复、短录包解码通过；未系统安装 |
| 活动ws | [active-build-01.log](active-build-01.log)：32包通过；[active-remapped-01/result.json](active-remapped-01/result.json)实际GP加载ws/install/module_diagnostics/lib/libet7_diagnostic_source.so并通过重映射探针。旧carla库原路径不存在、新公共库存在 |
| 独立review | [review.json](review.json)：发现并修复发布脚本问题后，最终九包依赖/SHA/同组合身份复核无必须修复项 |

colcon的汇总可能包含CTest/gtest层级计数，不把各栏直接相加声称唯一用例总数。编译警告如旧snprintf/PCL/未使用PIC参数仍有，未导致本批失败；未扩大到非目标算法整改。

Humble Python订阅回调无法提供message-info，探针记录唯一图发现GID及相关故障GID，**不冒称逐消息接收GID核验**；authority/RViz原严格身份消费者及旧实例拒绝测试继续执行。自由路径客户端仅检查端点接线，未做业务调用。RViz为原生测试，未人工看GUI。原生ARM和ROS1实际构建未验证。

## 失败、调整与恢复

1. isolated-build-01因沙箱无法读取系统ROS setup工具失败；获正常权限后02通过。isolated-tests-01错误源码发现得到0测试，不记通过；02显式base-paths后才有效。
2. compat-build-01/03暴露现代ament目标未转发旧头的include，修旧包导出到rosidl C++目标；02暴露静态planning_fault未PIC，统一本批构建/打包参数启用PIC。04通过，原失败日志全部保留。
3. native-01是探针误用两参数Humble回调；修改探针接口并声明GID证据局限，native-02通过。remapped-real-map-01选用了不含指定l_53道路的历史地图，未改算法；02显式当前B01地图通过。
4. 打包夹具01缺/sbin导致找不到ldconfig；补测试PATH后02/03通过。初试module_diagnostics制品移至artifact-trials/diagnostic-01，仅试制历史。
5. 独立review发现首轮九包在多架构系统查询libc6/libgcc-s1时把两份版本拼接；8个含ELF包的Depends错误。原九包/源码包保留artifact-trials/dependency-01，**不可部署**。修复为保留owner架构、带换行查询且要求唯一版本；九包统一重产，199依赖实际版本满足性核验通过。首轮解包运行通过不豁免其依赖错误。
6. deb-inspection-02把planning_fault空Depends误解析成空字符串项，探针中断；03正确处理空依赖后通过，不改变依赖判断。

活动升级前核无相关活动进程，仅将批准旧实体文件ws/install/carla_sim_msgs/lib/libet7_diagnostic_source.so移至[before-install](before-install/manifest.json)，实测SHA保留。未宽泛清理install。源码回退使用原提交及62路径差异；安装恢复需匹配原源码组合并重建全部受影响消费者，不能单独放回旧库与新类型混用。用户已有改动不覆盖，当前不执行回退。

## 复现入口与资料归属

从工程根启动[build-gp-isolated.sh](build-gp-isolated.sh)，可传新的独立输出目录；不要复用本批失败证据输出目录。标准真实探针入口为[probe-gp-decoupling.py](probe-gp-decoupling.py)，先在干净环境source系统Humble和指定安装local_setup，设置独立ROS_DOMAIN_ID及ROS_LOCALHOST_ONLY=1，再传--output、--install、--mode native或remapped、--domain。实际地图模式额外传--map及--map-install；DEB解包合并前缀额外传--merged-install，并显式设置该前缀AMENT_PREFIX_PATH/LD_LIBRARY_PATH/PYTHONPATH。各次input-hashes.json和result.json记录实际对象及SHA。输出目录必须新建，节点总预算120秒并清退自身进程。

原生测试采用colcon test --base-paths显式源码；独立组选module_diagnostics communication_msgs planning_fault route_planner；兼容组选move_base local_path_planner carla_sim_rviz_panel route_map_server local_decision，CTest正则diagnostic|authority_event_history|gp_fault_observer|map_server|route_map|narrow|dynamic。Python运行test_diagnostic_source、test_diagnostic_identity、test_diagnostic_isolation、test_et7_diagnostic_branch_wiring、test_et9_chain_wiring五文件，CARLA仅使用已有Python模块，不启动服务器。[test-packaging-entrypoints.py](test-packaging-entrypoints.py)为8项源保护夹具。

预算见[summary.json](summary.json)：累计已测命令约1299秒，另为未逐条计时的设置/检查保守预留600秒，合计估算1900秒，低于5400秒。节点日志/录包约7MB；连同既有活动build/install的保守全量产物统计约1.15GB，低于12GiB。所有探针登记进程已退出；B01选择保持，未启停其他工程。

轻量报告、三个脚本、62文件指纹、release-receipts、各节点result/input-hashes、依赖检查和review随工程保留；本批build/install、ws/build_out制品、解包副本、原始日志/录包、试制失败制品和旧库恢复件仅本机保留，不自动Git跟踪。可重建入口为上述脚本和部署说明，失败及恢复材料保留至P1关闭且恢复组合可核验后审查（届时再决定归档/删除）；ARM验收未完成，不自动处置。历史其他批次未归档/未跟踪资料仍保留原职责。

最终收尾：[final-check.json](final-check.json)确认62路径/九DEB身份、B01地图选择及有效地图SHA、相关导航链接、记录内节点退出和旧库原路径不存在。
