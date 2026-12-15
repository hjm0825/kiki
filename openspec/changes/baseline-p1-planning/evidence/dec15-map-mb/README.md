# 2026-12-15 地图、全局规划与任务桥接基线

Ubuntu 22.04.5、ROS 2 Humble，独立域 161，仅本机。以 `81c17086` 的独立测试构建和原导入 P1_Planning 为基准。对照任务 2.1–2.4、3.1–3.4、3.6 及 S25。每项都已执行，异常也保留在结果中。复核现有证据可在此目录执行 `python3 -B check.py`，不需要 ROS。

## 地图和 GP

[服务与话题记录](map-gp.json) 含 73 条观测。地图摘要取 ROS 字段转为有序字典后按键排序生成的 JSON，含图时间戳，不能直接跨启动比较。逐字段比较了服务及下一份周期图，避开 CDR 填充字节差异。地图服务响应中没有业务成功位。`mb_loads` 只统计 ROS 日志中 MB 首次收图次数，排除 glog 重复行。

| 任务 | 输入与实测 |
| --- | --- |
| 2.1、R4、S02/03 | 15 次换图时服务和后续周期图一致，MB 首图日志始终 1 次。有效图 3/2/0 换成非法 JSON 后图摘要不变，仍能走 AB、BC，查询后诊断 DEGRADED、MAP_UNAVAILABLE。恢复 3/2/1，删除 0/0/0 并报 GP3001，重建 3/2/0。热更空文件和缺 features 仍沿用前图，缺端点 GP3005。另行冷启 [空文件](cold-empty.json)、[缺 features](cold-missing_features.json)、[非法 JSON](cold-invalid_json.json) 均 0/0/0，先 FAULT、MAP_LOAD_FAILED，普通请求 GP3001。 |
| 2.2 | 方向 108 沿 AB、BC 输出 3，104 车头为 0 报 GP6004，改 π 后两段输出 2。平行边选 AB2、BC。贝塞尔和核心库正负半径圆弧可走。0.099999/0.1/0.100001 m 分别从 0/0/0.100001 m 起步，1 rad 起始航向和 1.57 rad 转角的等号及低侧成功，高侧分别 GP6004/6003。同节点 same_mode，图外起终点 GP4001/4002。配合独立构建的 direct_decoder、road_geometry、plan_validation、dji_failure 测试。 |
| 2.3 | 同一 GP 首次 11 报 GP2010，10 成功后缺 TF 的 11 报 GP1002。x=5 的 60 秒旧点云和新点云、x=15 的新点云各让唯一通路封闭，均 GP5006。x=500 清障后 11 成功，新任务 BC 成功。[核心库对照](core.txt) 用相同几何验证命中 AB 或 BC 的权重 10→10¹³，另一条不变。规则失败前已写入 ABC，下一次 11 可沿用。 |
| 2.4 | 12 无 park 报 GP2009，唯一 park 到 B，两个 park 的 6 次结果为 C、C、C、C、B、C，随机次序不设固定期望。转角 1.570001 rad 在普通 10 和仅 A、C 的 40 首段失败，40 经 B 后续段成功。[插点规则](core.cpp) 令 AB、BC 变为 AD、DC，缺点 GP7002。**TSP 标识对应未通过**。过滤前 5 次 B、C 配 10、20 m，过滤 B 后 5 次都把 C 的坐标 20 m 配给 B。 |

## 任务、桥接和诊断

[桥接输出](bridge.json) 与 [MB 内部观测](bridge.trace)、[关键事件](events.log.txt) 配套使用。测试端广播仿真时间和 TF，发送 Action，代替 LP 发送规划阶段或控制阶段结果。仅栅格一组另启动 LP，屏蔽其控制回路。独立 LD 输入为 MB 桥接话题，路径经中继注入变化，LD 决策输出重映射，便于单独考察旧帧。未启动车辆控制器，不用本组推断实际行驶。

