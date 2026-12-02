# 标准 MPC 道路边界约束接入方案

## 1. 背景

当前项目采用的是标准 MPC 规划方案，不采用 MPCC 中的 Contouring 误差约束。因此，道路边界不应通过 Contouring 形式接入，而应作为标准 MPC 的位置不等式约束加入优化问题。

道路边界约束的目标是：在每个预测步内，限制车辆规划位置不能越出可行驶区域，同时预留车体包络和安全距离。

典型约束形式为：

```text
A_k * p_k <= b_k
```

其中：

```text
p_k = [x_k, y_k]^T
```

`x_k`、`y_k` 是第 `k` 个预测步的车辆位置。

## 2. 约束建模方式

### 2.1 基于参考线和道路宽度生成边界

如果外部只提供参考线和道路宽度，可以根据参考线切向量计算法向量，再生成左右道路边界约束。

对于参考线第 `i` 个点：

```text
center_i = (cx_i, cy_i)
yaw_i    = reference_path[i].yaw
```

法向量为：

```text
n_x = -sin(yaw_i)
n_y =  cos(yaw_i)
```

左边界约束：

```text
 n^T * (p - center_i) <= left_width_eff
```

右边界约束：

```text
-n^T * (p - center_i) <= right_width_eff
```

展开后：

```text
 n_x * x +  n_y * y <=  n_x * cx_i +  n_y * cy_i + left_width_eff
-n_x * x + -n_y * y <= -n_x * cx_i + -n_y * cy_i + right_width_eff
```

### 2.2 基于真实左右边界生成约束

如果外部模块能提供真实的左右边界：

```cpp
ReferencePath reference_path;
Boundary left_boundary;
Boundary right_boundary;
```

推荐左右边界点与参考线点一一对应：

```text
reference_path.points[i].s == left_boundary.points[i].s
reference_path.points[i].s == right_boundary.points[i].s
```

如果点数不一致，则 SDK 内部需要按 `s` 对左右边界重采样，使其与参考线对齐。

真实边界下仍然可以转成半空间形式：

```text
A_left_i  * p <= b_left_i
A_right_i * p <= b_right_i
```

其中 `A` 和 `b` 来自边界线段的法向量和边界点。

## 3. 安全距离处理

道路边界不能直接使用几何边界，需要扣除车辆包络和安全距离。

有效道路宽度建议按以下方式计算：

```text
left_width_eff  = left_width  - ego_radius - safety_margin
right_width_eff = right_width - ego_radius - safety_margin
```

例如：

```text
road_half_width = 3.5 m
ego_radius      = 1.275 m
safety_margin   = 0.3 m

width_eff = 3.5 - 1.275 - 0.3 = 1.925 m
```

这样规划轨迹不会贴着道路边界走。

如果车辆使用多个圆盘近似车体，需要按照最外侧圆盘包络计算安全余量，避免车头或车尾越界。

## 4. Solver 参数设计

当前域控上的 45 参数版本 solver 只有：

```text
goal_x
goal_y
reference_velocity
ellipsoid_obst_*
ego_disc_*
```

没有道路边界约束入口。因此，不能只通过修改 C++ 测试代码把道路边界真正加入 MPC 约束，需要重新生成带线性约束参数的 solver。

建议新增参数如下：

```text
road_constraint_0_a1
road_constraint_0_a2
road_constraint_0_b
road_constraint_1_a1
road_constraint_1_a2
road_constraint_1_b
```

也可以复用项目中已有的线性约束命名：

```text
lin_constraint_0_a1
lin_constraint_0_a2
lin_constraint_0_b
lin_constraint_1_a1
lin_constraint_1_a2
lin_constraint_1_b
```

每个预测步至少需要 2 条道路约束：

```text
constraint 0: 左边界
constraint 1: 右边界
```

如果后续需要支持停止线、禁行区域、多边形走廊，可以扩展为更多半空间约束。

## 5. disc 线性约束参数含义

重新生成带 `LinearizedConstraintModule` 的 solver 后，`parameter_map.yaml` 中可能出现如下参数：

```text
disc_0_lin_constraint_0_a1
disc_0_lin_constraint_0_a2
disc_0_lin_constraint_0_b
disc_0_lin_constraint_1_a1
disc_0_lin_constraint_1_a2
disc_0_lin_constraint_1_b
```

这些参数表示车辆圆盘的线性半空间约束，数学形式为：

```text
a1 * x + a2 * y <= b
```

其中：

```text
disc_0                  第 0 个车辆圆盘
lin_constraint_0        第 0 条线性约束
a1 / a2 / b             线性约束系数
```

组合起来：

```text
disc_0_lin_constraint_0_a1 * disc_0_x
+ disc_0_lin_constraint_0_a2 * disc_0_y
<= disc_0_lin_constraint_0_b
```

也就是说，`disc_0_lin_constraint_0_*` 表示第 0 个车辆圆盘受到的第 0 条边界约束。

道路边界通常至少需要两条约束：

```text
disc_0_lin_constraint_0_*    左边界约束
disc_0_lin_constraint_1_*    右边界约束
```

假设参考线当前点为：

```text
center = (cx, cy)
```

参考线法向量为：

```text
n = (nx, ny)
```

