# R1-INTERFACE-POLICY-20261112-01

所属planning_sim。2026-11-12用户确认落实接口对齐/兼容治理，并明确选择：GP DEB完全恢复原版，不写Depends，安装时不检查依赖包或版本，由部署方自行准备运行依赖；CMake编译依赖保留，公共消息不改。沿此前安排仅本地提交，push由用户执行。

## 修改前方案、授权与恢复

- R1-POLICY-ROOT-01：主库fearture@250ee4799，既有文档整理等修改保持。AGENTS.md新增接口/部署兼容规则；PROJECT_CONTRACT.example.md增加使用范围/兼容组合/升级联动/用户确认登记项；正式本机契约同步本项目决定；更新R1记录、测试报告、部署和模块摘要。原因：不能将技术上可一起升级视为部署允许一起升级，消息定义、模块使用及打包检查均须提前讨论。采用增补、不大幅重写；Git原文为恢复点。用户已明确授权规则及本次GP策略。
- R1-POLICY-GP-01：GP route_planner_sim_feature@7b5b67c，工作树清洁。修改route_planner/tools/package_gp.py及README：移除自动推导/写入Depends与版本门槛，保留依赖输入身份、编译查找、真实库解析、架构/输出保护和单GP两ROS包交付。收据明确安装依赖为空及部署方准备策略，DEB修订r1.3区分旧制品，ROS版本3.0.3不变。测试入口test_package_gp.py沿用4项边界；通过真实双模式DEB核验无Depends并运行旧消息组合。算法、消息接口、CMake依赖不改。
- messages：当前b8477f5，已恢复b103d07原树，本次不修改、不新建提交。

风险/边界：无Depends意味着APT/dpkg不会为GP自动检查或安装运行依赖，安装成功不保证依赖齐全或运行成功。部署必须按已确认环境准备依赖；不删除构建失败保护，不假装任意旧接口兼容。保留libc等动态库自身的真实加载要求；不新增安装脚本做等价检查。

验证：4项打包边界、OFF/ON实际构建；直接读DEB control确认无Depends/Pre-Depends及无安装脚本；原logger2.0.0头/库不变、真实节点故障发布；原R1功能源码哈希保持。范围仅amd64隔离解包，无系统安装/ARM/整车。旧失败与r1.1/r1.2证据原位保留。小型报告/脚本/结果随版本；build/install/DEB/解包仅本机，批次20GiB、单构建1800秒/2并发、节点180秒，结束及回退需求完成后审查，不自动删除/迁移。

## 结果

**本机范围已验证通过**，当前GP为3.0.3-r1.3.off/on；[结果汇总](summary.json)。

- 实际OFF/ON DEB的control均没有Depends/Pre-Depends：[OFF原文](off-control-01.txt)、[ON原文](on-control-01.txt)。解出的控制目录只有control，无preinst/postinst等安装检查脚本；保留既有单GP合包所需Provides/Conflicts/Replaces。
- OFF：[56项GP单测+25项节点验证](off-result-01.json)，[单测日志](off-tests-01.log)、[节点结果](off-node-01/result.json)。
- ON：[56项GP单测+25项节点验证](on-result-01.json)，[单测日志](on-tests-01.log)、[节点结果](on-node-01/result.json)。未重跑公共诊断26项，不能将上一版本82项当作本次测试数。
- [4项打包边界](packaging-boundary-tests.log)通过。两个模式真实C++ SDK编译、旧logger2.0.0实际库加载与中文故障订阅通过，34个消息头/库/定义文件与旧DEB一致，单事件/心跳行为保持。节点记录里保留每请求响应及原日志。
- [源码复核](source-review.json)：原R1的17个功能源码未变、消息整树仍等于b103d07；仅GP打包工具与说明2文件修改，[文件哈希](gp-final-files.json)与两构建回执一致。包版本读取只作构建来源记录，不产生安装最低版本。
- AGENTS第4.1节及契约模板7.1节已实际增加规则/登记项，正式本机契约同步当前决定；已审阅增补diff，没有覆盖原规则或把项目事实硬编码进通用模板。

## 经验复盘

首次按统一构建批次给GP生成精确依赖版本，使原消息包即使接口相同也无法满足安装约束；后续改成>=实际构建版本，仍未经部署必要性证明就引入最低版本。根因是把技术上可一起升级误当成部署上允许一起升级，也混淆了构建来源版本与最低兼容版本。

本次先向用户明确“不写Depends”和“只取消版本限制”的不同安装行为，由用户选择完全不写Depends后实施。以后新增消息、修改已有接口、模块新增接口使用/解释/检查、构建安装依赖与版本门槛，均先核对实际使用方及仿真/实车范围，记录保留组合、升级联动和依据，再按已确认范围修改。真实不兼容不能靠删除检查来掩盖；兼容验证必须针对用户保留的旧组合。

## 复现与保留

使用[构建脚本](build-gp.py)、[验证脚本](verify-gp.py)，输入沿[OFF清单](off-inputs.json)/[ON清单](on-inputs.json)复用此前旧DEB。选择新的数字trial保留本批结果，先取得并核验清单中的依赖文件；这些DEB在本机保留，不随Git携带。直接交付时沿[GP自身入口](../../../../ws/src/global_path_planner/route_planner/tools/README.md)构建，不依赖本批快照。新二进制位于off-01/on-01，旧r1.1/r1.2制品保留历史身份，不作为当前安装策略。

本批约152MiB低于20GiB；构建/安装/依赖解包/DEB/源码包仅本机可重建过程数据，其余小型结果、脚本、输入及JUnit按Git精确清单保留。未执行系统安装、ARM、整车或新增源码换目录恢复验证；上批r1.2恢复结果保持原版本范围。活动ws/install未更新，未删除旧证据。



## Git提交（修改前登记及边界）

沿前述本地提交授权，GP本次只提交tools/package_gp.py与tools/README.md两个文件；messages无改动/无新提交。主库提交AGENTS、契约模板及本轮R1文档新条目、小型证据和GP指针；旧文档整理等无关改动仍留在工作区。正式PROJECT_CONTRACT.md为本机忽略文件，不入Git；可携带事实由本报告与模板承接。精确清单在git-inventory.json；不纳入构建、DEB、依赖解包或源码包，不清理旧证据，不push。

GP已本地提交 `4b0fd7519fd93d05da7dbb42fea8d418acf70830`，messages仍为原恢复提交b8477f5，未新增修改。主库本提交范围见[精确清单](git-inventory.json)，提交号通过 `git log -1 --format=%H -- runs/r1/20261112/interface-policy-01/README.md` 查询。未push，其他未提交改动保持。
