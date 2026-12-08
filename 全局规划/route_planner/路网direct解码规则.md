![[lQLPKGnLJn6uMGfNAjbNAjWwdE0SOjntq24JU8u4Y9n0AA_565_566.png]]
![[lQLPKHU60FKHF-_NAoTNAb6wDQcoTyXvJTkJVQOH_JfvAA_44
![[lQLPJwTrf5PXTbfNApHNAauwjprckaj5FfAJU7nDgswZAA_427_657.png]]6_644.png]]

![[Pasted image 20260414105714.png]]


![[Pasted image 20260414110019.png]]

direct = 109
![[Pasted image 20260414110047.png]]

## 整个 109 的生命周期是这样的

```
           路网 edge.limit.direct = 109
                      │
                      ▼
          ┌───────────────────────┐
          │  第 1 阶段: setMap()  │  ← 连通性决断
          │  读 109 的两个半字节:  │
          │  · 高2位=10 非00 → A→B 入图
          │  · 低2位=01 非00 → B→A 入图
          └───────────────────────┘
                      │
                      ▼
          ┌───────────────────────┐
          │  第 2 阶段: Dijkstra  │  ← 在已联通的图上搜索
          │  选出最短路径(含A→B   │
          │  或 B→A 某一方向)     │
          └───────────────────────┘
                      │
                      ▼
          ┌───────────────────────┐
          │  第 3 阶段: getEdge() │  ← 走法决断
          │  再读一次 109:         │
          │  · 查A→B时看高2位=10 → 保持109(正走)
          │  · 查B→A时看低2位=01 → 改为2(倒车)
          └───────────────────────┘
                      │
                      ▼
          ┌───────────────────────┐
          │第 4 阶段:reconfigurePlan│  ← 归一化输出
          │  109 → 3  或  2 → 2    │
          └───────────────────────┘
                      │
                      ▼
                 下游控制器
```

**连通性藏在"2 位值是不是 00"里，走法藏在"2 位值的具体取值"里，两件事被合并进同一个 2 位编码**；A→B 用高 2 位、B→A 用低 2 位。所以 109 = `10|01` = "A→B 通且正走 | B→A 通且倒车"，两个方向、两件事，4 个 bit 精确承载。

edge.limit.direct = 109
        │
        ▼
第 1 阶段: setMap()
正常按 109 建图，决定连通性
        │
        ▼
第 1.5 阶段: findMulttPath()
只在阿克曼多候选路径时使用：
  读取 109，找 source 的可走邻接点
  记录 close_point 和首段长度
  临时把这些首段边 direct 改成 100
  setMap(route_map_) 重建一个“屏蔽首段边”的图
  从各 close_point 分别跑 Dijkstra 到 target
  组合成多条候选路径并按长度排序
        │
        ▼
第 2 阶段: Dijkstra
这里是在 findMulttPath 里面多次跑
        │
        ▼
第 2.5 阶段: route_planner 根据 robot_yaw 选候选路径
        │
        ▼
第 3 阶段: getEdge()
重新在原始 route_map 里读 109，判断这段到底正走/倒走
        │
        ▼
第 4 阶段: reconfigurePlan()
把非 2 归一成 3，2 保持倒车