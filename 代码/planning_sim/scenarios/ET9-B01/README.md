# ET9-B01：无障碍40米直路

2026-11-09 D4-R04收尾：执行B04任务后，原B01完整包重新选回，原入口实际LoadScene恢复本文件，位置/航向误差0、物理停稳并正常退出，零恢复任务；本文件字节保持。[本次恢复](../../runs/extra-task-9/20261109/b04-runtime-03/recovery-01/result.json)。

2026-11-09 D4-R02新版恢复检查：平地图出生修复后，原入口实际LoadScene恢复本场景，位置/航向误差0、物理停稳、零任务后正常停机。仅补恢复证据，不把此前M3自然任务写成修复后重跑；scene.json保持。[新版恢复](../../runs/extra-task-9/20261109/flat-startup-01/README.md)。

2026-11-09追加验证：M2注册地图子模块41d39299后，M3只读加载本场景并执行一次自然任务，52.684秒SUCCEEDED、终点误差0.018154米，524条KEEP关联LP消费；录包22,803条完整，正常停机。scene.json未改；本轮未重跑取消或GUI，原D1结论按原版本保留。[M3来源与结果](../../runs/extra-task-9/20261109/rms-runtime-01/README.md)。

[scene.json](scene.json)已通过真实保存、恢复、自然到达及起步后取消验证（2026-11-06）。GUI按钮操作和视觉仍待人工核验，服务/整车通过不代替GUI通过。

- 用途：验证真实空对象输入、关联轨迹、LD有效KEEP、LP实际消费与原控制链自然到达；同场景另验证一次起步后取消。
- 版本：父库9d3d3017及A/B/C1/C2/C3、D1-R01未提交候选；固定文件身份见[D1最终清单](../../runs/extra-task-9/20261106/b01-runtime-01/verification-final.json)，不代表任意分支均通过。
- 资源：地图bundle `bb4ef84e934f540a5949cc2d3cb70c4cc49bcac8c1a8c082ee64445520fe0ff0`，effective SHA `e39b805675fb7c0e352c24fa2b59a6b9e5a1fa8ceb3e5813437497b9939920bc`、world SHA `f1fb3f00906d8522b291ea7ab5b95f9f3183fca57a7bf930cd55a0c26392b4a8`；Tesla Model3规格SHA `a98bdc247e0cf0878d571ac2b99d4b51fae280fd8cc571c7b99a3b3b595023f8`。
- 布局：l_53中心线，后轴起点约(382.993515,-228.328464)，目标(342.993745,-228.468404)，向西；无静态/动态对象、自动运动列表为空。schema v6，path_base=scene_directory；运行所需地图和规格均为相对路径，map.original_path/import_report仅保留历史出处。

在本工程根运行`./start_simulation.sh`，等待空闲和停稳。在RViz场景路径输入框选择本文件绝对路径，点击“恢复”，等恢复与持续停稳条件满足后点“开始”；对应已实测入口为`/sim/load_scene`和`/sim/start_task`。不需要重设起点、目标或对象。期望LD有效KEEP、LP允许原规划，车辆约40米后自然SUCCEEDED并停稳。取消回归是同场景再恢复/开始，车辆起步后点取消；取消不是场景自动事件。

实际：自然任务执行52.055秒，终点位置误差0.02924m；518条有效KEEP完成轨迹与LP状态关联，原生接受/执行日志各52条抽样吻合。另一次起步后取消CANCELED，撤销控制并停稳。两任务碰撞、记录丢弃、writer错误均为0，录包实际完整性核验通过。具体时间/逐帧不保证重现；GUI尚未实测。

[D1报告](../../runs/extra-task-9/20261106/b01-runtime-01/README.md)保留此前恢复请求过早被拒绝、错误规格路径和采集状态名误判。错误场景原件在该批before/d1-r01/scene-failed.json；当前文件由修复后真实SaveScene重存，没有手工修改JSON。定义/说明随有效工程保留，大型地图与录包沿报告引用，不自动复制、归档或删除。
