# 急折修复独立只读审查（2026-11-04）

来源：独立 reviewer /root/et8_integration_review；从其原报告提取本次范围，原文保留。


范围：offset_transition.hpp、makeOffsetConnection/checkOffsetGeometry/checkAvoidanceConnection、check_line_ok 删除均值、四处候选接入、creatBackLine，以及 avoidance_connection_test.cpp。用户要求本步构建/方法回归/审查后暂停；本 reviewer 未运行构建、测试或仿真，也未修改源码。

当前未发现已确认必须修复的生产逻辑错误。五次多项式系数与归一化导数缩放正确，旧前缀与首点保留，常偏移尾部固定；参考弧长检查覆盖非法顺序。新增连接通过临时容器验证，失败不覆盖调用者输出。六次有界起点/终点搜索包含可用区间端点；返回段保留原碰撞前置检查和最终全路径碰撞检查。车辆几何与原碰撞探测分离，simple 模式后车恒偏移占用探测未被误加汽车曲率门；四处调用均从 local_offset_tmp 原始候选前状态取得边界。差速10不套Ackermann20曲率上限。

方法测试的有效覆盖：记录样本及镜像的可行连接正例、输出尺寸/端点、车辆曲率上限、实际栅格占用拒绝、全阻塞时输出不被覆盖、横向越界及短连接拒绝、真实 creatBackLine 可行回归。运行结果由主代理留证，本报告仅核对测试结构。

须保留覆盖边界：当前所谓 window slide 测试将已回归0的路径移动1点，再调用 checkOffsetGeometry；它仅覆盖近车前缀衔接，不覆盖2.4→0的前视尾部接缝经下一周期真实6157延长逻辑消除。四个 searchObstacleInPath 分支本轮仅静态核对统一调用，不冒充四个业务分支运行通过。方法测试不证明物理绕障、跟踪可用、滚动规划成功或完整ET8验收；这些按用户暂停要求留待后续实际集成验证。
