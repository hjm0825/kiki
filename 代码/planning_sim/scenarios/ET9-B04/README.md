# ET9-B04 道路几何收窄（输入适配缺陷复现）

2026-11-10 D4-R06：本scene.json及7文件地图资源未变，停止态选择上述原包→启动→实际LoadScene→唯一60米任务已走通；后轴恢复误差7.75e-7米，车辆自然到点。修复版输入现为18/3/18，但LD无可信入口、中心线全空，B04功能仍失败。使用下方操作可复现当前原生表现；旧“输入始终18米”仅适用R04修复前版本。B01已真实恢复停机，GUI未验。[R06完整报告](../../runs/extra-task-9/20261110/b04-runtime-04/README.md)。

2026-11-09 D4-R05：move_base输入转换现已修复并通过节点回归；本场景及资源未改，修复版实际加载/行驶/窄道通过仍待重验。下方R04结果属于修复前版本，保持原失败证据。[证据](../../runs/extra-task-9/20261109/pointwise-width-01/README.md)。

2026-11-09 D4-R04：已由原SaveScene生成[scene.json](scene.json)，同世界LoadScene和一次60米任务实际验证。车辆自然到点，但输入转换使LD全程收到18米路宽、未识别窄道，**B04功能未通过**。这是本版输入缺陷复现场景，GUI尚未验证；下方旧“无scene.json/待批准”记录保留为历史。

- 版本：父库fearture@9d3d3017及D4-R02已验证的既有未提交差异、地图子模块41d39299；本轮生产未改。[388项来源与运行结果](../../runs/extra-task-9/20261109/b04-runtime-03/README.md)。
- 地图包：`2b624f3fe54071bdf71e9effeeb055034a1ac39856eb2c6b90a7aba5b2e6e0d5`；[manifest](../../maps/imports/et3-2b624f3fe54071bdf71e9effeeb055034a1ac39856eb2c6b90a7aba5b2e6e0d5/map_manifest.json)。7个小型源/地图/配置/几何/OpenDRIVE/清单文件共19,383字节是必要资源，见[身份清单](../../runs/extra-task-9/20261109/b04-runtime-03/scenario-resources.json)。
- 布局：原30/20/30米三段，物理宽19.5/4.5/19.5米、期望算法宽18/3/18米；自车后轴从道路10米到70米，窄段位于任务起点后20～40米。空对象/自动运动列表；scene schema6、path_base=scene_directory，相对map/spec路径随工程解析。
- 实测：恢复后轴误差8.79e-7米；任务71.890秒自然SUCCEEDED、终点误差0.010756米，碰撞/drop/writer错误0，录包31,349条完整。GP逐点保留路宽变化，但move_base转换使用首段curve.limit，使路宽/边界始终18米；未触发LD窄道。不能把正常驶过解释为窄道算法通过。

## 复现操作与边界

先确保仿真停止并选择上述精确道路包，再从工程根运行`./start_simulation.sh`。当前收尾已恢复B01；直接在B01世界LoadScene本文件会按现有约束拒绝跨世界恢复。选择包可沿本批已经使用的map_bundle函数；在工程根执行：

```bash
source /opt/ros/humble/setup.bash
source ws/install/setup.bash
venv/bin/python3 - <<'PYCODE'
from pathlib import Path
from carla_sim_adapter.map_bundle import load_activation, verify_activation, commit_active_map
root = Path.cwd().resolve()
assert (root / 'start_simulation.sh').is_file()
assert not list((root / 'runs/.simulation-session').iterdir()), '先正常停止当前仿真'
activation = load_activation(root / 'maps/imports/et3-2b624f3fe54071bdf71e9effeeb055034a1ac39856eb2c6b90a7aba5b2e6e0d5/map_manifest.json')
verify_activation(activation)
commit_active_map(root, activation)
PYCODE
./start_simulation.sh
```

这是既有停止态包选择入口；本轮实际走通的是ImportMap/Apply生成此世界→SaveScene→同世界LoadScene→任务，未额外重跑上面整段启动命令。世界就绪停稳后，在场景路径输入框选择本目录scene.json，点击“恢复”，等恢复/停稳后点击“开始”；服务对应/sim/load_scene和/sim/start_task。无需重新摆放车辆/目标/障碍。预期在本版看到车辆通过物理窄段，而LD输入仍18米、无窄道行为；修复版本应重新登记结果，不覆盖本次失败。

使用后按原stop_simulation.sh停止。需要回B01时同理停机选择B01原完整包，再启动并加载B01；LoadScene自身不能跨地图选择。本次该B01恢复流程已经实际验证。定义与必要地图资源随有效工程保留，原始会话/录包按报告仅引用，不自动迁移或删除。

## 历史准备记录

2026-11-09 D4-R04补验获直接批准：仅修正采集的道路请求身份，按原场景/任务执行；当前仍无真实scene.json或任务结果。[补验批次](../../runs/extra-task-9/20261109/b04-runtime-03/README.md)。

2026-11-09 D4-R03准备再次停止：采集Preview用了错误的空道路身份，服务正确拒绝；未Apply/SaveScene/StartTask，仍无scene.json。B01已真实恢复停机。R04仅修正采集身份的补验待批准，[失败与恢复证据](../../runs/extra-task-9/20261109/b04-runtime-02/README.md)。

2026-11-09 D4-R03已明确批准，开始按原30/20/30米几何实际配置、保存/恢复并执行一次60米任务；当前尚无scene.json/运行通过结论，不提前标为可用。[新批次](../../runs/extra-task-9/20261109/b04-runtime-02/README.md)。

2026-11-09：D4-R02已修复平地图出生越界，并实测原ImportMap切换、物理支撑和地图服务；随后实际恢复B01并停机。B04道路配置与窄道任务仍未执行，仍无可加载scene.json，不标可用。[修复与证据](../../runs/extra-task-9/20261109/flat-startup-01/README.md)。下方保留原准备失败。

只有[route-source.json](route-source.json)地图源，尚无真实保存的scene.json，不能经场景加载入口复现完整B04。80米三段共线道路30/20/30米，车道数6/6→1/1→6/6、lane_width=1.5；计划自车后轴从道路10米至70米。静态生成的物理宽19.5/4.5/19.5米与LD预期宽18/3/18米分开核验。

2026-11-06一次准备运行只完成新源图导入：平地图固定出生点位于地面外，实测持续下落，三维停稳等待失败；未执行道路配置、任务或窄道验收。收尾LoadScene不能跨图选择B01，活动指针仍在该新平地包，恢复补充D4-R00待批准。不得将地图源标为可用场景，也不建议直接重跑或手工换坐标制造通过。

[本批来源、失败与恢复方案](../../runs/extra-task-9/20261106/b04-runtime-01/README.md)。原B01/B02/B03与生产源码未改，新增地图和原失败证据保留，无自动清理。
