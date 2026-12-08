# Git 克隆与环境恢复说明

2026-11-10 ET9-COMMIT-20261110-01：按用户最新授权将既有成果纳入本地Git提交；decision_planning已提交`b47a6566`，move_base已提交`603b1d7c`，主仓库固定这两个新指针及地图`41d39299`并携带本记录。修改内容、验证、资料边界和人工push命令见[提交记录](../../../runs/extra-task-9/20261110/commit-01/README.md)。ET9已完成、已知缺陷待修改；下方“不提交/未提交”为此前历史，push仍由用户执行。

日期：2026-10-09  
状态：精简仓库恢复契约  
范围：从 Git clone 恢复 CARLA 0.9.16 + ROS2 Humble 仿真工程

## ET8 子模块开发与恢复（2026-11-04）

ET8开发分支已采用六个子模块，历史master仍保留原布局。新克隆需要公司GitLab权限和内网，先取得主库及其锁定的子模块提交，再运行环境恢复脚本：

2026-11-09 ET9 M2更新：当前A工作区新增第七子模块`ws/src/route_map_server`，固定`41d39299a6b898b3c750e9a8b152688ed59aa501`；父库转换仅暂存，未提交/发布，远端父库仍按其已发布版本决定是否包含该gitlink。用户已报告地图子库推送，本地跟踪一致，但Codex独立远端取回受TLS错误限制，仍待验证。本机由无共享对象的独立副本注册，origin和.gitmodules均为真实公司URL，运行不依赖pending。详见[M2报告](../../../runs/extra-task-9/20261109/rms-gitlink-01/README.md)。

```bash
git clone --branch fearture --recurse-submodules https://gitlabs.leador.com.cn/imd/robot/corefunction/planning/planning_sim.git planning_sim
cd planning_sim
git submodule status --recursive
./restore_environment.sh
```

上面仅适用于尚不存在的目标目录及已发布ET8组合；本轮未发布状态见[ET8实施记录](../../../runs/extra-task-8/20261104/implementation-01/README.md)。已有克隆在确认本地修改安全后，使用 `git submodule update --init --recursive` 恢复父库锁定提交。恢复不加`--remote`，也不使用`--force`。脚本发现未初始化子模块或冲突会停止，不自动联网、切分支或覆盖修改。版本行前的`+`表示当前子库提交不同于父库记录，不能把这样的工作区当成已恢复同一基线。

| ws/src 下的仓库 | 开发分支 | 副本分支 |
| --- | --- | --- |
| decider | decider_sim_feature | decider_sim |
| move_base | move_base_sim_feature | move_base_sim |
| global_path_planner | route_planner_sim_feature | route_planner_sim |
| local_path_planner | local_path_planner_sim_feature | local_path_planner_sim |
| decision_planning | decision_planning_sim_feature | decision_planning_sim |
| messages | sim_feature | sim |
| route_map_server（当前A已注册，父库组合未发布） | route_map_server_sim_feature | route_map_server_sim（本批未更新） |

日常直接编辑ws内子模块。各仓库独立检查diff、选择性暂存并提交，在公司内网先push模块开发分支；随后主库暂存改变的子模块路径，提交该组合，再push主库开发分支。不要只提交主库：子库未提交补丁不会进入gitlink。不要先发布主库所引用的尚未发布子库提交。副本维持建立版本，到ET9稳定后再按确认路线合并。

LP包的单配置构建在未指定 `CMAKE_BUILD_TYPE` 时默认使用 `Release`，与模块原有 `make.sh` 的构建类型一致；统一 `colcon build` 和恢复脚本因此采用同一模块默认。显式指定 `Debug`、`RelWithDebInfo` 等类型仍会保留，多配置生成器不被此默认覆盖。调试时可对LP使用 `colcon build --packages-select local_path_planner --cmake-args -DCMAKE_BUILD_TYPE=Debug`；切回验收安装态时须显式重新选择 `Release`、重建并核对实际flags与安装指纹。不要依赖旧构建缓存判断本次配置，也不要直接执行带打包/清理的模块 `make.sh`。2026-11-05当前构建和显式Debug配置已核对，运行验收状态以[本批记录](../../../runs/extra-task-8/20261105/resume-01/build-profile/README.md)为准。

新克隆的 `submodule update` 默认按父库提交检出，可能处于detached HEAD。恢复验证可以保持该状态；开始开发时先核对当前提交、工作树及远端分支，再创建/切换对应开发分支并设置upstream，不盲目切到更高提交，也不在detached HEAD上误以为普通push会更新开发分支。当前A已在上表各开发分支，origin均为真实公司地址，不依赖pending或本机绝对路径。

主仓库的`.gitmodules`、固定gitlink、平台配置和必要文档共同构成版本组合：ET8已发布组合含六个，当前ET9 A工作区已注册七个但父库尚未提交。messages含平台公共接口/诊断库，平台节点与启动继续在主库。ET8的decision_planning只发现消息包；当前ET9已按批准解除local_decision隔离并接通，ROS1 MPC保持隔离且不纳入本期。历史ET8恢复与当前ET9未提交差异必须区分。

地图接入后的日常推送入口为`git -C ws/src/route_map_server push origin route_map_server_sim_feature`（在工程根执行，先核对本地提交/分支）。只推送子库不会发布父库组合；本次M2没有授权父库提交/推送。不要再把pending当正式地图开发入口，也不要清理其中尚有来源/恢复用途的内容。

A是linked worktree，子库Git管理目录位于A专属管理区。不要用`worktree move/prune/force remove`处理已接入子模块的目录。master/B不会因A更新gitlink而同步切换；换目录恢复验证优先用独立clone。新机还需重新绑定外部资料库并重建环境，Git不包含pending、构建产物、历史大日志或CARLA安装包。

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
[工程迁移与当前开发状态](../../内环/工程/运行与维护/工程迁移与当前开发状态.md)。Codex 本身的安装、登录、工程信任和本机权限
由用户环境管理；恢复脚本不写 `~/.codex`、不启用旧 hooks、不修改系统配置。

历史原始日志、rosbag、大型 JSONL 和完整源码快照仍在
`/home/leador/planning_sim1/`。历史文件中的原始绝对路径保留，不伪造迁移后运行。
Git clone 只恢复源码与已提交的小型证据，不能恢复这些未提交的大型原始证据。
独立完整备份的保存位置与校验仍需用户后续落实；本地只读副本不等于异机备份。


## 2026-10-29 活动地图引用与直接启动

新生成的活动指针 `manifest_path` 相对工程根解析，地图 manifest 的 `files` 各项相对该 manifest 所在目录解析；与调用 cwd 无关。旧绝对引用保留原义，不自动猜测或回退到同名本地文件。`source.original_path` 和旧审计内路径是历史出处，不作为本次迁移改写对象。

本轮只转换当前活动指针及对应地图包的运行引用。其他历史包未批量转换，不能据此认为全部历史包已可迁移；使用或编辑命中旧包时先核验引用归属与内容，跨工作区引用须明确处置，不能静默借用。当前修正、内容指纹、恢复点及验证入口见 [ET7检查点45](../../../runs/extra-task-7/20261029/readiness-45/README.md)。

日常仍从任意 cwd 执行工程根的 `start_simulation.sh`，脚本显式传递本工程根和Python。高级用户直接 `ros2 launch carla_sim_adapter simulation.launch.py` 时，须先加载本工程安装环境并显式设置 `PLANNING_SIM_ROOT` 为已确认工程根；默认Python由此根的 `venv/bin/python` 构成。未设置根会报错，不回退到旧工作区。