| 任务 | 观测 |
| --- | --- |
| 3.1 | [0.299 rad](segments-join.json) 合并 402 点，[0.301 rad](segments-split.json) 与[反向](segments-back.json) 各 201+201 点。[4 点短段](segments-short.json) 即便到达位假仍切段，下一段限速 0.75，首帧 nav_limit 仍为 1.5。[停车](segments-stop.json) 与[定时等待](segments-wait.json) 各 198+203，后者约 3.08 s。[定位区](segments-locate.json) 开启 need_locate_stop 后 160+81+159，两次放行。[交叉检查](segments-cross.json) 160+241。除定时外，等待 350 ms 后分别发送 /up_control、/locate_control、/crosscheck_control，放行后首帧各携带曲线。8 次 Action 均 4、finsh=true。 |
| 3.2、S06/07 | 图外反馈 2、21，Action 6、finsh=false。0.05 m 近目标和 0.1 m 同节点均 4、true，不进控制循环。行驶中取消 5、false，下一任务首帧带曲线，随后成功。错误 14 加 x=5 障碍，重规划失败保留 currentcurve/lastcurve=0/0，下帧无新曲线。清障再触发时提交 0/−1，下帧重新带曲线。暂停本试验的 GP 进程 10.8 秒，MB 等待约 10.0002 秒后记录超时，转普通请求，重新发曲线且 Action 4、true。 |
| 3.3、R1 | 指定序号人为延长锁间间隔 35 ms。第一次读到规划序号 1001、未到达、8 点，第二次读到旧控制序号 1000、到达、0 点。反向次序先读旧控制 1003，再读规划 1004。两次 /nav_error_code 均 0。缺帧超时回 9，不发 DeciderOutput，延迟 280 ms 的结果仍成功。仅证明可构造混帧。 |
| 3.4、R3 | [本机完整城区图](city.json) 20,824 条边均双零，GP 挂接 -1/6038/-1:0，MB 首段 817 点两侧全 0，宽约 3.2 m。路宽和地图元素均无效，原因均为 invalid pointwise road width or geometry。合成图两侧各 1 时两者有效，宽 7 m。[原注册测试](width.txt) 核对空数组回退、18→3→18 m 变宽、长度不齐和非有限值拒绝。5×1 栅格、原点转 π/2，输入 −1、64、65、99、100，LP 缓存为 0、0、0、0、255，MB 发给 LD 的占用格心为 x=−0.5、y=2.5/3.5/4.5。缺 TF 后 LP 缓存同值，LD 输入无效且清空。 |
| 3.6、R5 | plan_status −1/0/1/2/3 映到 0/0/1/2/2。错误 3/4/14/18 均映 failure_code=0、trajectory_safe=false，LD 失败计数 0。连续第 4 次错误 3 反馈 22 后终止。错误 4 先反馈 7，显式把等待改为 1 秒后第 11 次发起 11。14 触发重规划，18 样本未触发。路径侧移 1000 m 仍匹配，清空点列后失配并要求恢复，恢复点列后清除。旧路径窄道帧带 need_stop=true，换路后仍覆盖 0.125 m/s，制动位仍假。 |
| S25 | [原装 MB](health.json) PID 82462，连续 5 次缺帧，错误均 9、决策输出均 0 条。健康快照 6–9 为 DEGRADED、DEPENDENCY_TIMEOUT，均有活跃 MB/9。其间收到同 PID 心跳 4、5。结果恢复后快照 10–13 为 UNKNOWN，14 起为 OK。 |

本机城区图摘要 3b9b00…498f 与 12 月 12 日 Windows 生成的 c14942…35c2 不同。源 XODR 和连接审计摘要相同。本组按 Linux 实图记录，未证明两份地图字节一致。

### 记录格式

- `original`、`display`、`business`、`executed` 分别对应 ori_route_、global_path_、global_route_、ctx.global_path。`display` 只有展平点数，`merged` 是展平前合并段。各段依次为 points、orientations、curs、vels、llanenum、rlanenum、lanewidth 的长度、方向、限速。按出现顺序从 0 编号。
- `input` 为秒、纳秒、currentcurve、lastcurve、has_curve、当前方向、当前限速。`goal` 和 `consume` 为两次锁内读取的秒、纳秒、阶段、计算序号、到达位、局部路径长度。到达或短段分支不进入第二次读取。
- `bridge` 为状态、失败码、轨迹安全位。`ld` 为路径匹配、失败计数、恢复请求、失败码，采样最近一帧，可能滞后。测试端 latency_ms 包含接收与调度开销。心跳时间戳为 ROS 纳秒，received_ns 与健康 mono_ns 为本机单调纳秒。

## 复跑

以下从仓库根执行。设置 RUN 为本次独立导出和测试构建的父目录，含 算法/P1/src 和 test/build、test/install、test.log。脚本会重新写入本目录对应观测文件。每次启动日志另存于各自打印的临时目录。使用本机已导入的 P1_Planning 及已生成城区地图，避开同域其他 ROS 任务。

```bash
set -eo pipefail
source /opt/ros/humble/setup.bash
source S/runs/tad-sim/modules/P1_Planning/install/local_setup.bash
export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=161
E=openspec/changes/baseline-p1-planning/evidence/dec15-map-mb
BIN=$(mktemp -d)
I="$RUN/test/install"
unset OBS_BIN
/usr/bin/python3 -B "$E/probe.py"
for case_name in empty missing_features invalid_json; do
    /usr/bin/python3 -B "$E/cold.py" "$case_name"
done
/usr/bin/python3 -B "$E/city.py"
/usr/bin/python3 -B "$E/health.py"
c++ -std=c++17 -I"$I/include" "$E/core.cpp" -L"$I/lib" -Wl,-rpath,"$I/lib" \
    -lroute_planner_core -lplanning_fault -lgeo_lib -lglog -fopenmp -o "$BIN/core_probe"
"$BIN/core_probe" > "$E/core.txt"
sed -n '/PASS merged wide\/narrow\/wide boundary geometry/,/PASS actual LD input publisher/p' "$RUN/test.log" > "$E/width.txt"
/usr/bin/python3 -B "$E/instrument.py" "$RUN/算法/P1/src" "$RUN/test/build" "$BIN"
export OBS_BIN="$BIN"
/usr/bin/python3 -B "$E/bridge.py"
for case_name in join split back short stop wait locate cross; do
    /usr/bin/python3 -B "$E/segments.py" "$case_name"
done
/usr/bin/python3 -B "$E/check.py"
```

[插桩脚本](instrument.py) 复用 colcon 的 Unix Makefiles 编译、链接参数，仅在独立目录替换两个编译单元，未改原构建和部署包。原始源码按摘要校验。结果受调度影响，尤其双锁注入和首帧时序。核验脚本针对本次实测值，后续若异常消失也会提示差异。
