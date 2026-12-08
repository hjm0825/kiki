# move_base 崩溃分析报告

## 1. 崩溃位置
![[1770110997874_41d5f90cb3b54b269268b40269db7f81.png]]

## 2. 崩溃直接原因

```
__GI___pthread_mutex_lock (mutex=0x58) at pthread_mutex_lock.c:67
```

程序尝试对地址 **`0x58`** 的 mutex 加锁。这是一个明显无效的内存地址：
- 正常 mutex 地址应该是堆或栈上的有效地址（通常是 `0xfffff...` 范围）
- `0x58` 是一个极小的地址值，**极大概率是 NULL 指针 + 偏移量的结果**

## 3. 崩溃分析

```
#0  __GI___pthread_mutex_lock (mutex=0x58)
#1  boost::unique_lock<boost::mutex>::lock()        ← Boost 锁操作
#2  tf2::BufferCore::lookupTransform()              ← TF2 变换查询（核心问题）
#3  tf::Transformer::lookupTransform()              ← TF 封装层
#4  AutoPursuitPlanner::gridmapCallback()           ← 触发点：auto_pursuit_planner.cpp:665
    ↓
#17 move_base::MoveBase::pubStateThread()           ← 运行在独立线程
```


## 崩溃点一  (`gridmapCallback`):
- 源文件: `/opt/leador/xlx/rcs/src/planning/local_path_planner/auto_pursuit_local_planner_0.9.4222/src/auto_pursuit_planner.cpp:665`
- 调用了 `tf::Transformer::lookupTransform()`
- 局部变量 `tmp` (StampedTransform) 和 `Occupancy_pose_local` 包含**未初始化的垃圾值**（如 `1.39e-309`），说明变换查询失败前数据就已经异常

## 崩溃点二  (`gridmapCallback`):(`tf2::BufferCore::lookupTransform`):
- 在尝试获取内部 mutex 锁时崩溃
- mutex 地址 `0x58` = 无效地址
- **注意**：虽然用户代码使用的是 `tf::TransformListener`（tf 库），但 tf 库内部基于 tf2 实现，`tf::Transformer::lookupTransform()` 会调用 `tf2::BufferCore::lookupTransform()`
- **结论**：`tf::TransformListener` 对象本身或其内部的 tf2 buffer 已失效（NULL 或 use-after-free）

## 4. 根本原因诊断

### 🔴 核心问题：TF Listener/Buffer 对象生命周期问题

崩溃的根本原因是 **`tf::TransformListener` 对象指针无效（很可能为 NULL 或已被释放）**：

> 注：tf 库内部基于 tf2 实现，所以 `tf::TransformListener` 失效会导致其内部的 `tf2::BufferCore` 访问失败。

```
NULL (0x0) + 成员偏移量 (0x58) = 0x58
```

这意味着：
1. **Use-After-Free**：TF listener 对象已被销毁，但仍被引用
2. **未初始化指针**：TF listener 指针从未被正确初始化
3. **多线程竞态条件**：主线程销毁了 TF 对象，而 `pubStateThread` 仍在使用

### 🟡 次要问题：ROS 消息类型不匹配

```
[ERROR] Client [/obs_merge] wants topic /nav/current_limit to have
datatype/md5sum [sta_nav_msgs/NavLimit/912a1f8...],
but our version has [sta_nav_msgs/NavLimit/7e118f3...]
```

这表明系统中存在**消息定义版本不一致**，可能导致：
- 节点间通信异常
- 程序状态不一致

## 5. 时序分析

```
[1770108526.661] pubStateThread 启动
[1770108526.662] pubheartbeatThread 启动
[1770108526.939] NavLimit md5sum 不匹配错误
[1770108527.305] auto_pursuit_control_ 开始
[1770108527.900] 收到 route map、traffic areas 等
[1770108531.299] 配置参数加载
[1770108531.928] "chassis state form auto to handle" 错误  ← 状态切换
[1770108532.011] 收到 OccupancyGrid 消息 → gridmapCallback
          ↓
     SIGSEGV 崩溃
```

**关键观察**：崩溃发生在 "chassis state form auto to handle" 之后，可能是状态切换过程中 TF 资源被提前释放。


## 6. 修复建议

```cpp
// 在 gridmapCallback 中添加空指针检查
void AutoPursuitPlanner::gridmapCallback(...) {
    if (!tf_listener_) {
        ROS_ERROR("TF listener is null!");
        return;
    }
    // ...原有逻辑
}
```


## 崩溃过程

```
1. initialize() 开始执行
2. 第 321 行：gridmap_sub_ 订阅完成，gridmapCallback 已注册到回调队列
3. 此时 tf_ 还是 NULL 或垃圾值
4. gridmap 消息到达 → gridmapCallback 被加入回调队列
5. pubStateThread 中的 ros::spinOnce() 触发回调
6. gridmapCallback 执行第 665 行：tf_->lookupTransform(...)
7. tf_ 是无效指针 → 访问 mutex 地址 0x58 → 段错误
```

