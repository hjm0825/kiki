# freespace_planner 1.0.3

ROS1 `/freespace_planner/plan` 服务，类型为 `ld_freespace_planning_srvs/GetTrajectory`。
`task_type` 支持 NONE、HOOK、CLAMP。本文描述1.0.3源码行为；本机只验证了生产几何、采样和文件管理模块，完整ROS1编译、安装态及服务测试待在目标环境执行。

## 碰撞框与检查

车辆几何统一从 `/move_base/vehicle/` 读取 `chassis_length`、`chassis_width`、`trailer_width`、`base_link2back`、`front_margin`、`rear_margin`、`left_margin`、`right_margin`。行驶单侧AEB来自 `/aeb_node/vehicle/max_stop_lateral_offset`，默认0.35m，用于三种任务的混合A星搜索（含端点预检）及CLAMP直线接近；旋转单侧AEB来自 `/aeb_node/vehicle/rotate_lateral_offset`，默认0.15m，仅用于CLAMP原地旋转。旧 `/obs_stop/vehicle_params/aeb_lateral_offset` 不再读取或回退，两种余量不叠加。

```text
W_drive=max(chassis_width,trailer_width)+2*max_stop_lateral_offset+left_margin+right_margin
W_rotate=max(chassis_width,trailer_width)+2*rotate_lateral_offset+left_margin+right_margin
L=chassis_length+front_margin+rear_margin
R=base_link2back+rear_margin
F=L-R
```

每套框左右各为其宽度的一半，前后共用F/R；不再额外加固定0.05m。参数启动读取、缺省/类型回退明确打印，非有限/负余量及计算后非法框拒绝；修改参数后需重启。`base_link` 须位于后轴。以默认车宽0.8m、左右buffer各0.1m计算，行驶框宽1.7m、旋转框宽1.3m；现场参数可覆盖两项默认值。直接构造ClampTaskParams的C++调用方也须显式提供正值rotation_vehicle_width，缺少时拒绝规划。

搜索及CLAMP拼接检查共用 `collision_checker.h` 生产实现：旋转矩形与完整占据格方块相交（四轴投影），覆盖内部/边缘/角点。>0为障碍，0为空闲，-1未知保持旧策略不拒绝；接触障碍拒绝、地图外边界允许贴边，实际越界拒绝。无效地图数据及起终点位姿明确拒绝；为兼容旧地图输入，暂时不校验地图原点姿态（包括全零四元数），地图仍按坐标轴对齐处理，不应用原点旋转。

HOOK/CLAMP搜索镜像前后偏移；CLAMP原地旋转使用旋转执行框，直线接近使用行驶执行框，基于实际生成的段加密检测，含首尾。平移检查间距不超过半个栅格，转动按旋转框最远角点位移约束；两段共用 `~clamp_collision_check_timeout_sec`（默认1s）。失败/超时返回失败状态和空轨迹，关闭的片段明确标记未生成。搜索前端点预检仍采用行驶框，旋转框通过不保证请求能通过该预检。该离散检测不是连续扫掠证明；CLAMP原有起点容差造成的位置衔接偏差仍需现场确认。

## 日志与CSV

混合A星始终按 `segment_length / segment_length_discrete_num` 计算段内运动积分和碰撞采样步距，不因障碍地图分辨率较大而自动减少分段数。例如段长0.08m、分段5时步距为0.016m，即使地图分辨率为0.1m也保持该值；每个中间样本做碰撞检查，整段终点建立搜索邻居，输出路径保留中间点。搜索配置日志同时记录段长、分段数、实际步距和两种分辨率。非法参数仍由接口拒绝，CLAMP旋转/直线接近的采样配置独立。更细的采样会增加碰撞调用和路径点数，积分结果及搜索耗时可能变化，现场需回归验证。

- 服务节点及测试客户端在ROS初始化前显式启用UTF-8字符locale（依次尝试 `C.UTF-8`、`C.utf8` 并核验CODESET），只修改 `LC_CTYPE`，保持数字格式不变。不可用时向stderr输出英文错误并以2退出；现场可用 `locale -a` 检查。启动打印实际locale、CODESET和中文自检；服务端自检在文件appender注册后输出，须同时在终端和新日志中看到完整中文。修复后需重编译并重启两个节点；旧文件中已变成问号的字符无法恢复。

