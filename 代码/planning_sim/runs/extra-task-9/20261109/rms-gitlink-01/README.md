# ET9 M2：地图第七子模块接入

2026-11-09，planning_sim，ET9-RMS-GITLINK-20261109-01。**当前状态：用户直接批准后，M2第七子模块注册、活动单包构建和两组4用例验证完成。** 父库仅暂存转换，未提交/推送；独立远端取回及新组合GP/平台切图运行验证仍待完成。此前两次审批拒绝与等待过程保留，[第二次拒绝记录](approval-block-02.json)不是当前停止点。

[权威方案及用户执行确认](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。固定候选41d39299a6b898b3c750e9a8b152688ed59aa501，父库fearture@9d3d3017；用户报告已推送，本地远端跟踪一致，独立远端取回仍因TLS失败待验。只从候选创建无共享Git对象的本地副本，正式origin/.gitmodules保持公司URL；父库只暂存地图gitlink和.gitmodules，不提交、不推送、不改算法或运行整车。

本批路径相对工程根。before-active-route-map-server/为原23文件目录的精确恢复材料（约0.36MiB），before-index及before.gitmodules/键级配置记录保护原状态；保留至转换/回退需求、交付争议结束后审查，不自动删除。candidate-checkout/为转换中的新库，校验后移动到正式ws路径，不保留第二活动源码。小型清单、命令、差异、结果、测试XML及报告随工程；活动ws/build/install是可重建环境，构建内部日志留本批build-log/，测试临时文件/ROS日志为过程资料，未决失败与回退需求结束后审查，不自动清理/外迁。独立远端可取及新组合GP/切图运行验证不以本次单包测试替代。

构建测试总预算10分钟、产物增长2GiB、最多4并发，限route_map_server单包和map_server_test/route_map_test两个目标。源码不变，不改测试判据；有新缺陷停止记录，不修算法。

本次准备：[前置核对](preflight.json)及before-index/before.gitmodules保留原父库恢复材料；[独立克隆命令](clone-result.json)、[23文件及对象核验](clone-review.json)确认candidate-checkout/完整、无共享对象/硬链接/源码符号链接，origin为公司正式地址。

[自动审批拒绝与状态复核](approval-block.json)：未执行注册命令，before-active-route-map-server/尚未生成，活动目录原位、父库暂存区空、.gitmodules保持。自动审批未接受“推送完成，你继续吧”为M2明确授权，故等待用户明确确认；不绕行重试。准备副本/恢复材料保留至M2完成及回退需求审查，无自动清理。本地副本核验不代表远端独立取回已通过。

2026-11-09自动续轮复核（本轮阻塞第2次）：尚无新的M2明确确认。仅只读复核原目录/准备副本各23文件保持、父库暂存区空、.gitmodules原样、注册命令未启动；同步上级导航的发布/准备状态。无构建或运行过程可等待，未重试网络/注册，不把自动续推当新的批准；等待现有确认请求。

2026-11-09连续第3轮仍缺M2明确确认：最后只读复核原目录未移动、尚无子库.git、父库暂存区空、.gitmodules原样，准备副本保留。自动审批拒绝的条件未变化，可做的准备与记录已完成，无运行任务需要轮询；目标已置blocked等待用户明确M2授权，不继续自动重试或重复检查。ET9未完成，收到新确认后从本批现有副本接续，实施前再核对身份，不能覆盖已有批次重做。

## 直接批准后的实施与验证结果

用户在直接确认项回复“批准 M2，按上述范围执行”后完成注册。[逐条命令](registration-commands.json)、[注册核验](registration-review.json)、[.gitmodules差异](gitmodules.diff)：正式路径ws/src/route_map_server，分支route_map_server_sim_feature，HEAD为41d39299a6b898b3c750e9a8b152688ed59aa501，origin为公司正式URL；Git管理目录为A专属管理区modules/route_map_server，无对象共享、alternates或指向pending的源码链接。原六gitlink不变，本地配置只增加submodule.route_map_server.active/url两键。

原23文件目录已完整移动到before-active-route-map-server/，新目录的23文件字节和权限均与原目录相同。父库暂存区的23个普通文件删除与新增一个160000 gitlink是所有权转换；源码没有丢失，仍实际存在于正式子模块且有原目录备份。父库HEAD保持9d3d3017，未提交或推送；其他模块的既有未提交状态保持。

[构建命令](build-command.json)、[原始构建日志](build-01.log)、[结果](build-result.json)：活动ws仅route_map_server构建成功，17.221秒；原CMake BUILD_TESTING提示和同名underlay警告保留，不改依赖/配置绕过。随后[测试命令](test-command.json)、[原始测试日志](test-01.log)、[结果](test-result.json)完成1.769秒的原两目标测试：route_map_test 3例、map_server_test 1例，均0失败/错误；[XML1](test-results/route_map_test.gtest.xml)、[XML2](test-results/map_server_test.gtest.xml)。执行前已有XML/CTest日志保存在before-test-results/及[清单](before-test-results.json)，不覆盖历史失败证据。

[安装与最终核验](verification.json)、[动态依赖](installed-ldd.txt)确认安装入口来自本工程ws/install，程序解析为本工程ws/build/route_map_server/route_map_server，依赖无缺失且用户目录下依赖均属于本工程；CMake源路径为正式ws子模块。23个Git对象/正式文件/恢复目录内容相同，384项原运行冻结文件均未改变；新子库干净，域189无残留。构建测试累计18.990秒，核查时增长128348字节，未超预算。只在上述范围未发现新增问题，未运行CARLA/GP/平台切图，不外推完整ET9通过。

日常地图开发、提交、推送现在在ws/src/route_map_server进行；pending仅保留来源，不再作为正式开发入口。M1已由用户报告发布，本次没有新地图源码提交；尚未发布的是父库第七gitlink组合。需按最终父库交付范围另行确认提交，不使用git add .混入其他未提交资料。

[收尾自审与资料分类](final-review.json)核对文档入口、精确暂存集合、原六gitlink、23文件恢复材料和活动地图不变；列出随工程携带、小型本机恢复与可重建过程资料。后续M3加载/GP真实消费方案已登记并发出直接确认，尚未创建采集脚本或启动整车；不混入本批已完成结论。