左边界约束：

```text
 nx * x +  ny * y <= nx * cx + ny * cy + width
```

对应参数：

```text
disc_0_lin_constraint_0_a1 = nx
disc_0_lin_constraint_0_a2 = ny
disc_0_lin_constraint_0_b  = nx * cx + ny * cy + width
```

右边界约束：

```text
-nx * x + -ny * y <= -nx * cx - ny * cy + width
```

对应参数：

```text
disc_0_lin_constraint_1_a1 = -nx
disc_0_lin_constraint_1_a2 = -ny
disc_0_lin_constraint_1_b  = -nx * cx - ny * cy + width
```

如果车辆使用多个圆盘近似车体，例如：

```yaml
n_discs: 2
```

则 solver 会同时存在：

```text
disc_0_lin_constraint_0_*
disc_1_lin_constraint_0_*
```

含义分别是：

```text
第 0 个车辆圆盘不能越过边界
第 1 个车辆圆盘不能越过边界
```

这种方式比只约束车辆中心点更安全，因为它能限制车头、车尾等车体包络不越出道路边界。

需要注意：`disc_*_lin_constraint_*` 的约束对象是车辆圆盘位置，而不是单纯的车辆中心位置。因此在填充约束时，最好按照各圆盘半径扣除安全余量：

```text
width_eff = road_half_width - disc_radius - safety_margin
```

这样每个圆盘都被限制在有效道路边界内。

## 6. 车辆矩形框到单椭圆车体模型

如果实际接入的车辆模型是矩形框，也可以在 MPC 内部用一个随车辆航向旋转的椭圆来近似车体。

对外接口仍然建议保留真实车辆矩形参数：

```cpp
struct VehicleShape
{
    double length;
    double width;
    double rear_to_center;
};
```

MPC 内部转换成：

```text
ego_ellipse_major   椭圆长半轴
ego_ellipse_minor   椭圆短半轴
ego_ellipse_psi     使用车辆状态中的 psi
```

### 6.1 严格外接椭圆

如果要求椭圆完整包住车辆矩形框，并且面积尽可能小，可以使用最小面积外接椭圆：

```text
ego_ellipse_major = vehicle_length / sqrt(2)
ego_ellipse_minor = vehicle_width  / sqrt(2)
```

该椭圆会让矩形四个角点刚好落在椭圆上。

例如：

```text
vehicle_length = 4.5 m
vehicle_width  = 2.55 m

ego_ellipse_major = 4.5 / 1.414 = 3.18 m
ego_ellipse_minor = 2.55 / 1.414 = 1.80 m
```

优点：

```text
1. 数学上严格覆盖矩形车体；
2. 碰撞约束不会漏掉矩形四角；
3. 适合安全要求高、道路空间较宽的场景。
```

缺点：

```text
1. 椭圆横向半轴会大于半车宽；
2. 车辆有 yaw 偏角时，长轴会投影到道路横向；
3. 窄通道中容易压缩可行域，导致 MPC 无解。
```

### 6.2 工程贴合椭圆

如果更关注窄通道通过性，可以采用工程贴合模式：

```text
ego_ellipse_major = vehicle_length / 2 + length_buffer
ego_ellipse_minor = vehicle_width  / 2 + width_buffer
```

如果希望短轴尽量贴近车宽，可以取：

```text
ego_ellipse_major = (vehicle_length + length_buffer_total) / 2
ego_ellipse_minor = vehicle_width / 2
```

这等价于：

```text
椭圆长轴总长 = 车长 + buffer
椭圆短轴总宽 = 车宽
```

该方案更贴近车辆矩形，窄通道更容易可行，但矩形四个角点可能略超出椭圆。因此需要通过以下方式补偿：

```text
1. 增加 safety_margin；
2. 增加 width_buffer；
3. 对障碍物做适当膨胀；
4. 在测试中检查角点是否存在碰撞风险。
```

推荐工程参数：

```text
length_buffer = 0.2 ~ 0.5 m
width_buffer  = 0.1 ~ 0.3 m
```

### 6.3 判断矩形角点是否超出椭圆

椭圆方程：

```text
x^2 / a^2 + y^2 / b^2 <= 1
```

其中：

```text
a = ego_ellipse_major
b = ego_ellipse_minor
```

车辆矩形四个角点在车体坐标系中为：

```text
(+L/2, +W/2)
(+L/2, -W/2)
(-L/2, +W/2)
(-L/2, -W/2)
```

由于矩形和椭圆中心对称，只需要检查一个角点：

```text
value = (L/2)^2 / ego_ellipse_major^2
      + (W/2)^2 / ego_ellipse_minor^2
```

判断：

```text
value <= 1    矩形角点在椭圆内或椭圆上
value > 1     矩形角点超出椭圆
```

如果已经指定长半轴：

```text
ego_ellipse_major = L / 2 + length_buffer
```

则为了保证角点不超出椭圆，需要：

```text
ego_ellipse_minor >= (W / 2) / sqrt(1 - (L / 2)^2 / ego_ellipse_major^2)
```

前提：

```text
ego_ellipse_major > L / 2
```

如果已经指定短半轴：

```text
ego_ellipse_minor = W / 2 + width_buffer
```

则为了保证角点不超出椭圆，需要：

