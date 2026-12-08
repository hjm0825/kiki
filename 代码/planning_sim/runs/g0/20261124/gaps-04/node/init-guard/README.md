# GP 心跳初始化守卫

四种试次分别直接进入固定 GP 的公开方法 `RoutePlanner::start_heartbeat()`。OFF、ON 的 8 个私有进程均退出 0。测试没有运行心跳定时器。[OFF 状态](off-02/run.json) · [ON 状态](on-02/run.json)

| 上游条件及预期 | 实际返回、日志和对照 | 适用结论 |
|---|---|---|
| 原依赖，节点由 shared_ptr 持有，期望初始化成功 | 两模式均正常返回，单例存在、初始化为真。日志显示 /monitor/heartbeat 初始化完成。 | 原产品依赖输出。[OFF](off-02/original-shared/observation.txt) · [ON](on-02/original-shared/driver.log) |
| 原依赖，直接在栈对象上调用，期望 shared_from_this 抛标准异常 | 原 GP 记录 initialization threw std::exception；调用端接回 std::bad_weak_ptr。 | L-R1989 标准异常，原 SDK 条件。[OFF](off-02/original-stack/observation.txt) · [ON](on-02/original-stack/driver.log) |
| 仅把本次测试链接中的上游 getInstance 换成返回空，期望原 GP 记录并立即返回 | ROS、glog 双日志均有 initialization failed: publisher instance is null。调用端正常返回，观察单例仍为空，未初始化。| L-R1969 原守卫实测。发布包中的实际依赖每次正常返回静态对象地址，日常运行没有这个空值来源。[OFF](off-02/null/observation.txt) · [ON](on-02/null/observation.txt) · [双日志](on-02/null/driver.log#L10) |
| 保留原单例，只把本测试链接的 HeartBeatPublisher::init 换成抛出已知自定义类型；期望 GP 记录未知异常并照原值重抛 | 替身先验证传来的节点、身份、PLANNING、v3.0.3、主题与深度10；ROS、glog 双日志均有 initialization threw unknown exception；调用端接回同一类型及 marker=1989。 | L-R1989 非标准异常，原 GP 守卫实测。当前原依赖没有已知的公开触发输入。[OFF](off-02/unusual/observation.txt) · [ON](on-02/unusual/observation.txt) · [双日志](on-02/unusual/driver.log) |

底层异常是测试专用 C++ 类型，测试用 `static_assert` 将替身参数类型与实际安装头的 init 成员函数签名核对，再按本机固定构建的 ABI 链接至隔离测试程序。可观察回执同时包含实例、输入参数校验和外部调用方接回的类型与值。[测试依赖](fixture.cpp) · [实际调用与接回](probe.cpp)

两个模式均显示原库 1973 行空值返回 1 次、1995 行标准异常重抛 1 次、2000 行非标准异常重抛 1 次。每份导出均核对原 8 个生产翻译单元的源行与分支布局；7 个 SDK 翻译单元有该测试自己的计数，未链接的 main 从原 gcno 导出零计数。两份均可合并。[OFF 覆盖身份](off-02/graph.json) · [ON 覆盖身份](on-02/graph.json)

从本目录重跑，末参数用新的字母数字编号。固定插桩前缀、依赖和命名空间条件沿用上一级节点复验。01 次尝试在测试翻译单元遇到重复符号，编译阶段已保留；02 分开测试替身和调用方的翻译单元后，两套构建和运行均正常。[OFF 初次编译](off-01/build.log) · [ON 最终编译](on-02/build.log)

```bash
python3 -B run.py off 03
python3 -B run.py on 03
python3 -B export.py off-03
python3 -B export.py on-03
```
