# ET8-LP-COLLISION-COST-20261105

用户已确认的LP碰撞计算优化，2026-11-05，所属planning_sim。上级权威入口为[恢复报告](../README.md)，具体授权/修改范围为[模块记录](../../../../../docs/内环/模块/模块修改记录.md)。本批已按批准范围实施并停止扩改；方法通过，原生停车仍失败，ET8未验收。

修改前状态、文件副本与不存在项见[before/manifest.json](before/manifest.json)；本批差异见[implementation.diff](implementation.diff)。仅LP碰撞计算与对应方法测试/接入，旧改动保留，不提交推送。

[fixture-manifest.json](fixture-manifest.json)绑定static07原始bag中的同stamp24.326072022栅格/PlanningInput/PlanningResult与序列化SHA256。recorded-input.txt是把最近300点转换到base_link的派生代表性输入，不冒充函数内部精确采样快照；同一输入用于前后对比。环境变量ET8_COLLISION_FIXTURE显式指定文件，不写死开发机路径；常规测试无此变量时运行109组合合成用例，不隐式读取外部runs。

[原版测试](baseline-test.log)在生产源码修改前完成：108合成比较和24录包派生比较均一致；真实输入24组双方法总耗时16.437ms，测试参考累计15.487ms，其中全图清零4.094ms、求交/求和8.514ms，占参考约81%。这些是离线方法测量，不证明整周期耗时全部来自此处；完整运行仍需原场景验证。

优化保留同一整数XY2map/clamp、采样起点/步长10、方向跳过、四角轮廓和sum>250，改在足迹整数包围区域内清零/绘制/求交/求和。整条路径仍逐轮廓独立绘制形成并集，不一次draw所有轮廓造成重叠挖空。共享栅格锁和首碰撞索引/足迹诊断发布保留，未改候选、几何、安全门或线程调度。

[三场景计划](plan.json)与probe-static-08.py仅恢复原bypass用例，随后既有合法九方块/清障恢复；无其它采集行为更改。运行需既有ROS环境及PYTHONPATH指向implementation-01的physical_clearance。状态/证据将于检查点追加。

保留分类：轻量报告/测试源码随工程，原始失败及对比日志、代表性输入是本缺陷关键证据，未解决及回退需求未结束前保留；before只作精确修改恢复，无自动删除。原始bag保持log位置，不复制整包；构建产物可按源码重建，不作为唯一恢复副本。总日志50MiB，单轮运行900秒/10GiB，失败按批准停止条件停止扩改。


## 方法验证检查点

原生产方法基线和优化后全图参考比较通过。优化后完整三目标回归通过（25.40秒），见optimized-tests.log/optimized-tests-details.log；独立复审建议的“两个重复足迹、唯一障碍位于交集”用例已补入，overlap-test.log记录109个合成比较及真实输入两种宽度各12次重复全部通过，明确断言首碰撞索引0且整路径碰撞为真。24次重复不是24份独立录包输入。

[方法对比](method-comparison.json)首轮优化双方法总4.659ms，对原版16.437ms约3.53倍；补重叠后复测同一录包输入5.253ms，约3.13倍。此结果只支持方法计算减少，不证明全链路停车延迟已修复。构建/安装均通过，[源及安装身份](source-installed-before-runtime.json)记录生产和测试SHA256，安装可执行文件与构建目标同字节。

独立只读审阅未发现ROI平移/裁剪/重叠/阈值/首碰撞索引改变；旧scratch矩阵无其它读取消费者，未借此删除字段或扩大清理。按批准范围启动static-08唯一三场景重验，运行期间源码冻结；结果尚待因果复核。原static-07失败证据保留。


## static-08最终结果：优化实现通过方法验证，原生停车仍失败

[本批结果](result.json)及[原始运行汇总](static-08/result.json)：一轮三场景执行完成，source_unchanged=true、stop返回0、registry_empty=true，运行前后生产/测试/安装指纹均未变。没有启动第二轮或追加生产修改。

- 绕障自然SUCCEEDED，整车通过，采样最小bbox间距0.806240m，最大CTE0.399079m，终点位置误差0.017303m。原aggregate仍因通用obstacle_stop要求cancel而报terminal_semantics失败，原值保留，沿既定绕障专用判据复核，不改为原aggregate PASS。
- 阻断保持1.200000018秒、取消CANCELED，原录制门PASS；但[原始bag全点速度因果审查](static-08/native-stop-causal-review.json)判FAIL_NATIVE_INITIAL_STOP。sim105.070793668运动速度0.574842m/s时先出现stale_trajectory；上一条stamp104.470793659的300点速度仍0.498479..1.0m/s；第一条完整300点全零轨迹到106.670793692，晚1.600000024秒。平台保护仍补偿原生零输出延迟，不能算原生阻断制停通过。
- 清障恢复自然SUCCEEDED，终点位置误差0.024299m、CTE最大0.020583m；实际注入新链帧443，原禁用开关未改变。三场均碰撞0、丢记录0、writer_error空。

原始事实在log/startup-20261105-130209，任务/完整bag定位由case文件和result.json给出，继续保留关键失败。规划日志中阻断搜索仍有连续5次0.687–0.704秒，虽原生零轨迹相对stale延迟从上轮7.55秒变为本轮1.60秒，单次对比不足归因或证明稳态改善；ROI离线方法性能改善没有解决整体验收问题。

本批按批准停止条件停止扩改，ROI实现保持未提交现状，未自动回退或修改候选、回调调度、MB、阈值；其等价测试与独立审阅结论保留，不能视为最终修复。下一步需要单独定位剩余候选搜索/调度耗时后确定新的修改面，不能在本授权内继续扩大。ET8仍NOT_ACCEPTED，最终提交组合、独立恢复及远端发布亦未完成。没有因此推进ET9。

## 后续只读发现：实际构建没有启用编译优化

本批结束后只读核对发现LP生产和candidate目标的CXX_FLAGS均无-O选项，CMAKE_BUILD_TYPE为空；而模块现有make.sh:120显式选择Release。见[build-profile-review.json](build-profile-review.json)。没有执行该make.sh（含打包/清理），没有更改构建缓存/源码或重启仿真。此差异可能放大候选搜索成本，但未做同源优化构建对照，不宣称唯一根因。建议下一批先纠正可恢复的模块构建配置，再验证，不直接扩大搜索算法或线程改动。方案另列ET8-LP-BUILD-PROFILE-20261105，待用户确认。