- `~output_root` 默认 `/opt/leador`，根目录需已存在且运行账号可写。节点自动创建启动日 `YYYYMMDD` 子目录；日期/时刻取同一真实系统时间快照，本地时区须正确，不使用ROS仿真时间。跨午夜本会话不换目录。
- 每次启动创建 `freespace_planner_HHMMSS.log`，HHMMSS为真实时分秒，重名追加 `_001` 等。每会话500MiB滚动+1个`.1`备份，终端输出保留；不自动删除旧会话日志或旧日期目录。
- `~debug_enable` 控制RViz/CSV，`~debug_csv_enable` 控制CSV；关键诊断日志不受这两个开关影响。启动/每个请求打印十项原始参数及来源、行驶/旋转宽度公式、共用长度/前后距离公式；拼接检查分别记录两套执行框及旋转框采样半径。请求编号覆盖成功和失败，搜索/片段/最终响应均有对应记录。
- 同一启动日目录单写入者（进程目录锁）。CSV按现有最大数字编号+1，每次完整写入、同步和不覆盖提交成功后，托管CSV达到50份删除最早10份。常态保留40～49份；编号与请求编号独立，由日志关联。
- 新CSV使用Linux `user.freespace_planner=rolling-csv-v1` 扩展属性声明归属。现有未标记CSV只占号、不自动删除；输出文件系统需支持用户扩展属性。不支持时CSV失败会明确报错，保留临时文件、不清理旧CSV。删除只作用于本日期目录内自有普通文件，异常链接/重号不覆盖或清理。
- 写入失败不触发清理；清理失败保留剩余文件并记录。启动日志无法建立时停止启动，运行中日志不可用则拒绝继续交付并停服务；CSV失败单独记录，不冒充已经导出。
- CSV里的ROTATE行是可视化射线标记，不是真实旋转中心轨迹；OBSTACLE行只表示按>0口径提取的障碍边界，不是完整地图。实际旋转碰撞检查使用真实中心+相对角。
- 旧 `~debug_csv_dir` 已废弃：如果参数服务器仍有该参数，启动明确报错。迁移已有配置时删除该私有参数并使用 `output_root`；不自动修改系统参数或移动旧数据。默认launch加载的新YAML不再设置旧参数。

正式测试需要保留的CSV/输入/日志应在到达轮转阈值前保存到独立证据批次，不能依赖滚动目录长期恢复。目录锁和中断临时文件不自动删除；锁是否有效由操作系统判断，不以文件存在为准。

## 构建和测试

目标环境需要ROS1/catkin、Eigen以及项目原有 `ld_planning_msgs`、`ld_freespace_planning_srvs` 等消息包；独立测试客户端也显式依赖tf/visualization_msgs和本仓库freespace_planner>=1.0.3，通过catkin导出的头文件路径构建；单独打包test_client前必须先安装/source该版本，不依赖兄弟目录布局。在**目标catkin工作区根**，source正确ROS1环境及既有依赖后执行：

```bash
catkin_make --pkg freespace_planner test_client
catkin_make run_tests_freespace_planner
catkin_test_results
```

根 `package.xml` 和 `package/package_ros1.xml` 均为1.0.3。启动日志版本从catkin解析的包版本编译注入，源码提交/未提交差异与实际可执行文件SHA256须随测试批次另存；不能用源码目录HEAD冒充部署二进制身份。现有 `make.sh` 有配置替换、打包和临时目录清理副作用，本次未执行。

不依赖ROS、直接编译**同一生产实现**的测试（在本包 `freespace_planner/` 执行；生成物放新临时目录）：

```bash
validation_dir=$(mktemp -d /tmp/parking-planner-validation-XXXXXX)
c++ -std=c++14 -Wall -Wextra -Werror -O1 -g \
  -fsanitize=address,undefined -fno-omit-frame-pointer -pthread \
  -I include test/collision_file_test.cpp -o "$validation_dir/collision_file_test"
ASAN_OPTIONS=detect_leaks=0 "$validation_dir/collision_file_test"
```

此环境的LeakSanitizer不支持ptrace，因此上述只启用地址/未定义行为检测，不能称泄漏检查通过。测试覆盖2万组独立多边形算法对照及镜像、格内部/角点/越界、采样中途碰撞和超时、CSV续号/轮转/未知文件保护/写失败等。文件测试仅在独立`/tmp/parking-planner-files-*`目录操作，输出精确目录；保留这些过程文件供复核，不自动清理其他数据。

运行节点：

```bash
roslaunch freespace_planner freespace_planner.launch
```

先在节点启动前加载本车公共参数，核对日志中的实际路径、参数来源和四个结果。输出根的权限由部署环境准备，程序不提权或修改系统权限。

在本包目录、已source目标catkin环境且节点已运行时，可做真实服务基本检查：

```bash
python3 test/ros1_collision_smoke.py --service /freespace_planner/plan
```

该脚本只发送合成请求，不修改服务器参数、不启动/停止节点；包括内部占据值1/49/50/99/100、未知格策略、无效四元数和数据长度。它不能替代CLAMP真实场景、安装态、性能及完整验收矩阵，当前未在本机执行。

原测试客户端新增 `case_id`、`case_seq`、`expected_status`、`exit_after_response`；launch暴露同名参数，HOOK保留HITCH别名。例如现有默认无障碍场景可运行：

```bash
roslaunch test_client freespace_planner_client.launch \
  task_type:=NONE start_x:=0 start_y:=0 start_yaw:=0 \
  goal_x:=2 goal_y:=0 goal_yaw:=0 \
  case_id:=empty-forward case_seq:=1 expected_status:=PLAN_SUCCESS exit_after_response:=true
```

客户端打印实际请求header/输入摘要及实际响应；服务端按相同header/摘要关联会话和请求。若实际车框/地图/搜索配置不能满足该输入，应按真实失败处理，不修改预期或填补路径。关键验收：起终点空闲但旋转/接近中途碰撞须拒绝、无部分轨迹；缺少阶段检查/响应日志标未闭环。
