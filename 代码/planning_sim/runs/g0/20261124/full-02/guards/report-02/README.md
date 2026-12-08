# G0 守卫逐项实测

固定 GP 提交 `6e37572`。每行是一次独立请求或同组状态序列中的一步。表内 GP 编号来自旧日志事件，并与空路线响应同时比对。TSP 的数字为实际返回目标数。

| 用例 | 输入条件 | 对照预期 | OFF 实测 | ON 实测 |
|---|---|---|---|---|
| adjacent/connected | C 接入 S-C-B | SC,CB | [SC,CB](../guards-off-01/adjacent/trace.jsonl#L3) | [SC,CB](../guards-on-01/adjacent/trace.jsonl#L4) |
| adjacent/isolated-rule-mid | C 存在且无邻边 | GP4003 | [GP4003](../guards-off-01/adjacent/trace.jsonl#L12) | [GP4003](../guards-on-01/adjacent/trace.jsonl#L14) |
| adjacent/separate-component-mid | C-D 属独立分量 | GP5003 | [GP5003](../guards-off-01/adjacent/trace.jsonl#L22) | [GP5003](../guards-on-01/adjacent/trace.jsonl#L25) |
| adjacent/recover-rule | 恢复 S-C-B | SC,CB | [SC,CB](../guards-off-01/adjacent/trace.jsonl#L33) | [SC,CB](../guards-on-01/adjacent/trace.jsonl#L38) |
| qualified-cloud/seed | 先发普通 S→B，建立历史 | SA,AB | [SA,AB](../guards-off-01/qualified-cloud/trace.jsonl#L3) | [SA,AB](../guards-on-01/qualified-cloud/trace.jsonl#L4) |
| qualified-cloud/clear | 11，空点云，有 TF | SA,AB | [SA,AB](../guards-off-01/qualified-cloud/trace.jsonl#L13) | [SA,AB](../guards-on-01/qualified-cloud/trace.jsonl#L15) |
| qualified-cloud/first-edge | 11，点 (5,0)，有 TF | SC,CB | [SC,CB](../guards-off-01/qualified-cloud/trace.jsonl#L26) | [SC,CB](../guards-on-01/qualified-cloud/trace.jsonl#L30) |
| qualified-cloud/both-edges | 11，点 (5,0) 与 (5,2.5)，有 TF | GP5006 | [GP5006](../guards-off-01/qualified-cloud/trace.jsonl#L38) | [GP5006](../guards-on-01/qualified-cloud/trace.jsonl#L43) |
| qualified-cloud/clear-again | 再次发送空点云 | SA,AB | [SA,AB](../guards-off-01/qualified-cloud/trace.jsonl#L51) | [SA,AB](../guards-on-01/qualified-cloud/trace.jsonl#L57) |
| terminal/connected | C 接入 S-C-B | SC,CB | [SC,CB](../guards-off-01/terminal/trace.jsonl#L3) | [SC,CB](../guards-on-01/terminal/trace.jsonl#L4) |
| terminal/isolated-rule-mid | C 存在且无邻边 | GP4003 | [GP4003](../guards-off-01/terminal/trace.jsonl#L12) | [GP4003](../guards-on-01/terminal/trace.jsonl#L14) |
| terminal/separate-component-mid | C-D 属独立分量 | GP5003 | [GP5003](../guards-off-01/terminal/trace.jsonl#L22) | [GP5003](../guards-on-01/terminal/trace.jsonl#L25) |
| terminal/recover-rule | 恢复 S-C-B | SC,CB | [SC,CB](../guards-off-01/terminal/trace.jsonl#L33) | [SC,CB](../guards-on-01/terminal/trace.jsonl#L38) |
| tsp-components/4-components | 4 个各自可吸附、互不连通的任务点 | TSP 3 | [TSP 3](../guards-off-01/tsp-components/trace.jsonl#L3) | [TSP 3](../guards-on-01/tsp-components/trace.jsonl#L4) |
| tsp-components/5-components | 5 个各自可吸附、互不连通的任务点 | TSP 4 | [TSP 4](../guards-off-01/tsp-components/trace.jsonl#L12) | [TSP 4](../guards-on-01/tsp-components/trace.jsonl#L14) |
| tsp-components/6-components | 6 个各自可吸附、互不连通的任务点 | TSP 0 | [TSP 0](../guards-off-01/tsp-components/trace.jsonl#L21) | [TSP 0](../guards-on-01/tsp-components/trace.jsonl#L24) |
| tsp-components/recovered | 同一分量两个可达点 | TSP 1 | [TSP 1](../guards-off-01/tsp-components/trace.jsonl#L31) | [TSP 1](../guards-on-01/tsp-components/trace.jsonl#L36) |
| unavailable-tf/seed | 先发普通 S→B，建立历史 | SA,AB | [SA,AB](../guards-off-01/unavailable-tf/trace.jsonl#L2) | [SA,AB](../guards-on-01/unavailable-tf/trace.jsonl#L3) |
| unavailable-tf/same-qualified-point | 11，与有 TF 组相同点 (5,0)，无 TF | GP1002 | [GP1002](../guards-off-01/unavailable-tf/trace.jsonl#L12) | [GP1002](../guards-on-01/unavailable-tf/trace.jsonl#L14) |
| exact-cost/below | 初始顺序代价 9,999,999,999 | TSP 5 | [TSP 5](../threshold-off-01/exact-cost/trace.jsonl#L3) | [TSP 5](../threshold-on-01/exact-cost/trace.jsonl#L4) |
| exact-cost/equal | 初始顺序代价 10,000,000,000 | TSP 5 | [TSP 5](../threshold-off-01/exact-cost/trace.jsonl#L12) | [TSP 5](../threshold-on-01/exact-cost/trace.jsonl#L14) |
| exact-cost/above | 初始顺序代价 10,000,000,001 | TSP 0 | [TSP 0](../threshold-off-01/exact-cost/trace.jsonl#L21) | [TSP 0](../threshold-on-01/exact-cost/trace.jsonl#L25) |

相邻边规则为 `SA-AB+p_3`，终点规则为 `2-1+3`。各用例的完整输入、响应节点及 ID、序列化响应摘要和日志位置见[逐项记录](observations.json)。

阿克曼合法图组合共 6,804 行，每行包括全部输入维度、独立整数航向参考结果、OFF/ON 结果及各自的原始 CSV 行。与对照不同的组合有 0 个。[组合报告](search-matrix.csv)