```text
ego_ellipse_major >= (L / 2) / sqrt(1 - (W / 2)^2 / ego_ellipse_minor^2)
```

前提：

```text
ego_ellipse_minor > W / 2
```

需要注意：如果 `ego_ellipse_minor = W / 2`，则矩形角点一定超出椭圆，除非长半轴趋近无穷。因此“短轴总宽等于车宽”的方案必须依赖安全距离或额外膨胀补偿角点风险。

### 6.4 单椭圆车体的道路边界扣减

道路边界如果仍然使用线性半空间：

```text
a1 * x + a2 * y <= b
```

则不能只约束车辆中心，需要扣除椭圆在道路边界法向上的投影。

设道路边界法向量为：

```text
n = (nx, ny)
```

车辆航向为：

```text
psi
```

先把法向量转换到车体坐标系：

```cpp
double nx_body =  std::cos(psi) * nx + std::sin(psi) * ny;
double ny_body = -std::sin(psi) * nx + std::cos(psi) * ny;
```

椭圆在该法向上的支撑距离为：

```cpp
double ellipse_margin =
    std::sqrt(std::pow(ego_ellipse_major * nx_body, 2.0) +
              std::pow(ego_ellipse_minor * ny_body, 2.0));
```

道路边界有效约束应写成：

```text
n^T * ego_center <= b_physical - ellipse_margin - safety_margin
```

这样可以保证整个椭圆车体不越过道路边界，而不是只保证车辆中心点不越界。

### 6.5 单椭圆车体与障碍物避碰

如果障碍物也由 boundingbox 转换成椭圆，则可以使用近似的椭圆避碰约束：

```text
combined_major = ego_ellipse_major + obstacle_major + safety_margin
combined_minor = ego_ellipse_minor + obstacle_minor + safety_margin
```

将自车中心和障碍物中心的相对位置转换到障碍物坐标系或自车坐标系后，构造：

```text
(x_rel / combined_major)^2 + (y_rel / combined_minor)^2 >= 1
```

在 acados 中通常写成：

```text
1 - (x_rel^2 / combined_major^2 + y_rel^2 / combined_minor^2) <= 0
```

需要注意：单椭圆模型比多圆盘模型约束数量少，但每条约束的非线性更强；在窄通道和大 yaw 偏角场景下，需要重点验证求解稳定性。

### 6.6 solver 参数建议

如果采用单椭圆车体模型，建议 solver 参数中增加：

```yaml
ego_ellipse_major
ego_ellipse_minor
```

并逐步移除或旁路：

```yaml
ego_disc_radius
ego_disc_0_offset
ego_disc_1_offset
```

C++ 参数填充示例：

```cpp
double ego_major = vehicle_length * 0.5 + length_buffer;
double ego_minor = vehicle_width  * 0.5 + width_buffer;

solver->setParameter(k, "ego_ellipse_major", ego_major);
solver->setParameter(k, "ego_ellipse_minor", ego_minor);
```

如果使用严格外接椭圆：

```cpp
double ego_major = vehicle_length / std::sqrt(2.0);
double ego_minor = vehicle_width  / std::sqrt(2.0);
```

采用单椭圆车体后，需要重新生成 solver，并检查：

```bash
grep -n "ego_ellipse" mpc_planner_solver/config/parameter_map.yaml
```

## 7. 每个预测步的参数填充

每次调用 MPC 求解前，需要为预测时域内每个 `k` 填充对应的边界约束。

伪代码如下：

```cpp
for (int k = 0; k < N; ++k)
{
    int idx = findReferenceIndexForStep(k);

    const auto &ref = reference_path.points[idx];

    double nx = -std::sin(ref.yaw);
    double ny =  std::cos(ref.yaw);

    double left_width_eff = left_width[idx] - ego_radius - safety_margin;
    double right_width_eff = right_width[idx] - ego_radius - safety_margin;

    double left_b = nx * ref.x + ny * ref.y + left_width_eff;
    double right_b = -nx * ref.x - ny * ref.y + right_width_eff;

    solver->setParameter(k, "lin_constraint_0_a1", nx);
    solver->setParameter(k, "lin_constraint_0_a2", ny);
    solver->setParameter(k, "lin_constraint_0_b", left_b);

    solver->setParameter(k, "lin_constraint_1_a1", -nx);
    solver->setParameter(k, "lin_constraint_1_a2", -ny);
    solver->setParameter(k, "lin_constraint_1_b", right_b);
}
```

如果使用真实左右边界，则 `nx`、`ny`、`b` 可以由边界线段计算，不一定依赖固定道路宽度。

如果 solver 使用的是 `disc_*_lin_constraint_*` 参数命名，则填充方式应改为：

