# ET9-GP-PACK-20261116-01

状态：已实施，本机amd64默认路径/重复覆盖/双模式验证通过；现场ARM待验证。

[逐模块方案](../../../../docs/内环/阶段/E/ET9/全局规划诊断开关兼容修复.md#et9-gp-pack-20261116恢复旧交付路径和重复构建修改前登记)。本批为planning_sim ET9构建交付补充，不代表现场ARM验收。路径基准为工程根；数据边界见方案。

## 实施与验证入口

实际修改仅GP的tools/package_gp.py、tools/test_package_gp.py和tools/README.md，规划/诊断业务源码及公共messages不变。[源码身份](source-identity.json)、[差异](gp-change.patch)。旧脚本来源和规则以修改前方案为准。

[11项边界测试](boundary-tests-01.log)通过：旧ARM64文件名/默认嵌套源码路径、旧默认输出接续、两次自定义工作目录清理、其它包文件保留、输入DEB/源祖先/符号链接保护和并发锁拒绝，以及原非法参数保护。仅文件名纯函数测试采用arm64字符串，真实构建为本机amd64，不冒充ARM验证。

[真实验证脚本](verify-layout.py)复制本次GP两源码包到本批workspace/src/planning/global_path_planner，依赖复用[上一批OFF清单](../gp-diagnostics-boundary-01/off-inputs.json)和[ON清单](../gp-diagnostics-boundary-01/on-inputs.json)，逐项核SHA256；直接调用真实make.sh，不传--output-root，从不同cwd运行。off1先放入旧gp-r1.3-off/log以验证无归属标记的默认旧目录可直接重建；off2同命令重复并核对所有工作目录标记被清理，正式DEB inode被新文件替换，共享目录other-package.keep保持；failure故意重复依赖使生产工具拒绝输入并核验上一次正式三文件SHA256保持；on最后切换模式，确认同名文件覆盖及实际诊断符号存在。

复现顺序：从工程根运行本脚本的off1、off2、failure、on参数，各次终端原始输出保存到本批同名.log；off1只在新的独立批次运行，避免覆盖此处过程证据。每次构建1800秒上限、2并发。workspace内部构建和日志是用户授权的测试覆盖目标，外层off1/off2/failure/on.log及各次result/receipt另存，失败不被后来成功覆盖。

数据分类：小型方案/报告/脚本/result/receipt/输入引用与必要外层日志随工程保留；workspace源码副本/依赖解包/build/install/DEB/源码压缩包属于本机可重建验证产物，保留至本次复核和恢复需求结束后审查，不迁移/归档/清理历史批次。旧源码原件及旧成功DEB只引用，不修改。预算2GiB；不系统安装、不更新活动ws/install、不提交push。

## 最终审查补充

第一次实现的11项边界和off1/off2/failure/on真实验证均通过。自审发现默认与显式选择同一工作目录时应共享工作锁，最终实现同时锁定工作目录与交付根；补充对应回归后[12项边界测试](boundary-tests-02.log)通过。此处仍属原“并发不相互覆盖”方案范围，没有新增接口/服务。最终两模式重新打包为off-final/on-final，使最终源码回执完全对应；早期source-identity-initial.json和gp-change-initial.patch保留原时点，不覆盖早期成功记录。

发布说明：文件名恢复旧规则，DEB内部版本仍含r1.3.off/on，避免未经要求改变包版本语义。编译/校验阶段失败保留上一次成功交付；正式文件逐个以原子替换发布，DEB最后替换，不宣称三个文件构成跨文件事务。这里没有自动系统安装或运行中热替换。

## 最终结果

[结构化汇总](summary.json)：12项边界测试通过；真实默认OFF连续构建off1/off2通过，重复依赖被拒绝时旧正式制品保持，ON同名覆盖通过；最终锁边界修订后off-final/on-final再次真实构建成功，两份最终回执逐文件匹配当前活动源码。最终模式ON的DEB与源码包位于workspace/build_out/debs和pkg_release，属于本机验证制品，不是ARM车端交付。

- [OFF最终结果](off-final-result.json) / [回执](off-final-receipt.json) / [构建日志](off-final.log)：旧communication_msgs没有GlobalPlannerFault扩展仍构建成功，符号检查无该类型；同名DEB实际替换，六工作目录旧标记消失，共享其它包标记不变。
- [ON最终结果](on-final-result.json) / [回执](on-final-receipt.json) / [构建日志](on-final.log)：同一旧版命名路径输出，内部版本3.0.3-r1.3.on和GlobalPlannerFault符号保持。
- [初版重复构建](off2-result.json)与[失败保护](failure-result.json)保留原始结果；失败是预期非法依赖拒绝，不是编译通过。旧build/log被授权覆盖，但外层每次日志保留。
- 实际DEB仍仅包含route_planner/planning_fault，control无Depends/Pre-Depends，真实架构amd64。算法、故障处理、心跳和logger源码均未改变；本轮不重跑已通过的56单测/25节点，更不冒称本轮运行过这些测试。
- 自审最终diff及源码身份通过；未改公共messages或pending原件，未系统安装、更新活动install、Git提交或push。清理仅本批测试复制品的授权工作目录，以及本轮直接import生成的一个可重建pyc，后者身份和处置见[记录](process-data-disposition.json)。其它历史资料保持。

本批约95M，低于2GiB预算。当前实现与用户两项要求一致，已执行的构建/覆盖/拒绝检查范围内未发现新增问题；实际ARM现场仍需同步源码后编译确认。

[最终自审](review.json)：本批报告/方案文件引用可达，GP diff检查通过，仅三个预定工具/测试/说明文件变更；messages与pending GP保持干净。

## Git提交交付

用户已授权本轮本地提交，push由用户执行。[提交范围与结果](git-commit-record.md)。上文未提交为验证时点，当前以此记录及对应Git提交为准。
