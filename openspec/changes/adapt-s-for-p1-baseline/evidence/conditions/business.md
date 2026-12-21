# 9.6–9.10 业务与恢复条件核对

[已确认原表](../../../design-p2-planning/review/stage-3/plan.md#s05-traffic)的 SHA-256 为 `41790fd5b4aeb3ffde1b684e5c5b7b91d31398abc74432483b6c2c355c563dd5`。[生成器](../../../../../S/tools/tad_sim/conditions_business.py)只生成计划条件。以下结果不代表场景已部署、能力可用、用例实际触发或算法通过。运行时仍须冻结对应地图、业务版本和动作编排，保留实际输入及必要回执。

| 条款 | 按原表行序的组数 | 合计 | 核验重点 |
| --- | --- | ---: | --- |
| Q23 | 10、8、6、8、10、8、10、8 | 68 | 每个入口 34 组。区外 1.5 m 和 1.6 m 对应 2.25 m² 和 2.56 m²。保留 A → B → A 的单次访问顺序、重放原文、独立停因、区域及全局信号顺序 |
| Q24 | 5、12、10、6、6、4、4 | 47 | 用整数毫米构造四个阈值和上下各 1 mm。0.350 m 对照上限为 0.1 m/s。左右各一组 0.04 m 须核对明确停车和实测停稳。超过 1 m 仅解除月台限制 |
| Q25 | 5、10、12、6、6、6、4、4 | 53 | 主车生效区域、检测轮廓、目标纳入和排除独立。3 m 等号留给实际判定，禁止绕障保留绕行空间，核对占用与再入重新计时 |
| Q26 | 6、5、5、5、8、6、5、4、4 | 48 | 候选从实际停车位置核实可达。两项前提均满足后起算 10 s，前后各 50 ms 与同一步顺序单列。候选变化使旧授权失效，任务变化保留封路，关机清除生效记录并保留历史 |
| Q27 | 6、12、6、8、6、6、6、8、6、4 | 68 | 区分定位受理、回执与新定位可用性。按实速绝对值及持续时长核对停稳。区分断流恢复、服务上线、本次人工确认、人工复位与实际恢复运动 |

Q23 中 A、B 为业务区域引用，发送时用冻结的区域编号，重放保留首次原文与时间戳。P1 不可表达的访问及身份字段只能列作 S 附注。持续至应答用 100 ms 发送间隔，与同组其他发送方式一致。周期发送的停止条件和自定义检测多边形的具体坐标尚需随运行场景固定，原表未指定。Q24 的 A、B 表示月台标识相同或不同。Q27 入区按室外进入室内编排，紧急事件为模拟输入。各组的对照要求不改变冻结参数，不作为用户审定门限。

## 离线复验

在仓库根目录执行。独立[测试](../../../../../S/tools/tad_sim/test_conditions_business.py)直接读取原表 42 行逐项比对条款、分组、类型、用例和来源行号，另核对各专项参数组合。6 项通过。重复生成得到 284 个唯一输入摘要，原始条件列表摘要为 `82397a932a3d5d2c9537335e5d1aa58f70c4ac235a869919ec5f9b257a7662df`。首次分段写入生成器时新增段出现空字节，未能导入。整文件重写后下列两项复验均通过。

```bash
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B -m pytest -q -p no:cacheprovider S/tools/tad_sim/test_conditions_business.py --disable-warnings --tb=short
PYTHONPATH=S:S/maps:S/tools/tad_sim S/venv/bin/python -B - <<'PY'
from collections import Counter
from condition_index import ROOT, SOURCE, indexed, source_index, digest
from conditions_business import rows
lines = source_index((ROOT/SOURCE).read_bytes())
a = list(indexed(rows(), lines))
assert a == list(indexed(rows(), lines))
assert len(a) == len({r['input_digest'] for r in a}) == 284
print(digest(list(rows())))
print(Counter(r['category'] for r in a))
PY
```
