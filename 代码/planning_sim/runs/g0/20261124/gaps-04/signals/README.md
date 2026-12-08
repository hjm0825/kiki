# 正式节点收到标准终止信号后的日志

诊断 OFF、ON 的原包分别在独立进程和私有 ROS 网络启动，观察到心跳初始化完成后，父进程向自己的子进程发送一次 SIGTERM。两次退出状态均为 −15，实际磁盘日志均有 GP 注册的 SignalHandle 在 route_planner_node.cpp:59 写入的 SIGTERM、进程号和栈信息。试验关闭 core 文件生成。与节点岗已测的 10 MiB 滚动和缓冲参数一起，CORE-N03 已直接验证。[OFF 原始回执](off-02/result.json) · [ON 原始回执](on-02/result.json)

初次 OFF 的私有网络创建被沙盒拦截，GP 尚未启动。复跑使用 `python3 -B replay.py off NEW-OFF` 或 `python3 -B replay.py on NEW-ON`。只向驱动本次创建的子进程发送信号。[测试驱动](replay.py)