```cpp
for (int k = 0; k < N; ++k)
{
    int idx = findReferenceIndexForStep(k);
    const auto &ref = reference_path.points[idx];

    double nx = -std::sin(ref.yaw);
    double ny =  std::cos(ref.yaw);

    double left_b_center = nx * ref.x + ny * ref.y;
    double right_b_center = -nx * ref.x - ny * ref.y;

    for (int disc_id = 0; disc_id < n_discs; ++disc_id)
    {
        double width_eff = road_half_width - disc_radius[disc_id] - safety_margin;

        solver->setParameter(k, "disc_" + std::to_string(disc_id) + "_lin_constraint_0_a1", nx);
        solver->setParameter(k, "disc_" + std::to_string(disc_id) + "_lin_constraint_0_a2", ny);
        solver->setParameter(k, "disc_" + std::to_string(disc_id) + "_lin_constraint_0_b",
                             left_b_center + width_eff);

        solver->setParameter(k, "disc_" + std::to_string(disc_id) + "_lin_constraint_1_a1", -nx);
        solver->setParameter(k, "disc_" + std::to_string(disc_id) + "_lin_constraint_1_a2", -ny);
        solver->setParameter(k, "disc_" + std::to_string(disc_id) + "_lin_constraint_1_b",
                             right_b_center + width_eff);
    }
}
```

## 8. 动态库接口建议

为了让其他模块调用 MPC 时能够明确表达道路边界，建议对外接口中增加道路边界字段。

```cpp
struct MpcPathPoint
{
    double x;
    double y;
    double yaw;
    double s;
};

struct MpcBoundaryPoint
{
    double x;
    double y;
    double s;
};

struct MpcReferencePath
{
    const MpcPathPoint *points;
    int size;
};

struct MpcBoundary
{
    const MpcBoundaryPoint *points;
    int size;
};

struct MpcInput
{
    MpcVehicleState ego_state;
    MpcReferencePath reference_path;
    MpcBoundary left_boundary;
    MpcBoundary right_boundary;
    MpcObstacleArray obstacles;
    double reference_velocity;
};
```

接口约定建议：

```text
1. 优先要求 reference_path、left_boundary、right_boundary 按 s 一一对应；
2. 如果无法一一对应，边界点必须包含 s；
3. SDK 内部按 reference_path.s 对左右边界进行插值重采样；
4. 如果未提供左右边界，则使用 reference_path + road_width 生成默认边界；
5. 如果边界无效或宽度不足，应返回明确错误码。
```

## 9. 障碍物 BoundingBox 与预测轨迹适配

算法集成时，外部感知或预测模块通常不会直接输出 solver 内部的椭圆障碍物参数，而是输出：

```text
BoundingBox
预测轨迹
预测朝向
预测时间戳
```

这种输入是可以支持的，但不建议直接把 `BoundingBox` 暴露给 solver。推荐在算法接口层或 SDK wrapper 层完成转换：

```text
BoundingBox + PredictionTrajectory
        ↓
DynamicObstacle + Prediction
        ↓
ellipsoid_obst_* solver 参数
```

### 9.1 外部 BoundingBox 输入建议

建议对外接口中定义障碍物为：

```cpp
struct MpcObstaclePredictionPoint
{
    double x;
    double y;
    double yaw;
    double length;
    double width;
    double time;
};

struct MpcObstacle
{
    int id;
    bool is_dynamic;

    double x;
    double y;
    double yaw;
    double length;
    double width;

    const MpcObstaclePredictionPoint *prediction;
    int prediction_size;
};
```

其中：

```text
x / y          障碍物 boundingbox 中心点
yaw            障碍物朝向
length         boundingbox 长度
width          boundingbox 宽度
prediction     未来时刻的 boundingbox 预测序列
```

### 9.2 BoundingBox 到椭圆障碍物的转换

当前 solver 使用的是椭圆障碍物参数：

```text
ellipsoid_obst_i_x
ellipsoid_obst_i_y
ellipsoid_obst_i_psi
ellipsoid_obst_i_major
ellipsoid_obst_i_minor
ellipsoid_obst_i_chi
ellipsoid_obst_i_r
```

推荐转换关系：

```text
bbox center x       -> ellipsoid_obst_i_x
bbox center y       -> ellipsoid_obst_i_y
bbox yaw            -> ellipsoid_obst_i_psi
bbox length / 2     -> ellipsoid_obst_i_major
bbox width  / 2     -> ellipsoid_obst_i_minor
safety_margin       -> ellipsoid_obst_i_r
```

也就是：

```cpp
major = bbox.length * 0.5;
minor = bbox.width * 0.5;
r = safety_margin;
```

如果希望更保守，也可以把安全距离直接加到长短轴上：

```cpp
major = bbox.length * 0.5 + safety_margin;
minor = bbox.width * 0.5 + safety_margin;
r = 0.0;
```

但不建议同时对 `major/minor` 和 `r` 都加安全距离，否则障碍物会被过度膨胀，容易导致 MPC 无解。

### 9.3 预测轨迹到 MPC 预测步的转换

如果外部提供预测轨迹：

```text
prediction[k].x
prediction[k].y
prediction[k].yaw
prediction[k].length
prediction[k].width
```

则 SDK 内部应按 MPC 的预测步长重采样，并填充：

```cpp
obstacle.prediction.modes[0][k].position.x = prediction[k].x;
obstacle.prediction.modes[0][k].position.y = prediction[k].y;
obstacle.prediction.modes[0][k].angle = prediction[k].yaw;
obstacle.prediction.modes[0][k].major_radius = prediction[k].length * 0.5;
obstacle.prediction.modes[0][k].minor_radius = prediction[k].width * 0.5;
obstacle.radius = safety_margin;
```

