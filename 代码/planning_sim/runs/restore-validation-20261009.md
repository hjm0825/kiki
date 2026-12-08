# 精简仓库恢复脚本验证

- 日期：2026-10-09
- 状态：**PASS**
- 验证位置：`/tmp` 隔离精简副本
- 外部输入：只读复用完整工程中的 CARLA 0.9.16 与 venv，用于避免重复解压 27 GB；
  ROS2 工作区在精简副本内从空构建目录重新生成

## 结果

- CARLA 0.9.16 结构检查通过；
- venv Python 3.10、`carla==0.9.16` 检查通过；
- 同一解释器导入 `carla` 与 `rclpy` 通过；
- `colcon build --symlink-install --parallel-workers 4` 完成；
- 28 个包全部构建成功，用时约 1 分 43 秒；
- `carla_sim_msgs`、`carla_sim_adapter`、`carla_sim_rviz_panel`、`move_base`、
  `route_map_server` 安装态发现通过；
- 安装态导入 `carla_sim_msgs` 通过；
- `simulation.launch.py --show-args` 解析通过。

构建中 `decider`、`local_path_planner`、`move_base`、`route_map_server` 和
`route_planner` 输出原源码已有的编译警告，没有编译错误。

## 边界

本次没有重复解压实际 8.3 GB CARLA 压缩包，也没有启动 CARLA GUI；压缩包的固定
大小、SHA256、临时目录解压和原子移动逻辑已写入恢复脚本。交付后首次真实恢复仍应
保留 `runs/restore/<时间>/` 报告，并在脚本 PASS 后执行一次联机启动确认。
