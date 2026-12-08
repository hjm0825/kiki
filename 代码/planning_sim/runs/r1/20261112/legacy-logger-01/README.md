# R1-LEGACY-LOGGER-20261112-01

用户2026-11-12明确要求恢复旧ld_logger_msgs、仅调整GP以使用旧消息DEB，并重新提交Git。沿用用户自行push；不执行远端推送。所属planning_sim，前批R1代码与测试不删除、不覆写。

## 修改前方案与授权

详细模块记录：[实施记录](../../../../docs/内环/阶段/R/R1-全局规划优化/实施与验证.md)。messages当前8bef155、GP当前79fa7be，两子库工作树清洁；主库2507ae5d3有先前无关修改，保持。暂存输入区与隔离标记存在，资料库绑定沿此前用户确认不变。

- R1-COMPAT-MSG-01：将8bef155的5文件恢复到b103d07，移除本次新增的顶层CMakeLists.txt/package.xml，恢复旧make.sh、公共打包工具及说明。原因：公共消息不可随GP升级。消息定义不变，恢复通过前后Git树比较核验；采用新增恢复提交，不重写历史。
- R1-COMPAT-GP-01：route_planner/make.sh及planning_fault/make.sh改用GP自带打包入口，新增GP专用打包工具/使用说明/必要测试。只构建GP两个包，使用已安装依赖，或用户明确指定的原DEB作为隔离构建依赖；从真实包身份生成依赖，不附加GP批次版本。保留诊断ON/OFF、单GP DEB、3.0.3、源码包恢复、无系统安装与不覆盖旧产物约束；不改算法/消息定义。不要求messages工具升级。
- R1-COMPAT-ROOT-01：补原消息脚本构建、旧消息DEB+新GP双模式验证及记录，更新测试报告/部署入口/模块摘要，提交子库与主库指针。旧R1制品记录为被替代，原证据保持。

本批已获用户明确授权。验证重点：原脚本产物版本2.0.0、实际头/库被新GP编译和运行使用、GP DEB依赖可由该包满足、诊断OFF仍发布中文故障且事件不刷屏、R1既有回归。未取得真实车端DEB时仅声明原脚本本机重建兼容；不替代ARM/系统安装验收。风险为旧包缺元数据/库路径或接口不匹配，出现则失败并记录，不靠伪造包版本或修改消息补齐。恢复依据为以上提交和精确差异。

## 证据与生命周期

本批小型报告/输入/脚本/结果随版本保留；原旧消息源码快照、DEB、解包、build/install为可重建本机过程资料，任务和回退期结束后审查，未获授权不删除/迁移。单构建上限1800秒、并发2，单探针180秒，批次20GiB上限，超限停止。主库其他未提交修改不纳入。

## 结果

**本机旧消息兼容验证通过**，见[结构化结果](summary.json)。messages工作树逐字节恢复到b103d07；GP原R1的17个功能文件哈希不变，仅调整两个make入口、新增自带打包工具/说明及4项边界测试。[源码复核](source-review.json)、[GP修改文件](gp-final-files.json)。

- 原消息包：原脚本实际生成 `ros-humble-leador-ld-logger-msgs 2.0.0`；[原构建日志](old-logger-build-01.log)。未改消息、脚本、模板；缺tree仅影响目录打印，DEB独立检查与真实C++消费通过。原Python字段from限制保持。
- OFF：[56项GP单测及25项节点检查](off-result-02b.json)，[单测日志](off-tests-02b.log)、[节点结果](off-node-02b/result.json)、[真实库解析](off-ldd-02b.txt)。
- ON：[56项GP单测及25项节点检查](on-result-02.json)，[单测日志](on-tests-02.log)、[节点结果](on-node-02/result.json)、[真实库解析](on-ldd-02.txt)。未重编/重跑公共module_diagnostics库26项，不将旧82项充作本次结果。
- 两模式GP仅包含route_planner/planning_fault，日志包依赖为 `ros-humble-leador-ld-logger-msgs (>= 2.0.0)`，不含r1.1依赖锁。其余依赖使用已有ET10 DEB，不要求随GP更新。34个日志消息头/库/定义文件与原DEB解包负载一致；实际ldd指向旧消息库，真实订阅收到故障，OFF发布及心跳去重均通过。
- [4项打包边界](packaging-boundary-tests.log)通过，覆盖非法模式、版本不符、输出覆盖和源码覆盖拒绝。该测试文件在制品构建后新增，不影响已测生产文件；源包恢复测试使用构建时源码包，生产打包4文件与当前一致。
- [独立源码包恢复](restore-command.json)：新flat目录没有messages源码/打包工具，使用旧DEB依赖、不开诊断环境变量，默认OFF生成GP DEB通过，[日志](restore-build.log)。原工程未隐藏，不宣称异机/原工程不可访问验证。

### 前序失败与修订

`off-build-01.log`：打包工具漏建解包父目录，已修复后生成off-02/on-02最终制品。`off-consumer-02.log`：验证脚本把系统PCL路径误重定位，改为仅重定位解包中存在的路径；生产GP不因此修改，使用同一off-02 DEB在新02b验证目录通过。失败原件保留，不修改输入掩盖功能失败。

### 复现与交付

实际源码快照为source-02，最终GP产物在off-02/on-02，旧消息产物在old-logger/ws/build_out/debs。构建及输入记录见[OFF旧包身份](off-inputs.json)、[ON旧包身份](on-inputs.json)、[build-gp.py](build-gp.py)、[verify-gp.py](verify-gp.py)。两个脚本现默认使用当前工程GP源码，选择新数字trial以保留旧证据；可指定build-gp.py的--source-root复核已有源码快照。复现须先取得清单中的依赖DEB或按原脚本重建，核对SHA256；这些本机二进制不随Git携带。也可直接按[GP自带说明](../../../../ws/src/global_path_planner/route_planner/tools/README.md)使用明确提供的旧DEB/已安装依赖构建，不依赖本批目录。

所有制品为本机amd64，实际系统安装、ARM和车端特定旧DEB组合待验；活动ws/install未更新。主库保留之前无关未提交改动，本批提交状态见下文。


## Git提交范围（提交前登记）

用户已授权重新提交，本批采用新增提交，不改写上次历史；push继续由用户执行。

- messages：精确恢复5路径到b103d07，提交后核对整树与该基线相同。
- GP：仅两个make入口及tools下的package_gp.py、README.md、test_package_gp.py，共5文件；功能17文件不变。
- 主库：子库指针、本批轻量证据/验证脚本、R1报告与模块/部署导航新条目。混合文档仅暂存本轮条目，不夹带既有文档搬移/源码或历史日志改动。
- 构建/安装/原DEB/新DEB/源码包/解包/源码快照共约222MiB原位保留、不纳入Git；实际逐条请求和JUnit等小型关键事实按精确清单保留。无系统安装、删除或push。

提交后子库编号在此补记；主库编号通过 `git log -1 --format=%H -- runs/r1/20261112/legacy-logger-01/README.md` 查询。

已本地提交：messages `b8477f551cfbceb2b2265d8890e1cdb726b9fa77`（整树与b103d07相同），GP `7b5b67c2517ca98606e1f53f8afffd533650f073`；两子库工作树干净。py_compile生成的单个缓存原样移到本批gp-generated-pycache，仅本机过程数据、不入Git。主库本提交纳入[精确清单](git-inventory.json)中的R1修订条目及子库指针，其他既有改动保持；未push。