每个 MPC 预测步写入 solver：

```cpp
solver->setParameter(k, "ellipsoid_obst_i_x", prediction[k].x);
solver->setParameter(k, "ellipsoid_obst_i_y", prediction[k].y);
solver->setParameter(k, "ellipsoid_obst_i_psi", prediction[k].yaw);
solver->setParameter(k, "ellipsoid_obst_i_major", prediction[k].length * 0.5);
solver->setParameter(k, "ellipsoid_obst_i_minor", prediction[k].width * 0.5);
solver->setParameter(k, "ellipsoid_obst_i_chi", 1.0);
solver->setParameter(k, "ellipsoid_obst_i_r", safety_margin);
```

### 9.4 障碍物数量限制与筛选

solver 支持的障碍物数量是固定的，由 `parameter_map.yaml` 中的障碍物槽位决定。例如如果只有：

```text
ellipsoid_obst_0
ellipsoid_obst_1
ellipsoid_obst_2
ellipsoid_obst_3
ellipsoid_obst_4
```

则当前 solver 最多只能同时接收 5 个障碍物。

如果外部输入的 boundingbox 数量更多，需要在接口层先筛选：

```text
1. 与车辆距离近的优先；
2. 与参考线距离近的优先；
3. 动态障碍物优先；
4. 与当前规划轨迹有碰撞风险的优先；
5. 静态远距离障碍物可以延后或丢弃。
```

工程上不建议把外部感知或预测模块输出的所有障碍物都传给 MPC。原因是：

```text
1. 每增加一个障碍物，solver 中都会增加一组避障约束；
2. 障碍物越多，非线性约束越多，QP 子问题规模越大；
3. 求解耗时会增加，实时性变差；
4. 障碍物之间、障碍物与道路边界之间可能共同压缩可行域；
5. 可行域越窄，QP Failure、Max Iterations、Minimal Step Reached 等失败概率越高。
```

因此推荐集成方式是：

```text
外部模块可以传入较多 boundingbox；
算法接口层先做筛选和排序；
最终只把最相关的 5 到 10 个障碍物传给 MPC solver。
```

筛选时建议综合考虑：

```text
1. 障碍物与自车当前位置的距离；
2. 障碍物与参考线或局部路径的横向距离；
3. 障碍物是否处于预测时域内；
4. 障碍物是否与当前候选轨迹有碰撞风险；
5. 动态障碍物优先级通常高于静态远距离障碍物；
6. 位于道路边界外或明显不可达区域的障碍物可以过滤；
7. 对同一排连续静态障碍物，可以考虑聚类或合并成更少的长条障碍物。
```

推荐默认策略：

```text
低速、窄通道、停车场类场景：5 个左右障碍物通常更稳；
中速、动态障碍物较多场景：可考虑 8 到 10 个；
不建议盲目提高到几十个，除非重新评估 solver 实时性和稳定性。
```

如果确实需要提高障碍物数量，需要同步修改：

```text
1. max_obstacles 配置；
2. solver 生成脚本；
3. 重新生成 parameter_map.yaml；
4. 重新生成 acados solver；
5. 重新测试求解耗时、成功率和最坏场景表现。
```

未使用的障碍物槽位需要填充到远离车辆的位置，避免旧参数残留：

```cpp
ellipsoid_obst_i_x = 1000.0;
ellipsoid_obst_i_y = 1000.0;
ellipsoid_obst_i_major = 0.0;
ellipsoid_obst_i_minor = 0.0;
ellipsoid_obst_i_r = 0.1;
```

### 9.5 与道路边界约束的关系

道路边界和障碍物是两类不同约束：

```text
道路边界：
    用线性半空间约束表达，例如 disc_0_lin_constraint_0_a1/a2/b。

障碍物：
    用椭圆障碍物约束表达，例如 ellipsoid_obst_0_x/y/psi/major/minor/r。
```

两者不建议混用：

```text
不要用障碍物墙长期代替道路边界；
不要把道路边界转换成大量 boundingbox 障碍物；
不要把外部 boundingbox 直接暴露给 solver。
```

推荐正式集成链路：

```text
ReferencePath + LeftBoundary + RightBoundary
        ↓
生成道路半空间约束

BoundingBox + PredictionTrajectory
        ↓
转换成椭圆障碍物预测参数

道路约束 + 障碍物约束 + 速度/目标约束
        ↓
调用 MPC solver
```

这样可以保持接口清晰：

```text
道路边界负责限制可行驶区域；
障碍物负责表达占据空间和动态风险；
局部决策负责给参考速度、停车点和绕行策略。
```

## 10. 错误码建议

道路边界相关错误建议单独定义，方便调用方定位问题。

```cpp
MPC_SDK_INVALID_BOUNDARY = -20,
MPC_SDK_BOUNDARY_SIZE_MISMATCH = -21,
MPC_SDK_BOUNDARY_S_NOT_MONOTONIC = -22,
MPC_SDK_ROAD_WIDTH_TOO_NARROW = -23,
MPC_SDK_ROAD_CONSTRAINT_INFEASIBLE = -24,
MPC_SDK_INVALID_OBSTACLE = -30,
MPC_SDK_OBSTACLE_PREDICTION_INVALID = -31,
MPC_SDK_TOO_MANY_OBSTACLES = -32
```

