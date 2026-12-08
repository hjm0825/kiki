# GP 仿真端点复验

用户限定只测试 GP 功能后，只执行了原工程已有的 `test_public_diagnostic_and_gp_endpoint_remappings`。安装态启动描述和主仓 `154279b68` 对应的 A 源文件内容相同，SHA-256 均为 `cc88ea1b279cafe3101432db142a151a4b3c0f9a9e100ae466325bbe40608cd8`。测试从 A 的包索引解析安装态启动描述，逐个断言 GP 的实际名称映射。JUnit 为 1 项执行、0 失败、0 错误、0 跳过。[正式用例](../../../../../ws/src/carla_sim_adapter/test/test_et9_chain_wiring.py) · [命令与指纹](gp-interface-02/execution.json) · [原始测试输出](gp-interface-02/pytest.log) · [JUnit](gp-interface-02/result.xml)

| GP 源码中的名称 | 仿真 launch 映射后 |
| --- | --- |
| /planning/compute_route | /callroutepath |
| /planning/optimize_waypoints | /calltsppath |
| /map/get_route_map | /callroutemap |
| /planning/decision/free_path_request | /callfreepath |
| /perception/obstacle_cloud | /segmented_cloud_pure |
| /planning/obstacle_cloud | /planner_cloud |
| /diagnostics/module_health | /sim/module_health |

该项证据覆盖启动配置解析。真实 GP 服务的请求与响应、move_base 发送的 10/11/40 和消费结果沿用首批原始记录。[真实 GP 服务](../../full-01/service/README.md) · [真实调用链](../../full-01/caller/README.md)

普通沙箱第一次在导入 ament 包时失败，未到断言。获准读取宿主 ROS 安装后在新证据目录执行成功，首轮错误原封保留。[首次输出](gp-interface-01/pytest.log)

## 重跑

在有本项目 A 安装前缀和 ROS 2 Humble 的工作站，从工程根执行以下命令并指定新目录。驱动器只让 pytest 收集并执行上述函数，不启动节点或仿真。

```bash
python3 -B runs/g0/20261124/full-02/consumer/gp_interface.py /tmp/g0-gp-interface-repeat
```

## 范围调整前的辅助操作

范围确认前从 A 的固定源码在独立 /tmp 目录配置并编译地图、任务和面板测试目标。三个构建目录有逐命令记录。地图、面板和适配器首次尝试在只读挂载准备阶段退出；通用任务桥接的第二次尝试在启动 ament 包装器时遇到 EACCES。上述行为均未提供新的 GP 功能实测，计数排除这些条目。源码、公共消息、活动地图和系统安装保持原位。[地图构建](build-route_map_server-01/execution.json) · [任务端构建](build-move_base-01/execution.json) · [面板构建](build-panel-01/execution.json) · [桥接首次运行](bridge-01/run.log) · [包装器报错](bridge-02/run.log)
