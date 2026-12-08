# 公开回调逐项报告

每行是同一真实对象上的一次直接调用。S、A、B 的 x 为 0、10、20 米，边 SA、AB 均可通行，无停车点。真实 ROS 地图服务每笔返回同一张图。impl 返回 bool。外层签名是 void；表中的返回状态从各自的实际响应和事件读取。

| 输入与调用顺序 | 对照预期（返回值、结果、对象故障、旧日志） | DEB OFF | DEB ON | 计数 OFF | 计数 ON |
|---|---|---|---|---|---|
| Route impl，普通 S→B | true；SA,AB；0→0；无旧日志 | [true，SA,AB，0](../deb-off-01/trace.jsonl#L2) | [true，SA,AB，0](../deb-on-01/trace.jsonl#L3) | [true，SA,AB，0](../gcov-off-01/trace.jsonl#L2) | [true，SA,AB，0](../gcov-on-01/trace.jsonl#L3) |
| Route impl，12，无停车点 | false；空路线；0→2009；无旧日志 | [false，空路线，2009](../deb-off-01/trace.jsonl#L6) | [false，空路线，2009](../deb-on-01/trace.jsonl#L7) | [false，空路线，2009](../gcov-off-01/trace.jsonl#L6) | [false，空路线，2009](../gcov-on-01/trace.jsonl#L7) |
| TSP impl，S、B，先前有 GP2009 | true；job-B；2009→2009；无旧日志 | [true，job-B，2009](../deb-off-01/trace.jsonl#L10) | [true，job-B，2009](../deb-on-01/trace.jsonl#L11) | [true，job-B，2009](../gcov-off-01/trace.jsonl#L10) | [true，job-B，2009](../gcov-on-01/trace.jsonl#L11) |
| TSP impl，只有 S，先前有 GP2009 | false；空点列；2009→2009；无旧日志 | [false，空点列，2009](../deb-off-01/trace.jsonl#L14) | [false，空点列，2009](../deb-on-01/trace.jsonl#L15) | [false，空点列，2009](../gcov-off-01/trace.jsonl#L14) | [false，空点列，2009](../gcov-on-01/trace.jsonl#L15) |
| Route impl，12，再次建立原停车故障 | false；空路线；2009→2009；无旧日志 | [false，空路线，2009](../deb-off-01/trace.jsonl#L18) | [false，空路线，2009](../deb-on-01/trace.jsonl#L20) | [false，空路线，2009](../gcov-off-01/trace.jsonl#L18) | [false，空路线，2009](../gcov-on-01/trace.jsonl#L20) |
| TSP 外层，只有 S，先前有 GP2009 | void；空点列；2009→2009；2008 | [void，空点列，2009](../deb-off-01/trace.jsonl#L22) | [void，空点列，2009](../deb-on-01/trace.jsonl#L24) | [void，空点列，2009](../gcov-off-01/trace.jsonl#L22) | [void，空点列，2009](../gcov-on-01/trace.jsonl#L24) |
| TSP 外层，S、B，先前有 GP2009 | void；job-B；2009→2009；无旧日志 | [void，job-B，2009](../deb-off-01/trace.jsonl#L27) | [void，job-B，2009](../deb-on-01/trace.jsonl#L30) | [void，job-B，2009](../gcov-off-01/trace.jsonl#L27) | [void，job-B，2009](../gcov-on-01/trace.jsonl#L30) |
| Route 外层，普通 S→B，先前有 GP2009 | void；SA,AB；2009→0；无旧日志 | [void，SA,AB，0](../deb-off-01/trace.jsonl#L31) | [void，SA,AB，0](../deb-on-01/trace.jsonl#L35) | [void，SA,AB，0](../gcov-off-01/trace.jsonl#L31) | [void，SA,AB，0](../gcov-on-01/trace.jsonl#L35) |
| TSP impl，只有 S，起初无故障 | false；空点列；0→2008；无旧日志 | [false，空点列，2008](../deb-off-01/trace.jsonl#L35) | [false，空点列，2008](../deb-on-01/trace.jsonl#L41) | [false，空点列，2008](../gcov-off-01/trace.jsonl#L35) | [false，空点列，2008](../gcov-on-01/trace.jsonl#L41) |
| Route 外层，12，无停车点，先前有 GP2008 | void；空路线；2008→2009；2009 | [void，空路线，2009](../deb-off-01/trace.jsonl#L39) | [void，空路线，2009](../deb-on-01/trace.jsonl#L45) | [void，空路线，2009](../gcov-off-01/trace.jsonl#L39) | [void，空路线，2009](../gcov-on-01/trace.jsonl#L45) |
| Route 外层，普通 S→B，先前有 GP2009 | void；SA,AB；2009→0；无旧日志 | [void，SA,AB，0](../deb-off-01/trace.jsonl#L44) | [void，SA,AB，0](../deb-on-01/trace.jsonl#L51) | [void，SA,AB，0](../gcov-off-01/trace.jsonl#L44) | [void，SA,AB，0](../gcov-on-01/trace.jsonl#L51) |

每笔完整输入、响应 YAML、首因和证据键值、观测到的事件及其原始行号见[结构化明细](cases.json)。事件窗口为实际调用到收到响应后 220 毫秒；定时发布的同序号诊断快照可能重复。
