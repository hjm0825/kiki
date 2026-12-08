# 组装失败后的历史与规则长度边界

使用固定提交两套已验 DEB。每组启一个新进程，组内依次请求。

| 条件 | 预期 | OFF 实测 | ON 实测 |
| --- | --- | --- | --- |
| 进程首次请求即 11 | GP2010 | [GP2010](off-02/history/trace.jsonl#L12) | [GP2010](on-02/history/trace.jsonl#L14) |
| 首次普通规划，两段权重之和恰到 1000 万 | GP8004 | [GP8004](off-02/history/trace.jsonl#L22) | [GP8004](on-02/history/trace.jsonl#L25) |
| 随后普通同节点请求 | same_mode | [same_mode](off-02/history/trace.jsonl#L32) | [same_mode](on-02/history/trace.jsonl#L37) |
| 随后 11，恢复正常权重、空点云 | SA,AB | [SA→AB](off-02/history/trace.jsonl#L44) | [SA→AB](on-02/history/trace.jsonl#L50) |
| 初始路线只有 S、A，终点规则检查起点 S | SA | [SA](off-02/length/trace.jsonl#L10) | [SA](on-02/length/trace.jsonl#L12) |
| 初始路线有 S、A、B，终点规则检查起点 S | SC,CB | [SC→CB](off-02/length/trace.jsonl#L19) | [SC→CB](on-02/length/trace.jsonl#L22) |

初次只有 11 时历史为空。随后第一次 10 虽返回 GP8004，内部搜索已经写入历史。在此后插入同节点请求，再发 11 仍可通过历史检查并返回新图路线。两种模式均复现。

首轮驱动误将字符串路径里的大写 A 转为小写，两个节点均在创建日志目录时退出，未进入业务回调。保留原失败，修正驱动的布尔参数序列化后，使用新目录重跑。[原失败](on-01/history/gp.log) · [重跑入口](run.py)。从工程根传入模式 off 或 on、新的字母数字批号。
