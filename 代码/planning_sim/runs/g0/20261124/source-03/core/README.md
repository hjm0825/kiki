# 几何、地图校验、规划配置、业务故障和节点入口

固定 GP `6e37572` 的独立源码清单共 181 行。先读取正式源码、保存每条入口/条件/状态与输出及 SHA，再匹配既有 SDK、服务和 JUnit，最后用固定版本补测。错误原因和健康分类按每个枚举分别登记。行为状态为177 条实测、2 条仅源码、2 条部分实测。使用已执行的具体断言判断覆盖，生产源码的 gcov 命中单独统计。[冻结前提与指纹](freeze.json) · [独立清单](independent.tsv) · [完整证据定位](matches.tsv)

本次每种模式各执行 145 个条件观测。136 项在安装态 SDK 测量，4 项启动同一版本的真实节点进程，五项独立几何边界另以未插桩的正式安装库复核。下表逐项保留输入、预期和真实数据，含可重复的程序输入。两种模式用相同判据。首次 OFF 的带尾斜杠日志场景有一项观察器误判，实际节点在正确目录启动并退出 0；该观察器找错了日志关键字。在新证据目录按实际路径核对并重跑。[初次判断](off-01/node-cases.jsonl#L4) · [该次原始节点输出](off-01/slash/node.log#L2) · [更正后的观察](gcov-off-03/node-cases.jsonl#L4)

## 适合补入基线的结果

- **弧端位置与半径。** 显式半径为 4，两端到圆心分别为 10 和 12，地图校验返回 OK。给定半径为 4 的查询点，投影有效，X 为 4。曲线生成采用声明半径。圆心查询和两端处于同一极角均不产生有效投影。
- **拆分与接入。** 在 10 米的边中点拆分，边权 9,999,999 时两个子边各为 4,999,999.5。边权 10,000,000 或 10,000,001 时两个子边分别保留完整原权重。距端点恰为 0.5 米且吸附半径 0.5 时复用端点，双精度再大一个可表示值就创建节点。170°到−170°的采样边在中点插值经过 180°，新临时节点自身朝向取几何切线，二者分别留在道路样点与节点上。
- **配置对象的重复使用。** 五个相邻规则槽按序读取，纯空格也是非空规则文本，第六槽不声明。同一 ROS 节点上第二次 load 触发声明异常及 GP2011，规则数组已被清空，第一次读出的规则文件路径仍在；读取中途遇到类型错误时，之前已经成功赋值的底盘、限速开关保留。
- **故障对象。** 已有自定义证据时 trySet(OK) 可以成功，合并证据且对象仍是 OK，下一次 trySet(真实故障) 仍能成功。无故障对象 format() 返回“[全局规划失败][GP0][规划成功]”。接纳子故障时，只有调用阶段与非空子阶段不同时才写 failure_source_stage。
- **节点日志目录。** 空日志根会在进程当前目录下建日期子目录。如果根路径的父级是普通文件，或目录已存在但挂载只读，节点分别在创建目录或修改权限的步骤出错并退出 1。未使用注入、主动崩溃或实际车辆。超 INT_MAX 个节点的原图检查，以及退出时心跳单例未初始化，仍只有源码记录。日志滚动及崩溃写入器、TF执行线程的内部行为只覆盖公开可观察部分。

## 复跑和覆盖率

从本目录执行。参数 OUT 必须是新目录。需本机 ROS Humble 与先前批次固定的解包及插桩运行前缀。每次构建输出独立放在临时目录。实际 ROS 运行在只读根、私有网络/PID/IPC 中。目录错误仅使用本轮普通文件和只读临时位置。

```bash
python3 -B replay.py ../../full-01/deployment/inspect-off-02/runtime.json NEW-OFF --instrumented ../../full-02/coverage-service/build-off-01/execution.json
python3 -B export.py NEW-OFF
python3 -B replay.py ../../full-01/deployment/inspect-off-02/runtime.json NEW-EDGES-OFF --edges
```

ON 模式使用命令中的对应 on 路径。主运行每模式复用原8个 TU 的原始 gcno，导出前对照原图，逐项检查文件、函数、位置和 GCC 边的顺序/类型。每模式 140 条输入的插桩证据可并入统一统计，另五项纯几何样例单列。各批原始 gcda 在 counters/，GCOV 官方JSON和SHA在 export/。早期不完整试验保留在 off-01 和两份 gcov-*-02。[OFF 合并数据](gcov-off-03/contexts.json.gz) · [ON 合并数据](gcov-on-03/contexts.json.gz)

## 新增条件逐项实值

| 序 | 独立项及入口 | 条件 | 预期 | OFF 实际 | ON 实际 | 状态 | 原始行 |
|---:|---|---|---|---|---|---|---|
| 1 | P01 RoadProjection | 默认构造；default valid, XYZ, yaw, distance, fraction, segment, segment fraction | [false,0,0,0,0,0,0,0,0] | [false,0.0,0.0,0.0,0.0,0.0,0.0,0,0.0] | [false,0.0,0.0,0.0,0.0,0.0,0.0,0,0.0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L1) · [ON](gcov-on-03/cases.jsonl#L1) |
| 2 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；NaN-X / Inf-Y / NaN-Z | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L2) · [ON](gcov-on-03/cases.jsonl#L2) |
| 3 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；NaN-X / Inf-Y / NaN-Z | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L3) · [ON](gcov-on-03/cases.jsonl#L3) |
| 4 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；NaN-X / Inf-Y / NaN-Z | true | true | true | 符合 | [OFF](gcov-off-03/cases.jsonl#L4) · [ON](gcov-on-03/cases.jsonl#L4) |
| 5 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；nonpositive or nonfinite road width | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L5) · [ON](gcov-on-03/cases.jsonl#L5) |
| 6 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；nonpositive or nonfinite road width | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L6) · [ON](gcov-on-03/cases.jsonl#L6) |
| 7 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；nonpositive or nonfinite road width | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L7) · [ON](gcov-on-03/cases.jsonl#L7) |
| 8 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；nonpositive or nonfinite road width | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L8) · [ON](gcov-on-03/cases.jsonl#L8) |
| 9 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；start beyond nodes | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L9) · [ON](gcov-on-03/cases.jsonl#L9) |
| 10 | G01 projectRoad | x/y非有限、宽无效、边任一节点越界；end beyond nodes | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L10) · [ON](gcov-on-03/cases.jsonl#L10) |
| 11 | G03 projectRoad | 浮点末位越过边界；at X=1e9, 1e-6 beyond left road border, and 1e-4 beyond | [true,false] | [true,false] | [true,false] | 符合 | [OFF](gcov-off-03/cases.jsonl#L11) · [ON](gcov-on-03/cases.jsonl#L11) |
| 12 | G04 projectRoad | 多个投影均在带内；exactly tied overlapping sampled segments: earliest nonzero segment | [1,0] | [1,0.0] | [1,0.0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L12) · [ON](gcov-on-03/cases.jsonl#L12) |
| 13 | G11 projectRoad | 局部样点重合、剩余路段有效；zero-length first segment does not renumber accepted segment | [true,1,0.5,0.25,5] | [true,1,0.5,0.25,5.0] | [true,1,0.5,0.25,5.0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L13) · [ON](gcov-on-03/cases.jsonl#L13) |
| 14 | G05 projectRoad | 弧参数不足、半径非有限或为零；zero/NaN/Inf radius | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L14) · [ON](gcov-on-03/cases.jsonl#L14) |
| 15 | G05 projectRoad | 弧参数不足、半径非有限或为零；zero/NaN/Inf radius | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L15) · [ON](gcov-on-03/cases.jsonl#L15) |
| 16 | G05 projectRoad | 弧参数不足、半径非有限或为零；zero/NaN/Inf radius | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L16) · [ON](gcov-on-03/cases.jsonl#L16) |
| 17 | G05 projectRoad | 弧参数不足、半径非有限或为零；two parameters | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L17) · [ON](gcov-on-03/cases.jsonl#L17) |
| 18 | G06 projectRoad | 半径正负变换；45 degrees from start, signed quarter arc | [true,0.5,5,2.3562] | [true,0.5,5.0,2.3562] | [true,0.5,5.0,2.3562] | 符合 | [OFF](gcov-off-03/cases.jsonl#L18) · [ON](gcov-on-03/cases.jsonl#L18) |
| 19 | G07 projectRoad | 端点在同一极角、或查询正好在圆心；query at center | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L19) · [ON](gcov-on-03/cases.jsonl#L19) |
| 20 | G07 projectRoad | 端点在同一极角、或查询正好在圆心；same polar angle | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L20) · [ON](gcov-on-03/cases.jsonl#L20) |
| 21 | G08 projectRoad | 起始角前的浮点误差，以及稍越末端；roundoff before start, beyond end, and materially outside | [true,true,false] | [true,true,false] | [true,true,false] | 符合 | [OFF](gcov-off-03/cases.jsonl#L21) · [ON](gcov-on-03/cases.jsonl#L21) |
| 22 | G09 projectRoad | 内外侧径向偏距、半径正负；asymmetric arc at radial offsets -2,+2 relative to declared radius | [true,false] | [true,false] | [true,false] | 符合 | [OFF](gcov-off-03/cases.jsonl#L22) · [ON](gcov-on-03/cases.jsonl#L22) |
| 23 | G06 projectRoad | 半径正负变换；45 degrees from start, signed quarter arc | [true,0.5,5,-2.3562] | [true,0.5,5.0,-2.3562] | [true,0.5,5.0,-2.3562] | 符合 | [OFF](gcov-off-03/cases.jsonl#L23) · [ON](gcov-on-03/cases.jsonl#L23) |
| 24 | G07 projectRoad | 端点在同一极角、或查询正好在圆心；query at center | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L24) · [ON](gcov-on-03/cases.jsonl#L24) |
| 25 | G07 projectRoad | 端点在同一极角、或查询正好在圆心；same polar angle | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L25) · [ON](gcov-on-03/cases.jsonl#L25) |
| 26 | G08 projectRoad | 起始角前的浮点误差，以及稍越末端；roundoff before start, beyond end, and materially outside | [true,true,false] | [true,true,false] | [true,true,false] | 符合 | [OFF](gcov-off-03/cases.jsonl#L26) · [ON](gcov-on-03/cases.jsonl#L26) |
| 27 | G09 projectRoad | 内外侧径向偏距、半径正负；asymmetric arc at radial offsets -2,+2 relative to declared radius | [false,true] | [false,true] | [false,true] | 符合 | [OFF](gcov-off-03/cases.jsonl#L27) · [ON](gcov-on-03/cases.jsonl#L27) |
| 28 | G10 projectRoad | 未知类型或折线路径XY总长零/非有限；unknown edge type | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L28) · [ON](gcov-on-03/cases.jsonl#L28) |
| 29 | G10 projectRoad | 未知类型或折线路径XY总长零/非有限；zero sampled arclength | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L29) · [ON](gcov-on-03/cases.jsonl#L29) |
| 30 | G10 projectRoad | 未知类型或折线路径XY总长零/非有限；finite samples with overflow in distance | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L30) · [ON](gcov-on-03/cases.jsonl#L30) |
| 31 | G13 attachRoad | 非法边索引或边的端点越界；invalid edge or endpoint | [true,2,1] | [true,2,1] | [true,2,1] | 符合 | [OFF](gcov-off-03/cases.jsonl#L31) · [ON](gcov-on-03/cases.jsonl#L31) |
| 32 | G13 attachRoad | 非法边索引或边的端点越界；invalid edge or endpoint | [true,2,1] | [true,2,1] | [true,2,1] | 符合 | [OFF](gcov-off-03/cases.jsonl#L32) · [ON](gcov-on-03/cases.jsonl#L32) |
| 33 | G16 attachRoad | 内部投影需增点；cut midpoint: new node/id, XY,Z, geometric yaw and references | [2,"gp_split_2",5,0,"gp_split_2","gp_split_2"] | [2,"gp_split_2",5.0,0.0,"gp_split_2","gp_split_2"] | [2,"gp_split_2",5.0,0.0,"gp_split_2","gp_split_2"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L33) · [ON](gcov-on-03/cases.jsonl#L33) |
| 34 | G17 attachRoad | 预录折线跨±pi或不同3D姿态；170 to -170 degrees, output orientation at halfway, original samples kept | [1,0,true,true] | [1.0,0.0,true,true] | [1.0,0.0,true,true] | 符合 | [OFF](gcov-off-03/cases.jsonl#L34) · [ON](gcov-on-03/cases.jsonl#L34) |
| 35 | V19 validateRouteMap | 起终点从弧心看极角相等，不要求弧端等距；declared radius four, geometric endpoint radii ten and twelve | [0,true,4] | [0,true,4.0] | [0,true,4.0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L35) · [ON](gcov-on-03/cases.jsonl#L35) |
| 36 | V06 validateRouteMap | 节点点位或姿态非有限；invalid node before bad edge type | [3004,"1","mixed"] | [3004,"1","mixed"] | [3004,"1","mixed"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L36) · [ON](gcov-on-03/cases.jsonl#L36) |
| 37 | V07 validateRouteMap | 边起/终索引越界；invalid endpoint before edge weight | [3005,"2","2"] | [3005,"2","2"] | [3005,"2","2"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L37) · [ON](gcov-on-03/cases.jsonl#L37) |
| 38 | V08 validateRouteMap | 负、NaN或无限权重；零合法；edge weight -1 / zero / NaN / inf | 3006 | 3006 | 3006 | 符合 | [OFF](gcov-off-03/cases.jsonl#L38) · [ON](gcov-on-03/cases.jsonl#L38) |
| 39 | V08 validateRouteMap | 负、NaN或无限权重；零合法；edge weight -1 / zero / NaN / inf | 0 | 0 | 0 | 符合 | [OFF](gcov-off-03/cases.jsonl#L39) · [ON](gcov-on-03/cases.jsonl#L39) |
| 40 | V08 validateRouteMap | 负、NaN或无限权重；零合法；edge weight -1 / zero / NaN / inf | 3006 | 3006 | 3006 | 符合 | [OFF](gcov-off-03/cases.jsonl#L40) · [ON](gcov-on-03/cases.jsonl#L40) |
| 41 | V08 validateRouteMap | 负、NaN或无限权重；零合法；edge weight -1 / zero / NaN / inf | 3006 | 3006 | 3006 | 符合 | [OFF](gcov-off-03/cases.jsonl#L41) · [ON](gcov-on-03/cases.jsonl#L41) |
| 42 | V09 validateRouteMap | 路宽为零负或非有限；invalid width before invalid direction | 3015 | 3015 | 3015 | 符合 | [OFF](gcov-off-03/cases.jsonl#L42) · [ON](gcov-on-03/cases.jsonl#L42) |
| 43 | V09 validateRouteMap | 路宽为零负或非有限；invalid width before invalid direction | 3015 | 3015 | 3015 | 符合 | [OFF](gcov-off-03/cases.jsonl#L43) · [ON](gcov-on-03/cases.jsonl#L43) |
| 44 | V09 validateRouteMap | 路宽为零负或非有限；invalid width before invalid direction | 3015 | 3015 | 3015 | 符合 | [OFF](gcov-off-03/cases.jsonl#L44) · [ON](gcov-on-03/cases.jsonl#L44) |
| 45 | V09 validateRouteMap | 路宽为零负或非有限；invalid width before invalid direction | 3015 | 3015 | 3015 | 符合 | [OFF](gcov-off-03/cases.jsonl#L45) · [ON](gcov-on-03/cases.jsonl#L45) |
| 46 | V15 validateRouteMap | 类型1 XY总长为0或溢出非有限；two identical XY but different Z | 3016 | 3016 | 3016 | 符合 | [OFF](gcov-off-03/cases.jsonl#L46) · [ON](gcov-on-03/cases.jsonl#L46) |
| 47 | V15 validateRouteMap | 类型1 XY总长为0或溢出非有限；finite coordinates, overflowing XY path length | 3016 | 3016 | 3016 | 符合 | [OFF](gcov-off-03/cases.jsonl#L47) · [ON](gcov-on-03/cases.jsonl#L47) |
| 48 | V16 validateRouteMap | 类型2平面长度小于等于1e-9；XY threshold with Z difference | 3012 | 3012 | 3012 | 符合 | [OFF](gcov-off-03/cases.jsonl#L48) · [ON](gcov-on-03/cases.jsonl#L48) |
| 49 | V16 validateRouteMap | 类型2平面长度小于等于1e-9；XY threshold with Z difference | 0 | 0 | 0 | 符合 | [OFF](gcov-off-03/cases.jsonl#L49) · [ON](gcov-on-03/cases.jsonl#L49) |
| 50 | V18 validateRouteMap | 弧心X或Y、半径不有限或半径零；NaN on center X, center Y, radius | 3014 | 3014 | 3014 | 符合 | [OFF](gcov-off-03/cases.jsonl#L50) · [ON](gcov-on-03/cases.jsonl#L50) |
| 51 | V18 validateRouteMap | 弧心X或Y、半径不有限或半径零；NaN on center X, center Y, radius | 3014 | 3014 | 3014 | 符合 | [OFF](gcov-off-03/cases.jsonl#L51) · [ON](gcov-on-03/cases.jsonl#L51) |
| 52 | V18 validateRouteMap | 弧心X或Y、半径不有限或半径零；NaN on center X, center Y, radius | 3014 | 3014 | 3014 | 符合 | [OFF](gcov-off-03/cases.jsonl#L52) · [ON](gcov-on-03/cases.jsonl#L52) |
| 53 | C04 load | ruler1至5含空串、空格、第六槽及文件路径；ruler1, whitespace ruler3, ruler5, unconsumed ruler6 | [0,["one"," ","five"],"fixture",false] | [0,["one"," ","five"],"fixture",false] | [0,["one"," ","five"],"fixture",false] | 符合 | [OFF](gcov-off-03/cases.jsonl#L53) · [ON](gcov-on-03/cases.jsonl#L53) |
| 54 | C02 load | 在同一 ROS 节点第二次调用；second load, already declared ROS keys, earlier file path retained | [2011,"ROS2_parameter_declaration",[],"fixture"] | [2011,"ROS2_parameter_declaration",[],"fixture"] | [2011,"ROS2_parameter_declaration",[],"fixture"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L54) · [ON](gcov-on-03/cases.jsonl#L54) |
| 55 | C10 summary | 默认、覆盖或加载失败之后；summary after failed repeat reflects cleared rule vector | [true,true] | [true,true] | [true,true] | 符合 | [OFF](gcov-off-03/cases.jsonl#L55) · [ON](gcov-on-03/cases.jsonl#L55) |
| 56 | C05 load | 声明参数类型不匹配；declaration type error after booleans/chassis have changed | [2011,true,10,0.3,"ROS2_parameter_declaration"] | [2011,true,10,0.3,"ROS2_parameter_declaration"] | [2011,true,10,0.3,"ROS2_parameter_declaration"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L56) · [ON](gcov-on-03/cases.jsonl#L56) |
| 57 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.d_line value 0.000000 | [0,""] | [0,""] | [0,""] | 符合 | [OFF](gcov-off-03/cases.jsonl#L57) · [ON](gcov-on-03/cases.jsonl#L57) |
| 58 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.d_line value -1.000000 | [2011,"route_planner.d_line"] | [2011,"route_planner.d_line"] | [2011,"route_planner.d_line"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L58) · [ON](gcov-on-03/cases.jsonl#L58) |
| 59 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.d_line value inf | [2011,"route_planner.d_line"] | [2011,"route_planner.d_line"] | [2011,"route_planner.d_line"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L59) · [ON](gcov-on-03/cases.jsonl#L59) |
| 60 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.d_line value nan | [2011,"route_planner.d_line"] | [2011,"route_planner.d_line"] | [2011,"route_planner.d_line"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L60) · [ON](gcov-on-03/cases.jsonl#L60) |
| 61 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.update_edge_dis value 0.000000 | [2011,"route_planner.update_edge_dis"] | [2011,"route_planner.update_edge_dis"] | [2011,"route_planner.update_edge_dis"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L61) · [ON](gcov-on-03/cases.jsonl#L61) |
| 62 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.update_edge_dis value -1.000000 | [2011,"route_planner.update_edge_dis"] | [2011,"route_planner.update_edge_dis"] | [2011,"route_planner.update_edge_dis"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L62) · [ON](gcov-on-03/cases.jsonl#L62) |
| 63 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.update_edge_dis value inf | [2011,"route_planner.update_edge_dis"] | [2011,"route_planner.update_edge_dis"] | [2011,"route_planner.update_edge_dis"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L63) · [ON](gcov-on-03/cases.jsonl#L63) |
| 64 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.update_edge_dis value nan | [2011,"route_planner.update_edge_dis"] | [2011,"route_planner.update_edge_dis"] | [2011,"route_planner.update_edge_dis"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L64) · [ON](gcov-on-03/cases.jsonl#L64) |
| 65 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.curve_factor value 0.000000 | [0,""] | [0,""] | [0,""] | 符合 | [OFF](gcov-off-03/cases.jsonl#L65) · [ON](gcov-on-03/cases.jsonl#L65) |
| 66 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.curve_factor value -1.000000 | [2011,"route_planner.curve_factor"] | [2011,"route_planner.curve_factor"] | [2011,"route_planner.curve_factor"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L66) · [ON](gcov-on-03/cases.jsonl#L66) |
| 67 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.curve_factor value inf | [2011,"route_planner.curve_factor"] | [2011,"route_planner.curve_factor"] | [2011,"route_planner.curve_factor"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L67) · [ON](gcov-on-03/cases.jsonl#L67) |
| 68 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner.curve_factor value nan | [2011,"route_planner.curve_factor"] | [2011,"route_planner.curve_factor"] | [2011,"route_planner.curve_factor"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L68) · [ON](gcov-on-03/cases.jsonl#L68) |
| 69 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner_node.d_plan_speed value 0.000000 | [2011,"route_planner_node.d_plan_speed"] | [2011,"route_planner_node.d_plan_speed"] | [2011,"route_planner_node.d_plan_speed"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L69) · [ON](gcov-on-03/cases.jsonl#L69) |
| 70 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner_node.d_plan_speed value -1.000000 | [2011,"route_planner_node.d_plan_speed"] | [2011,"route_planner_node.d_plan_speed"] | [2011,"route_planner_node.d_plan_speed"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L70) · [ON](gcov-on-03/cases.jsonl#L70) |
| 71 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner_node.d_plan_speed value inf | [2011,"route_planner_node.d_plan_speed"] | [2011,"route_planner_node.d_plan_speed"] | [2011,"route_planner_node.d_plan_speed"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L71) · [ON](gcov-on-03/cases.jsonl#L71) |
| 72 | C09 load | d_line和curve_factor可为零，update_edge_dis及d_plan_speed必须大于零，均须有限；route_planner_node.d_plan_speed value nan | [2011,"route_planner_node.d_plan_speed"] | [2011,"route_planner_node.d_plan_speed"] | [2011,"route_planner_node.d_plan_speed"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L72) · [ON](gcov-on-03/cases.jsonl#L72) |
| 73 | C06 load | 底盘非10/20，兼有其他非法项；invalid chassis, turn, start, distance in priority order | 2005 | 2005 | 2005 | 符合 | [OFF](gcov-off-03/cases.jsonl#L73) · [ON](gcov-on-03/cases.jsonl#L73) |
| 74 | C07 load | 转角非有限或超出[0,π]；invalid chassis, turn, start, distance in priority order | 2006 | 2006 | 2006 | 符合 | [OFF](gcov-off-03/cases.jsonl#L74) · [ON](gcov-on-03/cases.jsonl#L74) |
| 75 | C08 load | 起步角非有限或超出[0,π]；invalid chassis, turn, start, distance in priority order | 2007 | 2007 | 2007 | 符合 | [OFF](gcov-off-03/cases.jsonl#L75) · [ON](gcov-on-03/cases.jsonl#L75) |
| 76 | F03 trySet | 传入OK枚举；此前已有自定义证据；successful trySet(OK) merges existing evidence | [true,true,"success-tag","original","new"] | [true,true,"success-tag","original","new"] | [true,true,"success-tag","original","new"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L76) · [ON](gcov-on-03/cases.jsonl#L76) |
| 77 | F03 trySet | 传入OK枚举；此前已有自定义证据；following failure may still be stored | true | true | true | 符合 | [OFF](gcov-off-03/cases.jsonl#L77) · [ON](gcov-on-03/cases.jsonl#L77) |
| 78 | F05 adopt | 使用空caller_stage、相同阶段、不同阶段；子阶段空；adopt child= caller= | [true,"",0] | [true,"",0] | [true,"",0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L78) · [ON](gcov-on-03/cases.jsonl#L78) |
| 79 | F05 adopt | 使用空caller_stage、相同阶段、不同阶段；子阶段空；adopt child= caller=x | [true,"x",0] | [true,"x",0] | [true,"x",0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L79) · [ON](gcov-on-03/cases.jsonl#L79) |
| 80 | F05 adopt | 使用空caller_stage、相同阶段、不同阶段；子阶段空；adopt child= caller=y | [true,"y",0] | [true,"y",0] | [true,"y",0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L80) · [ON](gcov-on-03/cases.jsonl#L80) |
| 81 | F05 adopt | 使用空caller_stage、相同阶段、不同阶段；子阶段空；adopt child=x caller= | [true,"x",0] | [true,"x",0] | [true,"x",0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L81) · [ON](gcov-on-03/cases.jsonl#L81) |
| 82 | F05 adopt | 使用空caller_stage、相同阶段、不同阶段；子阶段空；adopt child=x caller=x | [true,"x",0] | [true,"x",0] | [true,"x",0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L82) · [ON](gcov-on-03/cases.jsonl#L82) |
| 83 | F05 adopt | 使用空caller_stage、相同阶段、不同阶段；子阶段空；adopt child=x caller=y | [true,"y",1] | [true,"y",1] | [true,"y",1] | 符合 | [OFF](gcov-off-03/cases.jsonl#L83) · [ON](gcov-on-03/cases.jsonl#L83) |
| 84 | F07 format | 有无stage和证据，默认状态；fresh OK formats with fixed prefix | "[全局规划失败][GP0][规划成功]" | "[全局规划失败][GP0][规划成功]" | "[全局规划失败][GP0][规划成功]" | 符合 | [OFF](gcov-off-03/cases.jsonl#L84) · [ON](gcov-on-03/cases.jsonl#L84) |
| 85 | H01 addEvidence/put | 重复键、char、signed char或unsigned char；byte and overwritten key in sorted map | ["-1","65","overwritten","[全局规划失败][GP0][规划成功] a=-1 m=overwritten z=65"] | ["-1","65","overwritten","[全局规划失败][GP0][规划成功] a=-1 m=overwritten z=65"] | ["-1","65","overwritten","[全局规划失败][GP0][规划成功] a=-1 m=overwritten z=65"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L85) · [ON](gcov-on-03/cases.jsonl#L85) |
| 86 | D01 DecodedDirect | 默认构造；construct | [0,0] | [0,0] | [0,0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L86) · [ON](gcov-on-03/cases.jsonl#L86) |
| 87 | D02 normalizeDirectMode | 0/1/2/3及其他整数；mode -1 | 0 | 0 | 0 | 符合 | [OFF](gcov-off-03/cases.jsonl#L87) · [ON](gcov-on-03/cases.jsonl#L87) |
| 88 | D02 normalizeDirectMode | 0/1/2/3及其他整数；mode 0 | 0 | 0 | 0 | 符合 | [OFF](gcov-off-03/cases.jsonl#L88) · [ON](gcov-on-03/cases.jsonl#L88) |
| 89 | D02 normalizeDirectMode | 0/1/2/3及其他整数；mode 1 | 2 | 2 | 2 | 符合 | [OFF](gcov-off-03/cases.jsonl#L89) · [ON](gcov-on-03/cases.jsonl#L89) |
| 90 | D02 normalizeDirectMode | 0/1/2/3及其他整数；mode 2 | 3 | 3 | 3 | 符合 | [OFF](gcov-off-03/cases.jsonl#L90) · [ON](gcov-on-03/cases.jsonl#L90) |
| 91 | D02 normalizeDirectMode | 0/1/2/3及其他整数；mode 3 | 5 | 5 | 5 | 符合 | [OFF](gcov-off-03/cases.jsonl#L91) · [ON](gcov-on-03/cases.jsonl#L91) |
| 92 | D02 normalizeDirectMode | 0/1/2/3及其他整数；mode 4 | 0 | 0 | 0 | 符合 | [OFF](gcov-off-03/cases.jsonl#L92) · [ON](gcov-on-03/cases.jsonl#L92) |
| 93 | D03 driveDirectOptions | 仅前进或倒车、双许可、未识别；mode 0 | [0,77,88] | [0,77,88] | [0,77,88] | 符合 | [OFF](gcov-off-03/cases.jsonl#L93) · [ON](gcov-on-03/cases.jsonl#L93) |
| 94 | D03 driveDirectOptions | 仅前进或倒车、双许可、未识别；mode 1 | [0,77,88] | [0,77,88] | [0,77,88] | 符合 | [OFF](gcov-off-03/cases.jsonl#L94) · [ON](gcov-on-03/cases.jsonl#L94) |
| 95 | D03 driveDirectOptions | 仅前进或倒车、双许可、未识别；mode 2 | [1,2,88] | [1,2,88] | [1,2,88] | 符合 | [OFF](gcov-off-03/cases.jsonl#L95) · [ON](gcov-on-03/cases.jsonl#L95) |
| 96 | D03 driveDirectOptions | 仅前进或倒车、双许可、未识别；mode 3 | [1,3,88] | [1,3,88] | [1,3,88] | 符合 | [OFF](gcov-off-03/cases.jsonl#L96) · [ON](gcov-on-03/cases.jsonl#L96) |
| 97 | D03 driveDirectOptions | 仅前进或倒车、双许可、未识别；mode 4 | [0,77,88] | [0,77,88] | [0,77,88] | 符合 | [OFF](gcov-off-03/cases.jsonl#L97) · [ON](gcov-on-03/cases.jsonl#L97) |
| 98 | D03 driveDirectOptions | 仅前进或倒车、双许可、未识别；mode 5 | [2,3,2] | [2,3,2] | [2,3,2] | 符合 | [OFF](gcov-off-03/cases.jsonl#L98) · [ON](gcov-on-03/cases.jsonl#L98) |
| 99 | D03 driveDirectOptions | 仅前进或倒车、双许可、未识别；mode 999 | [0,77,88] | [0,77,88] | [0,77,88] | 符合 | [OFF](gcov-off-03/cases.jsonl#L99) · [ON](gcov-on-03/cases.jsonl#L99) |
| 100 | D04 decodeDirect | 100至115，或区间外重用同一输出对象；invalid after populated decode target | [false,0,0] | [false,0,0] | [false,0,0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L100) · [ON](gcov-on-03/cases.jsonl#L100) |
| 101 | D05 directForTraversal | 正向或反向遍历；both traversal orders | [3,2] | [3,2] | [3,2] | 符合 | [OFF](gcov-off-03/cases.jsonl#L101) · [ON](gcov-on-03/cases.jsonl#L101) |
| 102 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 0 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L102) · [ON](gcov-on-03/cases.jsonl#L102) |
| 103 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 0 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L103) · [ON](gcov-on-03/cases.jsonl#L103) |
| 104 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 1 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L104) · [ON](gcov-on-03/cases.jsonl#L104) |
| 105 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 1 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L105) · [ON](gcov-on-03/cases.jsonl#L105) |
| 106 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 2 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L106) · [ON](gcov-on-03/cases.jsonl#L106) |
| 107 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 2 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L107) · [ON](gcov-on-03/cases.jsonl#L107) |
| 108 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 3 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L108) · [ON](gcov-on-03/cases.jsonl#L108) |
| 109 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 3 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L109) · [ON](gcov-on-03/cases.jsonl#L109) |
| 110 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 4 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L110) · [ON](gcov-on-03/cases.jsonl#L110) |
| 111 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 4 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L111) · [ON](gcov-on-03/cases.jsonl#L111) |
| 112 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 5 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L112) · [ON](gcov-on-03/cases.jsonl#L112) |
| 113 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 5 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L113) · [ON](gcov-on-03/cases.jsonl#L113) |
| 114 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 6 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L114) · [ON](gcov-on-03/cases.jsonl#L114) |
| 115 | V01 isFiniteRoutePose | 任一XY/Z、四元数四项NaN/Inf，或零四元数；pose component 6 nonfinite | false | false | false | 符合 | [OFF](gcov-off-03/cases.jsonl#L115) · [ON](gcov-on-03/cases.jsonl#L115) |
| 116 | G15 attachRoad | 现节点数65535或65536且必须拆边；也可能先吸附；last uint16 index permitted | 65535 | 65535 | 65535 | 符合 | [OFF](gcov-off-03/cases.jsonl#L116) · [ON](gcov-on-03/cases.jsonl#L116) |
| 117 | G15 attachRoad | 现节点数65535或65536且必须拆边；也可能先吸附；full graph rejects interior split but reuses endpoint | [true,65536,2,1] | [true,65536,2,1] | [true,65536,2,1] | 符合 | [OFF](gcov-off-03/cases.jsonl#L117) · [ON](gcov-on-03/cases.jsonl#L117) |
| 118 | G18 attachRoad | 拆在预录样点且段比例为0或1；split sample vertex given valid segment representation 0 | [2,2,5,5] | [2,2,5.0,5.0] | [2,2,5.0,5.0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L118) · [ON](gcov-on-03/cases.jsonl#L118) |
| 119 | G18 attachRoad | 拆在预录样点且段比例为0或1；split sample vertex given valid segment representation 1 | [2,2,5,5] | [2,2,5.0,5.0] | [2,2,5.0,5.0] | 符合 | [OFF](gcov-off-03/cases.jsonl#L119) · [ON](gcov-on-03/cases.jsonl#L119) |
| 120 | V03 validateRouteMap | 节点空；同时边空；direct validation: code, stage, entire ordered evidence-key set | [3001,"specific_stage","edge_count node_count"] | [3001,"specific_stage","edge_count node_count"] | [3001,"specific_stage","edge_count node_count"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L120) · [ON](gcov-on-03/cases.jsonl#L120) |
| 121 | V04 validateRouteMap | 节点非空、边空；direct validation: code, stage, entire ordered evidence-key set | [3002,"specific_stage","edge_count node_count"] | [3002,"specific_stage","edge_count node_count"] | [3002,"specific_stage","edge_count node_count"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L121) · [ON](gcov-on-03/cases.jsonl#L121) |
| 122 | V06 validateRouteMap | 节点点位或姿态非有限；direct validation: code, stage, entire ordered evidence-key set | [3004,"specific_stage","node_id node_index x y"] | [3004,"specific_stage","node_id node_index x y"] | [3004,"specific_stage","node_id node_index x y"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L122) · [ON](gcov-on-03/cases.jsonl#L122) |
| 123 | V07 validateRouteMap | 边起/终索引越界；direct validation: code, stage, entire ordered evidence-key set | [3005,"specific_stage","edge_id edge_index end_index node_count start_index"] | [3005,"specific_stage","edge_id edge_index end_index node_count start_index"] | [3005,"specific_stage","edge_id edge_index end_index node_count start_index"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L123) · [ON](gcov-on-03/cases.jsonl#L123) |
| 124 | V08 validateRouteMap | 负、NaN或无限权重；零合法；direct validation: code, stage, entire ordered evidence-key set | [3006,"specific_stage","edge_id edge_index weight"] | [3006,"specific_stage","edge_id edge_index weight"] | [3006,"specific_stage","edge_id edge_index weight"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L124) · [ON](gcov-on-03/cases.jsonl#L124) |
| 125 | V09 validateRouteMap | 路宽为零负或非有限；direct validation: code, stage, entire ordered evidence-key set | [3015,"specific_stage","edge_id edge_index lane_width"] | [3015,"specific_stage","edge_id edge_index lane_width"] | [3015,"specific_stage","edge_id edge_index lane_width"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L125) · [ON](gcov-on-03/cases.jsonl#L125) |
| 126 | V10 validateRouteMap | 方向不在1–4和100–115；direct validation: code, stage, entire ordered evidence-key set | [3007,"specific_stage","allowed_direct direct edge_id edge_index"] | [3007,"specific_stage","allowed_direct direct edge_id edge_index"] | [3007,"specific_stage","allowed_direct direct edge_id edge_index"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L126) · [ON](gcov-on-03/cases.jsonl#L126) |
| 127 | V11 validateRouteMap | 边type不是1/2/3；direct validation: code, stage, entire ordered evidence-key set | [3008,"specific_stage","edge_id edge_index type"] | [3008,"specific_stage","edge_id edge_index type"] | [3008,"specific_stage","edge_id edge_index type"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L127) · [ON](gcov-on-03/cases.jsonl#L127) |
| 128 | V12 validateRouteMap | 类型1样点少于2；direct validation: code, stage, entire ordered evidence-key set | [3009,"specific_stage","edge_id edge_index points_size"] | [3009,"specific_stage","edge_id edge_index points_size"] | [3009,"specific_stage","edge_id edge_index points_size"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L128) · [ON](gcov-on-03/cases.jsonl#L128) |
| 129 | V13 validateRouteMap | 类型1姿态数不等点数；direct validation: code, stage, entire ordered evidence-key set | [3010,"specific_stage","edge_id edge_index orientations_size points_size"] | [3010,"specific_stage","edge_id edge_index orientations_size points_size"] | [3010,"specific_stage","edge_id edge_index orientations_size points_size"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L129) · [ON](gcov-on-03/cases.jsonl#L129) |
| 130 | V14 validateRouteMap | 类型1第j个点/姿态不有限；direct validation: code, stage, entire ordered evidence-key set | [3011,"specific_stage","edge_id edge_index sample_index"] | [3011,"specific_stage","edge_id edge_index sample_index"] | [3011,"specific_stage","edge_id edge_index sample_index"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L130) · [ON](gcov-on-03/cases.jsonl#L130) |
| 131 | V15 validateRouteMap | 类型1 XY总长为0或溢出非有限；direct validation: code, stage, entire ordered evidence-key set | [3016,"specific_stage","edge_id"] | [3016,"specific_stage","edge_id"] | [3016,"specific_stage","edge_id"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L131) · [ON](gcov-on-03/cases.jsonl#L131) |
| 132 | V16 validateRouteMap | 类型2平面长度小于等于1e-9；direct validation: code, stage, entire ordered evidence-key set | [3012,"specific_stage","edge_id edge_index end_index start_index"] | [3012,"specific_stage","edge_id edge_index end_index start_index"] | [3012,"specific_stage","edge_id edge_index end_index start_index"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L132) · [ON](gcov-on-03/cases.jsonl#L132) |
| 133 | V17 validateRouteMap | 类型3少于三个参数；direct validation: code, stage, entire ordered evidence-key set | [3013,"specific_stage","edge_id edge_index params_size"] | [3013,"specific_stage","edge_id edge_index params_size"] | [3013,"specific_stage","edge_id edge_index params_size"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L133) · [ON](gcov-on-03/cases.jsonl#L133) |
| 134 | V18 validateRouteMap | 弧心X或Y、半径不有限或半径零；direct validation: code, stage, entire ordered evidence-key set | [3014,"specific_stage","center_x center_y edge_id edge_index radius"] | [3014,"specific_stage","center_x center_y edge_id edge_index radius"] | [3014,"specific_stage","center_x center_y edge_id edge_index radius"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L134) · [ON](gcov-on-03/cases.jsonl#L134) |
| 135 | V19 validateRouteMap | 起终点从弧心看极角相等，不要求弧端等距；direct validation: code, stage, entire ordered evidence-key set | [3016,"specific_stage","edge_id"] | [3016,"specific_stage","edge_id"] | [3016,"specific_stage","edge_id"] | 符合 | [OFF](gcov-off-03/cases.jsonl#L135) · [ON](gcov-on-03/cases.jsonl#L135) |
| 136 | V20 validateRouteMap | 各项通过；direct validation: code, stage, entire ordered evidence-key set | [0,"",""] | [0,"",""] | [0,"",""] | 符合 | [OFF](gcov-off-03/cases.jsonl#L136) · [ON](gcov-on-03/cases.jsonl#L136) |
| 137 | N02 main/createDirectory | mkdir失败或chmod失败；mkdir | [1,true] | [1,true] | [1,true] | 符合 | [OFF](gcov-off-03/node-cases.jsonl#L1) · [ON](gcov-on-03/node-cases.jsonl#L1) |
| 138 | N02 main/createDirectory | mkdir失败或chmod失败；readonly | [1,true] | [1,true] | [1,true] | 符合 | [OFF](gcov-off-03/node-cases.jsonl#L2) · [ON](gcov-on-03/node-cases.jsonl#L2) |
| 139 | N01 main/createDirectory | 有/无尾斜杠、空日志根；empty | [0,true] | [0,true] | [0,true] | 符合 | [OFF](gcov-off-03/node-cases.jsonl#L3) · [ON](gcov-on-03/node-cases.jsonl#L3) |
| 140 | N01 main/createDirectory | 有/无尾斜杠、空日志根；slash | [0,true] | [0,true] | [0,true] | 符合 | [OFF](gcov-off-03/node-cases.jsonl#L4) · [ON](gcov-on-03/node-cases.jsonl#L4) |
| 141 | G19 attachRoad | 权重小于10000000或达到该值；midpoint split at weight 9999999.000000 | [2,4999999.5,4999999.5] | [2,4999999.5,4999999.5] | [2,4999999.5,4999999.5] | 符合 | [OFF](edges-off-01/cases.jsonl#L1) · [ON](edges-on-01/cases.jsonl#L1) |
| 142 | G19 attachRoad | 权重小于10000000或达到该值；midpoint split at weight 10000000.000000 | [2,10000000.0,10000000.0] | [2,10000000.0,10000000.0] | [2,10000000.0,10000000.0] | 符合 | [OFF](edges-off-01/cases.jsonl#L2) · [ON](edges-on-01/cases.jsonl#L2) |
| 143 | G19 attachRoad | 权重小于10000000或达到该值；midpoint split at weight 10000001.000000 | [2,10000001.0,10000001.0] | [2,10000001.0,10000001.0] | [2,10000001.0,10000001.0] | 符合 | [OFF](edges-off-01/cases.jsonl#L3) · [ON](edges-on-01/cases.jsonl#L3) |
| 144 | G14 attachRoad | 投影到较近端点的距离小于等于snap；两端等距；snap equality | 0 | 0 | 0 | 符合 | [OFF](edges-off-01/cases.jsonl#L4) · [ON](edges-on-01/cases.jsonl#L4) |
| 145 | G14 attachRoad | 投影到较近端点的距离小于等于snap；两端等距；nextafter(snap, positive infinity) | 2 | 2 | 2 | 符合 | [OFF](edges-off-01/cases.jsonl#L5) · [ON](edges-on-01/cases.jsonl#L5) |
