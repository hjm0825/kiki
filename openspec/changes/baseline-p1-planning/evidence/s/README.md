# S 与 P1 接口相关的离线验证

原始 pytest 测试共 **11 项，8 通过，2 失败，1 跳过**。另做环线文件 LF 复跑、复制缓存损坏检查和 45 秒就绪边界验证，三者均通过，未计入上述通过数。详见[逐项结果与输入摘要](results.json)。

## 城区实图

从 [S/distribution.json](../../../../../S/distribution.json) 指定的 TAD Sim 1.0.0 安装包校验字节数和 SHA-256 后，只读取 `sim_map_downtown_001.xodr`。以 [city_map.py](../../../../../S/maps/city_map.py) 当前默认宽度策略构建业务路网。

| 项目 | 实测值 |
| --- | ---: |
| 节点 / 有向线段 | 20,302 / 20,824 |
| `direct=108` 的线段 | 20,824 |
| `leftlanenum=0` 且 `rightlanenum=0` | 20,824 |
| `lanewidth` 取值范围 | 约 3.200 至 4.899 m |
| 宽度小于等于 0 | 0 |
| 接受 / 拒绝的连接 | 1,717 / 1,002 |
| 采用两侧较窄车道宽度估算的连接 | 1,606 |

双零指左右车道计数，线段本身均有正宽度。[全局规划投影](../../../../../算法/P1/src/route_planner/core/src/road_geometry.cpp#L28) 对每侧加半个车道。[逐点路宽转换](../../../../../算法/P1/src/move_base/src/move_base.cpp#L4037) 仅在数组为空时使用默认车道数，显式双零不能通过其总数检查。上表验证了原始输入的分布，进入该分支前是否已重写数组、下游降级是否影响轨迹仍需另行核对。

## 原始测试与补充观察

| 原始测试 | 结果 | 验证范围 |
| --- | --- | --- |
| `test_navigation_goal.py` | 2 通过 | 原场景有或无终点时，确认目标和途经点保留到导航与重跑副本。用例自带简化坐标映射。 |
| `test_replay_map.py` | 1 通过，1 失败 | 真航向与录制位置转换通过。环线道路 5 在读取地图摘要时失败。 |
| `test_runtime_diagnostics.py` | 3 通过 | 初始化与暂停消息、日志轮转、原生 raw_msg 解码。使用本地 SDK 的 Protobuf 定义及构造消息。 |
| `test_city_map.py` | 2 通过，1 失败 | 原图坐标及方向、路口 30 的有向连接和宽度通过。缓存测试复用成功后，在创建损坏副本的符号链接步骤报 WinError 1314。 |
| `test_ready_deadline.py` | 1 跳过 | Windows 缺少 ROS 2 Humble 环境，本次隔离副本也未带入安装后的规划包。 |

- 环线 `roads.xodr` 检出时 8,934 字节。对副本检查确认 CRLF 规范化后与 Git HEAD 的 8,712 字节文件完全相同，且后者符合原清单。仅在临时副本写入 HEAD 原始字节后，原先失败的校验及坐标断言通过。
- 当前 Windows 不允许建立该符号链接。独立检查用全量复制替代链接，验证重复打开不重写有效地图，在另一个副本改坏 `effective.json` 后能收到内容变更错误。
- [deadline_probe.py](deadline_probe.py) 从 `tad_ros_runtime.py` 取出原始 `_task_tick`、`_check_stage`、`_stamp`、`_ms`、`_pose` 函数体，使用原始 `LeaseGate`。模拟未收到地图的等待状态，内存对象代替 ROS 消息、发布器及墙钟。首步 1,750 ms，墙钟推进 300 秒而仿真时间不动，截止点保持 46,750 ms。相对首步 44,999 ms 未失败，45,000 ms 报就绪超时，授权始终关闭。该检查未运行节点初始化、DDS 连接或真实启动过程。

## 复跑

使用 Python 3.12.3，在仓库根目录运行以下 PowerShell 命令。安装包约 862 MiB，可复用本机已有下载。[run.py](run.py) 仅在仓库外建立临时副本和测试数据，默认更新本目录 `results.json`。另存可用 `--out`。不传 `--deb` 时仅收集其余 8 项原有测试。

```powershell
$work = 'D:\kiki-p1-tools\s'
New-Item -ItemType Directory -Force -Path $work
python -m pip install --target "$work\deps" pytest==8.3.5 pyproj==3.7.1 protobuf==4.25.8 websocket-client==1.8.0
$env:PYTHONPATH = "$work\deps"
$deb = "$work\tadsim_1.0.0_amd64.deb"
if (-not (Test-Path -LiteralPath $deb)) {
    curl.exe --fail -L -o $deb https://github.com/Tencent/TAD_Sim/releases/download/v1.0.0/tadsim_1.0.0_amd64.deb
}
python -X utf8 -B openspec/changes/baseline-p1-planning/evidence/s/run.py --build $work --deb $deb
```

脚本保留原始测试退出码。本机返回 1，即使隔离复跑和独立检查都通过也不会覆盖原始失败记录。
