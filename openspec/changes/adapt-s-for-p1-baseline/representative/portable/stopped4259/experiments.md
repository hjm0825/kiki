# 4259 停派的独立复核与反例

> [Git 交付说明](../../../README.md)。本页源自 `stopped4259/experiments.md`。原始摘要、命令和路径以采集机为准，标注“采集机”的材料须在原目录查阅。

[停派结论与原始证据](README.md)　·　[控制周期与时钟契约](../../source-contract.md)　·　验收前的回归记录（采集机）

**2026-12-26 停派后复验**　全套回归（采集机）共 3,444 项通过，用时 295.67 秒。其中 97 项专项测试和原件复核（采集机）又单独执行了一遍。独立脚本仍在第 1,822 周期发现缺口。两组本机 ROS 合成实验各执行两次，共 26 例，复现了相同的事件关系。实跑没有追加。复核记录（采集机）列出三次实跑的版本、各自结论、原始计时、回归命令及 39 份程序和证据的文件摘要。

## 两类独立检查

[只读检查](../../read_stopped.py)先核原始清单、服务退出、两路监测和前后状态，按正式控制日志和实收记录查冲突。原始报告使用独立的 formal-finished.json（采集机） 中的清单摘要。它不读取正式批次库。[停派核对](../../wait_stop_4259.py)再以只读方式核对本次和前一份批次库、实际部署文件、原始计时、实收前缀和无法解释的最后一轮。两者只输出旁证，均无放行能力。

[独立周期定位](../../stopped4259/audit_4259.py)只借用实录解包，从 CDR 原文字节重建数据，对每条实收按同线程发布区间独立定位，显式列出未覆盖的区间。另由[控制脚本](../../stopped4259/control_4259.py)从每一帧和控制原始字节核查有效任务、执行时效、拒控、首尾帧与停后运动。几何是离散帧的外廓复算。控制的发送回执不能证明对方接收，更不能证明业务通行授权。

## 独立反例

- 上轮跨进程对照（采集机）证实变动单次等待参数时可复现相邻周期交错。同一就绪轮内全部执行后，22 对积压样本可按序收到。故意推迟 W 仍须拒绝。
- [末帧操作时序测试](../../stopped4259/test_terminal_gap.py)用实装步骤、就绪轮、监听回调和整行读取代码，配合合成执行器时钟。已有完整前缀，末次就绪集合已定或读日志尚未结束时引入下一对消息，两份控制日志一致且未读尾部无控制行，原核验仍可报告停派。额外执行 1、2、8、32 轮后同样可以在最后一轮之后插入新事件。另覆盖仅 E 就绪、跨步、半行、帧前未读、真实帧外周期及 Q26.1 的第二轮边界。
- [独立匹配反例](../../stopped4259/test_audit_4259.py)、[停派与缺口反例](../../test_wait_stop_4259.py)和[发布区间反例](../../test_wait_cycle_review.py)包含同载荷替换、同一周期重复、缺失、相邻周期乱序、断续序号矛盾、错线程、控制提前返回、同轮分支跨界。缺少源序号时保留未知，不能把两个可用序号之间的缺失字段解释为连续证据。

## 真实 ROS 进程的合成实验

本机 Humble，`rmw_fastrtps_cpp`。ROS 仅使用本机独立域。合成节点不运行 P1、C1、SDK 或正式场景。两条写通道深度 1，监听深度 100，走实际监听、执行器及原帧录制回读。日志用发送端合成，原生读界按合成字节数设定。每次发布 W 后发送进程人为停留 100 ms，便于明确区分中间件接收和执行器取数。实验用于判断机制是否可能，不能由此估算生产开销、概率或给 4259 归因。

[就绪轮探针](../../wait_terminal_probe.py)的第一次（采集机）和第二次（采集机）各 6 项安排，结果一致。每例都有一对已收前缀，表内为原截止时的总数。追加取证在原截止后，未写回原帧。

|第二周期的相对时机|原截止 E / W|原截止后另取 E / W|结论|
|---|---|---|---|
|最后一轮前两条均已就绪|2 / 2|0 / 0|按实收对齐|
|最后一轮执行其他回调时发布|1 / 1|1 / 1|接收早于截止，取数晚于截止|
|E 已就绪，W 在本轮中发布|2 / 1|0 / 1|同周期两条可能分属两个就绪集合|
|末轮返回后、截止前发布|1 / 1|1 / 1|空轮结束不能证明之后不会有消息|
|原时间界后完整发布|1 / 1|1 / 1|帧外对照，另有 3 行完整控制日志|
|预先加 32 个空轮，再在最后一轮中发布|1 / 1|1 / 1|仍出现同样缺口|

[选择原两条订阅的对照](../../wait_observe_probe.py)保留原时刻 `t0`，再以零等待只查原监听，取时 `t1`。这是同一次实验里先后取得的两份观察，没有替换原截止。见第一次（采集机）和第二次（采集机）各 7 例。两次分支和实收结果一致。

