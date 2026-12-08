# Planning Simulation

CARLA 0.9.16 + ROS2 Humble 决策规划仿真工程。

本仓库只保存可审阅、可重建的源码、地图、配置、长期文档和小型验收摘要。CARLA
发行包、Python 虚拟环境、构建产物、rosbag 与原始大日志不进入 Git。

## 从 Git 恢复

1. 使用 Ubuntu 22.04，并预先安装 ROS2 Humble 及工程系统依赖。
2. 将官方 Linux 包命名为 `CARLA_0.9.16.tar.gz`，放入 `packages/`。
3. 在工程根目录执行：

   ```bash
   ./restore_environment.sh
   ```

4. 恢复报告通过后执行：

   ```bash
   ./start_simulation.sh
   ```

完整约束、恢复步骤和验收标准见
[`docs/04_使用与维护/Git克隆与环境恢复说明.md`](docs/04_使用与维护/Git克隆与环境恢复说明.md)。


## 当前开发入口与状态

仓库根目录即工程根目录；本机统一为 `/home/leador/planning_sim/`，不再使用嵌套的
`planning_simulation/`。在 Codex 中打开仓库根目录，从 `AGENTS.md` 和
[当前开发状态](docs/工程迁移与当前开发状态.md)恢复项目上下文。
文档分类和当前需求入口见[docs 文档导航](docs/README.md)。项目 `.codex/`
不是必需输入；不复制旧的已停用 hooks，不从仓库恢复账号、密钥或个人会话。

2026-10-10迁移只核验文件与恢复入口，未运行恢复、构建或联机仿真。先上传本次
迁移版本，再按恢复说明运行 `./restore_environment.sh`。恢复 PASS 只证明离线环境
和安装态，不代表 S8 原生障碍减速停车重新验收通过。