常见触发条件：

```text
MPC_SDK_INVALID_BOUNDARY:
    左右边界为空，且没有默认 road_width。

MPC_SDK_BOUNDARY_SIZE_MISMATCH:
    要求一一对应时，参考线和左右边界点数不一致。

MPC_SDK_BOUNDARY_S_NOT_MONOTONIC:
    s 不是单调递增，无法插值。

MPC_SDK_ROAD_WIDTH_TOO_NARROW:
    道路宽度小于车辆包络加安全距离。

MPC_SDK_ROAD_CONSTRAINT_INFEASIBLE:
    边界约束、障碍物约束、车辆运动学约束共同作用后导致无解。

MPC_SDK_INVALID_OBSTACLE:
    boundingbox 长度、宽度、位置或朝向无效。

MPC_SDK_OBSTACLE_PREDICTION_INVALID:
    预测轨迹为空、时间戳不递增或预测点数量不足。

MPC_SDK_TOO_MANY_OBSTACLES:
    输入障碍物数量超过 solver 支持的最大槽位，需要筛选。
```

## 11. 实施步骤

### 11.1 修改 solver 模型

在标准 MPC 优化模型中加入线性不等式约束：

```text
a1 * x_k + a2 * y_k <= b
```

每个预测步至少加入 2 条约束：

```text
左边界约束
右边界约束
```

### 11.2 重新生成 solver

重新生成 acados solver 后，检查参数表：

```bash
grep -n "lin_constraint" mpc_planner_solver/config/parameter_map.yaml
```

或：

```bash
grep -n "road_constraint" mpc_planner_solver/config/parameter_map.yaml
```

必须能看到道路边界约束参数。

### 11.3 修改参数填充逻辑

在每次求解前，按照预测步 `k` 填充：

```text
lin_constraint_0_a1/a2/b
lin_constraint_1_a1/a2/b

或项目当前生成器使用的圆盘约束参数：

```text
disc_0_lin_constraint_0_a1/a2/b
disc_0_lin_constraint_1_a1/a2/b
disc_1_lin_constraint_0_a1/a2/b
disc_1_lin_constraint_1_a1/a2/b
```

### 11.4 修改 SDK 输入结构

在对外算法接口中增加：

```cpp
ReferencePath reference_path;
Boundary left_boundary;
Boundary right_boundary;
```

并在 SDK 内部完成：

```text
边界合法性检查
s 对齐
重采样
安全距离扣减
半空间约束生成
solver 参数填充
```

### 11.5 增加可视化和日志

建议 RViz 中显示：

```text
参考线
左边界
右边界
有效约束边界
规划轨迹
车辆圆盘包络
```

日志中建议输出：

```text
road constraint enabled
left/right boundary size
effective road width min/max
first step road constraint a1/a2/b
solver infeasible reason
```

## 12. 测试用例建议

至少覆盖以下场景：

```text
1. 直线道路，左右边界等宽；
2. S 形道路，左右边界随参考线变化；
3. 道路逐渐变窄；
4. 道路宽度小于车辆安全通行宽度；
5. 静态障碍物靠近道路边界；
6. 动态障碍物横穿道路；
7. 边界点数和参考线点数不一致，需要重采样；
8. 边界 s 非单调，要求返回错误；
9. 障碍物和边界共同导致无解，要求输出停车或失败状态。
```

验证指标：

```text
规划轨迹不越界；
车辆圆盘包络不越界；
动态障碍物避让时不甩出边界；
无解时能稳定减速或停车；
求解耗时满足实时性要求。
```

## 13. 与障碍物墙方案的区别

用障碍物墙模拟道路边界可以作为测试阶段的临时方案，但不建议作为正式方案。

障碍物墙方案的问题：

```text
1. 障碍物数量多，占用 max_obstacles；
2. 离散障碍物之间可能存在缝隙；
3. 弯道和 S 形道路中约束不连续；
4. 求解器可能在障碍物间隙中寻找不合理解；
5. 难以表达真实道路边界的连续性。
```

正式方案应使用连续半空间约束：

```text
道路边界作为结构约束；
动态障碍物作为避障约束；
参考线作为跟踪目标；
参考速度作为局部决策输入。
```

## 14. 总结

标准 MPC 中，道路边界应作为每个预测步的位置不等式约束加入 solver，而不是依赖 MPCC 的 Contouring 约束。

推荐实现路径：

```text
ReferencePath + LeftBoundary + RightBoundary
        ↓
按 s 对齐和重采样
        ↓
扣除车辆包络和安全距离
        ↓
生成左右边界半空间约束
        ↓
填充 lin_constraint 或 road_constraint 参数
        ↓
调用 acados solver
        ↓