- 在 `busy`、`split` 中，两路在原截止前已被中间件接收，额外观察才取到遗漏项。在 `after_end_W` 中，W 在原截止后才发布，补取后同样两对齐全。这个对照说明后取的相同数量无法区分原窗口归属。
- `adjacent` 保留 E3 先于 W2 被取出的反例。`two` 每个订阅只取一条，积压两轮时仍缺一对。`after_selection` 的已读前缀核对正常，另有 3 行在新时间界内却未读，仍不完整。`early` 在原截止前已收齐，额外观察不得重复。
- 14 次试验中，同时就绪的一条无关订阅、一个 guard 回调和一个待执行任务均未被专用等待集合提前消费，恢复普通执行后各执行一次。没有验证它们原有的相对先后，也未覆盖生产中的真实动作、许可、定时器和控制任务。零等待只约束等待，不限定处理或查询开销。额外观察没有部署到 S。

## 在仓库根目录复核

先确认没有正在运行的采集或回放。4259 专用程序拒绝活动写入者、事务侧文件或已转存现场。若条件不符，保留冲突，勿移除任何锁、历史文件或标志。

```bash
D=openspec/changes/adapt-s-for-p1-baseline
R=$D/representative
T=S/tools/tad_sim
PY=S/venv/bin/python
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/S:$PWD/S/maps:$PWD/$T:$PWD/$T/probes:$PWD/$R"
set -eo pipefail

# 校对停派时的程序、证据和控制台记录
"$PY" -B - <<'PY'
from review_index import HERE, read, sha, check
record = read(HERE / "timing-regression-4259.json")
for name, expected in record["sha256"].items():
    check(sha((HERE / name).read_bytes()) == expected, name)
for section in ("regression", "focused"):
    item = record[section]
    check(sha((HERE / item["output"]).read_bytes()) == item["output_sha256"], item["output"])
check(record["allow_continue"] is False and record["three_trial_stability"] is False, "停派状态不符")
PY

# 只读小凭证与合成反例，不读取批次库
"$PY" -B -m pytest -q --tb=short -p no:cacheprovider \
  "$R/test_wait_cycle_review.py" "$R/test_read_stopped.py" \
  "$R/test_wait_stop_4259.py" "$R/test_wait_observe_probe.py" "$R/stopped4259"

# 4259 只读复算。返回 1 表示成功核对停派旁证且依然禁止放行
rc=0
result=$("$PY" -B "$R/wait_stop_4259.py" --check) || rc=$?
test "$rc" -eq 1
printf '%s\n' "$result" | grep -Fx '4259 停派旁证相符，仍禁止放行 2f36ccb3055f4f6f57962a88ca7226cca268e692e2b7539f379e679ac5829938'
"$PY" -B "$R/stopped4259/control_4259.py" --check
"$PY" -B "$R/stopped4259/audit_4259.py" | "$PY" -B -c 'import sys,json
from review_index import HERE,digest,read,check
d=json.load(sys.stdin)
check(digest(d)==digest(read(HERE/"stopped4259/audit-4259.json")), "周期复算不一致")
print(digest(d))'
"$PY" -B "$R/wait_space_4259.py" --check
```

[空间程序](../../wait_space_4259.py)加 `--check` 只复核当时的派发依据与快照算式。去掉参数会读取磁盘当时的实际分配块，原件目录先从副本中扣除再单列为诊断，按分类取历史高水位。报告本身也占用空间，复查时结果可能增加。不修改正式预算。

以下操作要加载冻结的 ROS 消息环境。前两车可从原件复查。运行两个探针仅产生独立域的合成测试，时间数值每次不同，比较顺序、次数和截止关系。测试及回放须避开正式性能采样。

```bash
source /opt/ros/humble/setup.bash
source "$PWD/S/runs/tad-sim/modules/P1_Planning/install/local_setup.bash"
export PYTHONPATH="$PWD/S:$PWD/S/maps:$PWD/$T:$PWD/$T/probes:$PWD/$R:$PYTHONPATH"
export ROS_LOCALHOST_ONLY=1
for item in s-q11-nhbconvi/4266 s-q11-os3mos4a/4258; do
  src=${item%/*}
  slot=${item#*/}
  "$PY" -B "$R/validation_versions.py" "$src" | "$PY" -B -c 'import json,sys;from review_index import read,digest,HERE;doc=json.load(sys.stdin);assert digest(doc)==digest(read(HERE/("validation-versions-"+sys.argv[1]+".json")))' "$src"
  "$PY" -B "$R/wait_pause_review.py" "$src" --partial --slot "$slot" --check "$R/wait-pause-$src.json"
  "$PY" -B "$R/wait_pause_car.py" "$src" --check "$R/wait-car-$src.json" > /dev/null
  "$PY" -B "$R/wait_cycle_review.py" "$src" --check "$R/wait-cycle-$src.json"
  "$PY" -B "$R/wait_car_geometry.py" "$src" --check
done
"$PY" -B "$R/wait_terminal_probe.py"
"$PY" -B "$R/wait_observe_probe.py"
"$PY" -B -m pytest -q --tb=short -p no:cacheprovider S/adapter S/maps "$T" "$R"
openspec validate adapt-s-for-p1-baseline --strict
```
