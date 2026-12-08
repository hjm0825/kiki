# ET9 A批：地图候选适配与单包验证

2026-11-09用户已报告推送完成，候选HEAD及本地origin跟踪引用均为41d39299，23文件一致、候选干净；宿主再次实时查询仍TLS失败，独立远端取回未验证。[发布确认记录](m1-publication-confirmation.json)。M2本地独立对象副本注册建议已写入[模块方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)，待明确批准转换及远端待验边界，尚未改活动ws或父库gitlink。下方待用户发布为此前状态。

2026-11-09 M1本地固定完成：用户明确批准后，仅提交A批7文件到route_map_server_sim_feature，提交`41d39299a6b898b3c750e9a8b152688ed59aa501`，父提交`682f58851cb88159ce2ff86ea7c98eab7c2ec939`，说明“适配仿真地图加载与诊断”。候选干净，23个提交对象逐项读取均等于已测源码及活动ws；[提交前清单](m1-precommit.json)、[暂存对象核验](m1-index-review.json)、[最终提交核验](m1-commit-review.json)随本批长期保留。不重跑历史测试，不push、不转换父库gitlink，活动ws仍是普通目录；下方“未提交”按2026-11-06历史时点理解。

下一步由用户在公司内网发布精确提交：`git -C /home/leador/planning_sim-A/code_staging/pending/route_map_server push origin 41d39299a6b898b3c750e9a8b152688ed59aa501:refs/heads/route_map_server_sim_feature`。此处绝对路径仅为本机操作位置，不写入.gitmodules或作为正式依赖。发布后须核验远端固定提交可取，再确认父库同路径第七gitlink转换与新组合验证；不能把本地对象一致性当远端已发布。

2026-11-09只读远端查询：宿主ls-remote未取得分支引用，退出128，TLS握手失败；[命令/错误与范围](m1-remote-check.json)保留。不据此断言用户未push，也不声称远端已发布；等待用户发布结果/网络可访问的核验证据，不自动重试或改网络/凭据策略。[M2转换准备范围](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)已细化，尚未获批或实施。

所属工程：planning_sim。记录ID：ET9-RMS-ADAPT-20261106-01。日期：2026-11-06（Asia/Shanghai）。状态：A批候选适配及单包测试通过；ET9整体未验收。

权威修改方案：[ET9-RMS-ADAPT-20261105](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。需求、修改原因/范围/风险和恢复以该条为准，不复制另一套结论。

父库fearture@9d3d3017，已有未提交内容保持。候选code_staging/pending/route_map_server为route_map_server_sim_feature@682f58851cb88159ce2ff86ea7c98eab7c2ec939，实施前干净；7文件来源为当前ws对应文件，与父库HEAD字节一致。代码仍未提交，不修改活动ws、不转换gitlink、不push。

本目录相对工程根为runs/extra-task-9/20261106/rms-adapt-01；小型清单、差异、命令/测试摘要随工程保留。build/、install/、log/为可重建过程产物，保留至A批结果确认及回退需求审查，未经授权不删除、不外迁。原始失败日志不被后续结果覆盖。本批不创建或声称交付CARLA场景，不涉及真实车链运行。

Git边界：当前通用忽略规则没有覆盖本批build/install/log目录；这些目录仍为未跟踪过程产物，后续交付必须按精确小型证据清单暂存，禁止整目录git add。当前没有暂存、提交或新增忽略配置。source-manifest、candidate-adaptation.diff、命令与结果、顶层两份原始执行日志、test-results中的两份XML及本报告为本批拟随工程保留内容；verification.json含来源与用例详情。tmp/ros-log为本批过程数据，不作为单独交付源。

执行预算：总构建/测试10分钟、生成量2GiB；超限停止分析。单包显式源路径，依赖仅本工程ws/install与系统Humble。测试使用ROS_DOMAIN_ID=189、ROS_LOCALHOST_ONLY=1，执行前检查占用；不启动ROS daemon或第二套业务服务。验证范围为map_server_test、route_map_test，后续活动ws加载/切图/GP消费及第七子模块交付仍待执行。

## 实际结果与范围

- 用户明确批准后仅移植方案中的7文件；[来源清单](source-manifest.json)保留前后SHA256，[实际差异](candidate-adaptation.diff)可审阅。候选23个跟踪文件均与当前活动ws同字节，活动ws这23文件又均与父库HEAD同字节；候选恰好7个差异、无未跟踪文件。没有修改核心解析/路网算法和地图样本，没有重置用户资产。
- 初次沙箱环境初始化遇到系统ROS脚本读取拒绝，未在该环境构建测试；[环境记录](environment-sandbox-01.txt)保留。后经正常权限审查在宿主执行同批已批准验证，没有修改系统策略。
- [构建命令](build-command.txt)、[原始构建日志](build-01.log)、[构建结果](build-result.json)：成功，22.110秒。同名underlay提示来自活动ws已安装route_map_server；本次显式源路径、独立build/install，未覆盖活动安装。CMake源目录、依赖目录及安装目录已核对并保存在[复核摘要](verification.json)。stderr的BUILD_TESTING为原CMake消息，不是编译错误。
- [测试命令](test-command.txt)、[原始测试日志](test-01.log)、[测试结果](test-result.json)：两项目标均通过。route_map_test含3例（正常地图、空/坏输入、缺文件后加载及替换），map_server_test含1例（真实服务初始91节点、文件替换后27节点）。完整XML保存在[test-results/route_map_test.gtest.xml](test-results/route_map_test.gtest.xml)与[test-results/map_server_test.gtest.xml](test-results/map_server_test.gtest.xml)，共4例、0失败/错误；测试过程约2秒。
- 结束复核ROS域189无残留进程，生成量31,732,966字节（核查时点，约30.3MiB），未触发执行预算。候选git diff --check通过。新增证据和引用均归本批；不自动清理过程产物。

已解决的是候选缺少本平台既有参数、诊断、日志和可移植测试适配的问题；在本次两目标/4用例内未发现新增问题。未单独验收旧last_map部署、ET7完整诊断展示、GP消费、平台切图或CARLA运行，不能外推为全链等价。第七子模块尚未转换，无新提交或推送。恢复可从候选原提交取回7文件；未经确认不自动回退。

## 接续

按模块方案推进B批原生构建/测试（待具体确认），C批输入/诊断接线与场景启动/路径缺口仍待方案。地图候选本地提交、用户发布及父库gitlink转换另列精确清单取得授权后执行。小型结果与XML长期保留；build/install/log/tmp及ROS日志于A批结果确认、回退依赖结束后进入审查，不因测试通过自动删除。