输出满足道路边界约束的轨迹
```

当前 45 参数版本 solver 不具备道路边界参数入口，因此需要重新生成带线性道路边界约束的 solver，才能把道路边界真正加入 MPC 算法约束中。

## 15. 窄通道场景下的软约束扩展方案

### 15.1 问题背景

当前道路边界和障碍物避让在生成的 solver 中属于路径不等式约束：

```text
道路边界：a1 * x + a2 * y - b <= 0
障碍物椭圆：ellipse_distance >= 1
```

如果 acados 生成结果中 `ns = 0`、`nsh = 0`、`idxsh = []`，说明这些路径约束没有 slack 变量参与，是硬约束。硬约束的优点是安全边界严格，但在极窄通道、障碍物贴边、边界扣除车辆包络后局部宽度不足、线性化误差较大等场景中，约束集合可能为空，MPC 会直接求解失败。

工况 1 这类“理论上需要贴边甚至压缩安全余量才能通过”的场景，不适合把道路边界和障碍物膨胀边界全部做成不可违反的硬约束。否则只要任一预测步同时受到左右边界和障碍物的冲突限制，优化问题就会不可行，后处理只能进入减速或失败分支，无法主动寻找最小违规代价的可行轨迹。

### 15.2 推荐约束分层

推荐将约束分成三类：

```text
必须硬约束：
车辆动力学、控制上下限、速度上下限、转角上下限。

建议软约束：
道路边界安全余量、障碍物膨胀安全余量、窄通道下的横向安全距离。

运行时兜底：
solver 失败后减速停车、复用上一帧可行轨迹、降低参考速度或切换更保守模式。
```

这里的软约束不是放弃安全，而是允许优化器在“严格安全膨胀边界不可行”时，选择最小违规量的轨迹，并通过 slack 权重让违规代价足够大。实际工程中可以优先软化安全余量或膨胀量，车辆真实几何碰撞边界仍应通过更底层的碰撞检查和兜底策略保护。

### 15.3 道路边界软约束形式

原硬约束为：

```text
g_road = a1 * x + a2 * y - b <= 0
```

加入非负 slack 后变为：

```text
g_road - s_road <= 0
s_road >= 0
cost += w_road_l2 * s_road^2 + w_road_l1 * s_road
```

含义是：正常情况下 `s_road = 0`，轨迹仍满足道路边界；只有严格约束不可行或代价更高时，优化器才会让 `s_road > 0`，表示越界或压缩安全余量的大小。

代码侧在 `mpc_planner_modules/scripts/road_boundary_constraints.py` 中已增加兼容实现：

```text
soft_constraints.enable = true  # 仅在采用 slack 备选方案时启用
soft_constraints.road_boundary = true

如果模型存在 slack 变量：
    a1 * x + a2 * y - b - slack <= 0
否则：
    仍退化为原硬约束
```

### 15.4 障碍物软约束形式

当前障碍物椭圆约束为：

```text
ellipse_distance >= 1
```

加入 slack 后可写成：

```text
ellipse_distance + s_obs >= 1
s_obs >= 0
cost += w_obs_l2 * s_obs^2 + w_obs_l1 * s_obs
```

含义是：当障碍物膨胀椭圆与道路边界共同导致不可行时，优化器允许最小程度进入膨胀椭圆，但该行为会受到高权重惩罚。这样可以避免极窄通道中“一点安全膨胀量冲突”直接导致整帧 MPC 无解。

代码侧在 `mpc_planner_modules/scripts/ego_ellipse_constraints.py` 中已增加兼容实现：

```text
soft_constraints.enable = true  # 仅在采用 slack 备选方案时启用
soft_constraints.obstacles = true

如果模型存在 slack 变量：
    ellipse_distance + slack >= 1
否则：
    仍退化为原硬约束
```

### 15.5 当前实现边界

当前 `TractorHeadModel` 未定义显式 `slack` 状态或控制量，因此仅修改约束脚本和 YAML 开关不会自动让已生成 solver 变成软约束。要让软约束真正生效，需要二选一：

```text
方案 A：使用 acados 原生 path constraint slack
在 solver 生成器中为道路边界和障碍物路径约束配置 idxsh、ns、nsh，并设置 Zl/Zu/zl/zu 等 slack 代价。

方案 B：在模型中显式增加 slack 变量
将 slack 加入优化变量，并在代价函数中加入 slack 权重，同时保证 slack 非负。
```

更推荐方案 A，因为 acados 原生 slack 可以按每个路径约束分别设置松弛变量和惩罚权重，能够区分道路边界 slack 与障碍物 slack。方案 B 如果只使用一个全局 `slack`，会同时放松所有道路和障碍物约束，工程含义较粗，需要谨慎使用。

### 15.6 参数和验收方式

注意：本节为 slack 软约束备选方案。当前推荐的窄通道方案见第 16 节“距离代价 + 真实碰撞硬校验”。因此默认配置不启用 slack。

已在 `solver_generator/config/settings.yaml` 和 `test/config/settings.yaml` 中增加：

```yaml
soft_constraints:
  enable: false
  road_boundary: true
  obstacles: true
  path_slack_weight: 10000.0
