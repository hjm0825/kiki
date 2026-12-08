# Git 克隆与环境恢复说明

日期：2026-10-09  
状态：精简仓库恢复契约  
范围：从 Git clone 恢复 CARLA 0.9.16 + ROS2 Humble 仿真工程

## 1. 恢复目标与边界

Git 保存源码、地图、配置、启动入口、长期文档和小型验收摘要。以下内容由恢复过程
生成或从外部介质提供，不进入普通 Git：

- `packages/CARLA_0.9.16.tar.gz`；
- `vendor/`、`venv/`；
- 根目录及 `ws/` 下的 `build/`、`install/`、`log/`；
- 运行时 `log/`、rosbag、逐消息 JSONL 和大型 glog；
- 完整原始工作树压缩包。

恢复脚本不安装系统软件、不执行 sudo、不修改工程外配置。新机器必须先具备 Ubuntu
22.04、ROS2 Humble、colcon、C/C++ 编译工具和 Python 3.10 venv 支持。

## 2. 唯一外部输入

将 CARLA 官方 Linux 包放到：

```text
<工程根>/packages/CARLA_0.9.16.tar.gz
```

脚本要求：

- 文件大小：`8346095504` bytes；
- SHA256：`09e3ebb28df17962f0c997e66f4b914ad5ea6f1d6a6dbbf13c9f87eb38346d57`。

校验不符时停止，不解压、不覆盖已有安装。

## 3. 一键恢复

在工程根目录执行：

```bash
./restore_environment.sh
```

脚本依次完成：

1. 检查系统、ROS2、构建工具、地图与源码；
2. 校验并原子解压 CARLA 到 `vendor/carla-0.9.16/`；
3. 使用 `--system-site-packages` 创建 `venv/`；
4. 从 CARLA 安装包内部安装 CPython 3.10 wheel，不访问 PyPI；
5. 验证同一 Python 可导入 `carla` 与 `rclpy`；
6. 在 `ws/` 执行统一 `colcon build --symlink-install`；
7. 验证安装态包、启动文件、消息接口和关键入口；
8. 将过程写入 `runs/restore/<时间>/`。

恢复过程可重复执行：完整 CARLA 和 venv 会复用，工作区进行增量构建；残缺或版本
不匹配的目录不会被自动覆盖，应先人工核对。

## 4. 成功标志

恢复报告应为 `PASS`，并且存在：

- `vendor/carla-0.9.16/CarlaUE4.sh`；
- `venv/bin/python`，可导入 `carla`、`rclpy`；
- `ws/install/setup.bash`；
- `carla_sim_adapter`、`carla_sim_rviz_panel`、`move_base`、
  `route_map_server` 的安装态包；
- `ws/install/carla_sim_adapter/share/carla_sim_adapter/launch/simulation.launch.py`。

随后执行：

```bash
./start_simulation.sh
```

真实运行通过仍以 RViz2 五项就绪、CARLA 联通和既有阶段验收标准为准；恢复脚本
PASS 只证明环境与安装态已重建，不替代联机仿真验收。

## 5. 证据与完整备份

Git clone 不包含历史 rosbag 和大日志。完整证据的外部保存范围见
`runs/GIT_EVIDENCE_SCOPE.md`。迁移前完整只读 `planning_sim1` 副本是这些原始证据和
CARLA 二进制的恢复来源，精简仓库不得反向覆盖它。


## 6. 2026-10-10目录统一与执行顺序

仓库根目录即工程根目录。本机路径为 `/home/leador/planning_sim/`；不再进入
`planning_simulation/` 子目录。先提交并上传迁移版本，再运行恢复脚本。
恢复时重新生成 `venv/`、`ws/build/`、`ws/install/`，不从旧工程复制含绝对路径的
生成目录。CARLA 安装包仍需自行准备，Git 不包含该二进制。

在 Codex 中打开仓库根目录即可读取 `AGENTS.md`，并阅读
`docs/工程迁移与当前开发状态.md`。Codex 本身的安装、登录、工程信任和本机权限
由用户环境管理；恢复脚本不写 `~/.codex`、不启用旧 hooks、不修改系统配置。

历史原始日志、rosbag、大型 JSONL 和完整源码快照仍在
`/home/leador/planning_sim1/`。历史文件中的原始绝对路径保留，不伪造迁移后运行。
Git clone 只恢复源码与已提交的小型证据，不能恢复这些未提交的大型原始证据。
独立完整备份的保存位置与校验仍需用户后续落实；本地只读副本不等于异机备份。
