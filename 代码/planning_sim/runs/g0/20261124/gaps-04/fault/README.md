# 三个故障码的 SDK 文字输出

在固定提交的两个插桩安装库，各创建三个真实 PlanFault 对象并分别设值，逐字比较阶段 sdk 的中文 format() 输出。GP6005 输出“阿克曼搜索状态回溯失败”，GP7003 输出“障碍物点云处理失败”，GP8999 输出“规划失败但没有记录具体原因”。这一组测的是故障库格式化，归并时只计 planning_fault 翻译单元；正常规划请求独立统计。[诊断 OFF](off-01/observed.json) · [诊断 ON](on-01/observed.json)

在本目录执行 `python3 -B replay.py off NEW-OFF` 或 `python3 -B replay.py on NEW-ON`，使用未存在的输出目录。[源程序](probe.cpp)