```

重新生成 solver 后，需要检查生成结果：

```text
Solver.json 中 ns / nsh 不应为 0；
Solver.json 中 idxsh 不应为空；
道路边界和障碍物对应的路径约束应被加入 slack 索引；
slack 权重应足够大，正常宽路和普通避障场景下 slack 应接近 0；
窄通道不可行场景下，solver 应能输出轨迹，并在日志中记录 slack 使用量。
```

运行策略建议：

```text
第一层：使用严格权重的软约束 MPC；
第二层：如果 slack 超过阈值，降低参考速度并上报窄通道风险；
第三层：如果真实几何碰撞检查不通过，执行停车或保守 fallback。
```

## 16. 推荐方案：距离代价 + 真实碰撞硬校验

### 16.1 方案调整原因

窄通道工况下，直接把障碍物膨胀区和道路边界安全余量做成硬约束，容易让 MPC 在局部宽度不足、障碍物贴边、S 弯线性化误差较大时直接无解。即使使用 slack 软约束，也仍然是在约束层处理不可行问题，生成器需要正确配置 slack 变量、非负约束和 slack 代价。

当前更推荐的工程方案是：

```text
MPC 内部：
障碍物距离、道路边界距离进入代价函数，只引导轨迹远离风险区域，不作为硬路径约束。

MPC 输出前：
对整条预测轨迹做真实车辆轮廓碰撞检查和物理道路边界检查。

输出策略：
检查通过才输出轨迹；
检查失败则拒绝该解，进入减速、停车或 fallback。
```

这样可以避免“安全膨胀边界互相冲突”直接导致 solver infeasible，同时仍然不允许输出真实碰撞轨迹。

### 16.2 障碍物距离代价

障碍物仍然使用当前椭圆表达，但不再写成硬约束：

```text
原硬约束：
ellipse_distance >= 1
```

改为代价项：

```text
penetration = max(0, 1 - ellipse_distance)
cost += obstacle_distance_weight * penetration^2
```

其中 `ellipse_distance >= 1` 表示车辆椭圆在障碍物膨胀椭圆外，不产生惩罚；`ellipse_distance < 1` 表示进入软安全区，越深入代价越大。

代码实现位于：

```text
mpc_planner_modules/scripts/distance_safety_cost.py
ObstacleDistanceCostModule
```

该模块复用 `ellipsoid_obst_*`、`ego_ellipse_major/minor` 等参数，因此原有障碍物参数填充逻辑可以继续使用。

### 16.3 道路边界距离代价

道路边界仍然使用半空间形式：

```text
g_road = a1 * x + a2 * y - b
```

原硬约束是：

```text
g_road <= 0
```

改为代价项：

```text
violation = max(0, g_road)
cost += road_boundary_distance_weight * violation^2
```

其中 `b` 可以继续按“道路物理边界扣除车辆包络和安全余量”填充。这样 MPC 会倾向于留在安全余量内；当安全余量不可满足时，允许短暂压缩安全余量，但最终输出仍要通过真实物理边界检查。

代码实现位于：

```text
mpc_planner_modules/scripts/distance_safety_cost.py
RoadBoundaryDistanceCostModule
```

该模块复用 `lin_constraint_i_a1/a2/b` 参数，因此原道路边界半空间参数生成逻辑可以继续使用。

### 16.4 生成器接入

牵引车道路边界 solver 生成脚本已改为添加距离代价模块：

```text
solver_generator/scripts/generate_tractor_solver_with_road_constraints.py

modules.add_module(ObstacleDistanceCostModule(settings))
modules.add_module(RoadBoundaryDistanceCostModule(settings))
```

不再添加：

```text
EgoEllipseConstraintModule
RoadBoundaryConstraintModule
```

因此重新生成 solver 后，障碍物和道路边界不应再出现在 acados path hard constraints 中，而应只作为 external cost 的组成部分。验收时应检查：

```text
Solver.json 中 lh/uh 不应再包含障碍物和道路边界对应的路径约束；
parameter_map.yaml 中应包含 obstacle_distance_weight；
parameter_map.yaml 中应包含 road_boundary_distance_weight；
parameter_map.yaml 中仍应包含 ellipsoid_obst_* 和 lin_constraint_* 参数；
solver 能在窄通道下给出数值解；
真实碰撞硬校验失败时，该解不能输出。
```

### 16.5 配置参数

新增配置：

```yaml
safety_distance_cost:
  enable: true
  obstacle_weight: 200.0
  road_boundary_weight: 200.0
  hinge_epsilon: 1.0e-4
```

同时将 slack 方案默认关闭：

```yaml
soft_constraints:
  enable: false
```

权重调参建议：

```text
obstacle_weight 偏大：
轨迹更远离障碍物，但窄通道可能更贴边。

road_boundary_weight 偏大：
轨迹更居中，但避障空间可能不足。

两者都过大：
可能重新表现为近似硬约束，窄通道通过性下降。

两者都过小：
轨迹可能频繁触发真实碰撞硬校验，被运行时拒绝。
```

### 16.6 真实碰撞硬校验

测试主循环中已增加预测轨迹硬校验：

```text
test/src/main.cpp
validatePredictedTrajectory()
```

校验内容：

```text
1. 对每个预测步检查车辆椭圆与障碍物椭圆是否真实碰撞；
2. 对每个预测步检查车辆椭圆是否越出物理道路边界；
3. 只有全部通过，才使用 solver 输出更新车辆状态；
4. 如果 solver 成功但硬校验失败，拒绝该解并按不可行分支减速。
```

这样形成最终分层：

```text
距离代价：负责让优化器主动远离障碍物和边界；
真实硬校验：负责阻止碰撞轨迹输出；
失败兜底：负责在无安全轨迹时减速或停车。
```
