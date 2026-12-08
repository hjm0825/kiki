反向规划的代价和正向的不同点
### A→B 方向（顺序：直行 → 转弯）

|边|本段grade|上一段grade|判定|代价|
|---|---|---|---|---|
|直行段|0|0（起点）|没切换、直行|`1`|
|转弯段|2|0|切换、转弯|`1×1.5×2 = 3`|

**合计 = 4**

### B→A 方向（同一条几何路径，顺序反过来：转弯 → 直行）

|边|本段grade|上一段grade|判定|代价|
|---|---|---|---|---|
|转弯段|2|0（起点）|切换、转弯|`1×1.5×2 = 3`|
|直行段|0|2|切换、直行|`1×1.5 = 1.5`|

**合计 = 4.5**

车体不对称导致碰撞检测的范围不同

```
① service node          —— 收 ROS 请求，按 task_type 选规划器（多态调度）
      │ planners_[i]->Plan(req)
      ▼
② 三个子类 HybridAStar/Hook/Clamp  —— 任务语义：怎么摆弄起终点（翻转/反向/分阶段）
      │ planner_.Plan(start, goal, map...)
      ▼
③ HybridAStarInterface  —— 算法前后的杂活：地图校验、坐标转换、碰撞预检、格式转换
      │ planner.Search(start_local, goal_local)
      ▼
④ HybridAStar           —— 真正的混合 A* 搜索算法引擎 ★核心在这
```


![[Pasted image 20260623144250.png]]

![[Pasted image 20260623144314.png]]

![[Pasted image 20260623144331.png]]