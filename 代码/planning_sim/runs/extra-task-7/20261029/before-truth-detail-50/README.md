# ET7 检查点50：当前runtime停顿的有界调用定位

所属planning_sim，fearture，96f17bb＋45地图定位＋49记录器绑定。前序[48失败](../dynamic-safety-48/README.md)、[49修复](../recorder-binding-49/README.md)。48第287帧真实0.553256秒，其中BEFORE_TRUTH0.519618秒，已有聚合只定位到调用组，不能唯一归因world.tick/GPU/日志/动态actor RPC。

计划在原BEFORE_TRUTH计时聚合内附有界嵌套明细，分别包围motion before_tick、控制门、ego控制写/读、变化日志、world.tick、snapshot、障碍编辑、motion after_tick、clock发布。原主phase名、分区、24行上限和历史语义保持；嵌套单份≤24段，在同次tick局部对象中结束后附入只读timing证据。新明细标有效/不可观测，不从时间相关性推断唯一根因。不改变调用顺序/参数/业务锁/门/输入输出、CARLA行为、恢复能力或阈值，不新增线程/进程/依赖。修改前副本before，旧失败原始数据不重写。

验证：剥除观察表达式后的实际_tick AST等价；计时分区/容量/异常隔离、实际truth原异常/输出与定向回归，再全适配器和受影响构建；安装后复用48相同条件进行有界重现，原停稳持续判据不变。若出现停顿，关联新源内明细及被动线程采样（若必要且单独登记），先缩小问题面；未复现不宣称修复。

范围尚在独立设计审查，未运行；脚本/轻量报告随工程，原始运行≤单会话10分钟、采集≤512MiB，具体运行前登记。原始失败/争议保留到ET7验收与回退结束，2026-11-29复查。不清理/迁移/Git提交推送。

实施后定向53项通过（targeted.xml），包含8个实际_tick受控I/O组合验证WORLD_TICK/原异常和observer失效，另1个附加明细失败隔离；原truth方法/控制门测试保留。business-ast-equivalence.json证明仅剥除TickTiming表达式后_tick业务AST相同，不代表零时间开销。timer-cost.json孤立10000轮：原parent中位13.041us、新parent+detail24.345us，新增约11.304us；新p99 28.878us。实际运行总开销另核。

新before_truth_detail是原BEFORE_TRUTH父分区内部的只读子分区，不与父CPU/墙钟重复相加；原主段名/含义不变。10子段名称明确包含控制构建、锁等待、snapshot验证、障碍编辑与时钟准备，不把段名当作单一RPC根因。原始48主段数据仍按旧版本可独立解释。

运行前复核：819完整适配器回归通过（regression.xml，22.56秒），独立源码/测试review无阻断。运行探针与外层沿用48已审查版本，仅外层批次标识改为50（probe-fingerprints.json），新证据在50/fault-01；不覆盖48、不放宽任何持续停稳/身份/时序门。49修复后的首个真实motion归档须核当前A project_root源码hash/包spec。source-before.json冻结当前852源码；本次单场最大10分钟（原外层边界），正常stop无论探针成功失败均执行，失败后不自动进入recovery。新明细采集通过只表示定位能力，48当前时序阻断保持直到有解释和所需重验。

实际重现：fault-01会话startup-20261029-122919持续停稳检查失败；第293帧耗时0.548039秒，其中MOTION_AFTER_TICK为0.544050秒（线程CPU1.565ms），WORLD_TICK为2.663ms。timing-audit.json核32份有效分区、303源帧及单份慢帧，父子分区包含关系和加和通过；不能唯一归因getter或DDS。所有9进程实例退出、registry空、源码冻结未变化。原失败保留，不进入恢复验收。下一步[51四段定位](../motion-after-detail-51/README.md)。
