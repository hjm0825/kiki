# ET9 D4-R05：逐点路宽输入修复

2026-11-09，planning_sim，ET9-MB-WIDTH-20261109-01。**move_base 到 LD 的逐点路宽转换已修复并完成单包构建、节点回归；B04 整车未重跑，窄道功能仍待验证。** 用户明确允许直接修复并要求按约定记录；源码前已登记[逐模块方案](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md#d4-r05逐点路宽转换修复2026-11-09)。[修改前身份与授权](preflight.json)，原 R04 失败在[原报告](../b04-runtime-03/README.md)保留。

## 变更与原因

move_base_sim_feature@17c9978c2c0d66967314ef6bdbad445277d1d516 原工作树仅未跟踪 test/__pycache__/；未处理该已有缓存。变更三份原文件 src/move_base.cpp、include/move_base/move_base.h、CMakeLists.txt，新增 test/road_width_conversion_test.cpp；[原文件diff](move_base.diff)、[四文件与安装身份](source-install-review.json)。

真实合并位于 move_base::reconfigure_path 调用 create_curve_path 之后，保留逐点18/3/18；先前“GP合并”的解释不准确，在这里更正。修复两处LD转换共用逐点取值规则：有效数组优先于整曲线limit；边界按每点宽度偏移；当前位置路宽按同次车辆位置在当前curve匹配最近点，s按展平全局路径累积，等距重复端点取较窄观察。曲线级边界标量仍表示首点摘要，沿程变化由完整折线传递。有效单侧0车道保留；缺失数组沿用原limit/默认兼容；非空错长、非有限/非正车道宽、总车道为0及坏坐标显式无效，不发布部分边界。原曲线合并、LD/LP算法、消息格式、地图和场景均未改。

## 验证与限制

[执行命令](commands.json)、[结构化结果](verification.json)。

- 原版新增回归实际失败，退出1：`merged route lost per-point left width`，见[test-before.log](test-before.log)。这是修改前故障复现，不是后验假设。
- 首次修复构建退出2，原因为新增测试三处常量漏写命名空间限定；[失败日志](build-after.log)及build-after-log保留。修正测试限定后[单包构建成功](build-after-02.log)，16.3秒，未改变测试断言或生产范围。
- [8个CTest目标全部通过](ctest.log)，109.12秒；包括新增转换、原桥接启停（安装二进制）、重规划、五组诊断回归。[详细输出](ctest-details.log)。新增9组断言覆盖宽窄宽几何、随车匹配/s、旋转/不对称及0侧、旧limit/默认兼容、跨curve累计、重合端点、空/错长/NaN等拒绝、实际create/reconfigure/merge、实际publisher到ROS订阅读回。
- 构建/安装node与core分别逐字节SHA256一致。原388项冻结源码仅计划内3项改变，新增测试另记；其余385项、父暂存、七个子模块提交保持。未提交/推送。
- ROS测试在本地隔离域209执行；未启动CARLA、未切地图或运行车辆任务。B01活动选择和停机会话保持。上述通过只覆盖输入转换和本批回归，**不证明LD正确识别/通过/退出窄道**。B04下一步需用已有可加载场景实测；B02/B03失败及B05未测不改变。最近点匹配受当前curve约束，密集重叠道路的拓扑歧义未额外扩展测试。

## 记录与保留

before/ 为3份修改前原文件，恢复依据为模块HEAD和本批差异；不自动reset/revert。报告/测试/命令/身份/差异和必要验证日志随工程保留；before保留至本批修复验收、争议与回退需求结束后审查。build-*-log、ros-before、ros-tests及ws构建产物是可重建过程数据，当前保留，不迁移、不自动删除；旧R04原始失败未改写。最终入口检查见final-review.json。
