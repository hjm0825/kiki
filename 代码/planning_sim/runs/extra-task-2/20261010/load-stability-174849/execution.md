# ET2 代表负载执行归档与复现前提

日期：2026-10-10。工程：`/home/leador/planning_sim`。本目录已有不可覆盖的原始证据；以下是已执行命令归档，不是要求用户原地重跑。

范围由 `selection.json` 的用户选择固定：0/5/20真实锥筒各600秒、每段60组原GP失败/非空成功清除，自车IDLE，正常全节点及实际RViz。阈值P95≤1000ms不变。首次状态快照至匹配窗口捕获完成是可见延迟上界。

执行目录为工程根，环境使用ROS Humble、当前ws安装态及现有venv，ROS域173、仅本机；CARLA及原全量会话已运行且只有原runtime tick owner。当前已知RViz窗口ID `0x602f58`。准备阶段原GP校准、一个真实锥筒创建/位置/点云/删除烟测成功后，完整负载约30分钟，随后原清理和独立回读。

实际负载命令：

```bash
env -u LD_LIBRARY_PATH -u QT_PLUGIN_PATH -u QML2_IMPORT_PATH -u GTK_PATH \
  bash -c 'source /opt/ros/humble/setup.bash; source /home/leador/planning_sim/ws/install/setup.bash; export ROS_DOMAIN_ID=173 ROS_LOCALHOST_ONLY=1; /home/leador/planning_sim/venv/bin/python /home/leador/planning_sim/runs/extra-task-2/20261010/load-stability-174849/load_stability.py' \
  > runs/extra-task-2/20261010/load-stability-174849/console.log 2>&1
```

校准使用同环境执行 `calibrate_pixels.py`，读取原 `/callroutepath`；仅准备阶段冻结两份真实窗口模板，整窗及真实请求/响应/原首快照在 `calibration/` 与 `calibration.json`。测量器 `pixel_matcher.py` 逐RGB888全等，唯一GP标题锚定同一摘要行；模板缺失/多命中、字体或目标容器改变均失败，不自动降低判据。组件图像修改检查只测试观察器，明确不作为业务输入或原故障证据。

结束后用同ROS环境执行 `final_readback.py`，新只读客户端接收正帧并获取完整实体枚举，绝不tick；输出 `final-world-readback.json`。分析执行现有venv的 `analyze_load.py`，产生时延/资源/负向日志/源码地图布局与清除审核；独立review和最终需求映射在 `independent-final-review.json`、`et2-final-acceptance.json`。

成功标志：三段各至少600秒/120可见转换、各P95≤1000ms；实际0/5/20实体/点云成立；无未解释负向或安全变化；原清理及独立回读通过；资产未改；独立数据和文档review通过。原driver待review状态和退出码0都不能独自关闭阶段。资源增长与未验收边界按报告披露，不能称无泄漏/无限期稳定/行驶容量通过。

复现必须新建独立命名目录，保留本目录和前三轮失败。先重新核验工程/源码/安装态、原进程身份、当前会话/域、原地图hash、空场景/IDLE、唯一tick owner及当前实际窗口；更新测试专用障碍前缀/窗口身份与准备校准坐标、冻结模板，保存新的Preflight和原日志起始偏移。旧目录和旧窗口ID不能直接当新现场事实。当前程序以新data目录的排他创建防止覆盖；控制面备份见 `control-before-load-results/manifest.json`。

采样期间需要GP最新摘要可见；同字体下位置/尺寸变化可按锚点平移定位，但切页、隐藏摘要或无法确认控件应失败并清理。清理只针对发送前已登记的本轮唯一前缀及已确认actor ID，保留未来/原operation终态，正帧完整枚举证明已删除；不以SDK按指定ID返回的缓存描述判断存活。

失败时原报告/日志保持，在原安全状态允许时仅通过原真实成功请求清除测试故障并清理自有障碍；不得重置用户布局、地图或其他实体。最小定位信息为 `traceback.txt` 或 `console.log` 第一个有效错误及前后10～30行、原 `result.json` 和独立清理结果，可由助手直接读取。
