# messages

公共ROS消息与诊断依赖，与仿真平台接口分包维护。

- `module_diagnostics`：公共 `ModuleHealth`、`DiagnosticIssue` 与 C++ Source/Work 库；默认话题 `/diagnostics/module_health`，仅依赖ROS2，不依赖CARLA。namespace `et7_diagnostics` 和库名 `libet7_diagnostic_source.so` 保持兼容。
- `carla_sim_msgs`：仿真接口、LaunchIdentity和接收桥。旧诊断头仅转发公共实现；旧两种诊断消息仅供历史数据解码，新节点使用公共类型。仿真launch将公共诊断话题映射到 `/sim/module_health`。
- `communication_msgs`：心跳和故障消息，包括 `GlobalPlannerFault`。ROS2以顶层CMakeLists.txt/package.xml为唯一构建入口，不从模板覆盖源码。

ET10全局规划最小消息集合为sta_common_msgs、sta_nav_msgs、sta_nav_srvs、route_map_srvs、communication_msgs、module_diagnostics；不需要carla_sim_msgs。完整GP源码还需同版本geo_lib、planning_fault和route_planner。

各包保留 `bash make.sh`。九个原生打包入口共用 `module_diagnostics/make.sh` 中的实现，要求完整源集合位于同一工作空间src下（本工程分仓布局或平铺包布局），不可只拷一个make.sh。显式ROS环境不覆盖，目标Humble；架构来自打包机实际dpkg/ELF，不把amd64包用于ARM。输出位于工作空间build_out/debs、build_out/srcs；已有同名制品拒绝覆盖。

DEB使用package.xml版本加et10.1修订，自研依赖精确绑定组合。源码有变化再次正式发布时必须更新修订，不能复用同版本混装。JSON随包保存来源提交、未提交内容指纹和制品哈希。本批在仿真分支实施；pending原分支只读。ARM现场make/安装及ROS1实际构建尚未验证。

主工程使用说明：`docs/04_使用与维护/ET10全局规划构建与部署.md`（相对主工程根）。
