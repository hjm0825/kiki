# ROS1 参数系统完整逻辑闭环

## 0. 一个核心前提：一切都是"名字解析"

ROS 里参数、话题、服务的命名规则**完全一样**，都遵循同一套"图资源名称 (Graph Resource Names)"解析规则。你理解了参数路径，话题和服务的 remap 也就通了。所以整个体系的根，就是**一个字符串如何被解析成参数服务器上的绝对路径**。

参数服务器 (Parameter Server) 本质上就是 `roscore` 里的一个**全局字典**，key 是绝对路径字符串，value 是数据。你所有操作最终都是往这个字典里读写。

```
参数服务器（一个全局 dict，key 必须是绝对路径）
/freespace_planner/max_speed        -> 3.0
/freespace_planner/vehicle/length  -> 4.8
/use_sim_time                       -> true
```

**关键认知：参数服务器里存的 key 永远是绝对路径。** 相对/私有/命名空间都只是"书写时的简写"，在写入前都会被解析成绝对路径。

---

## 1. 四种名称的解析规则

假设当前节点的完整名字（node name）是 `/freespace_planner`（在命名空间 `/` 下，节点名 `freespace_planner`）。

|类型|写法|解析规则|解析结果|
|---|---|---|---|
|**全局/绝对**|`/max_speed`|以 `/` 开头，不做任何拼接|`/max_speed`|
|**相对**|`max_speed`|前面拼上**节点所在的命名空间**|`/max_speed`|
|**私有**|`~max_speed`|前面拼上**节点的完整名字**|`/freespace_planner/max_speed`|
|**基础**|`max_speed`（不含`/`）|相对名的特例|`/max_speed`|

解析口诀：

- `/` 开头 → 绝对，所见即所得
- `~` 开头 → 私有，拼**节点全名**
- 什么都不带 → 相对，拼**命名空间**

> 关键区别就在"相对"和"私有"：相对拼的是**命名空间**，私有拼的是**命名空间 + 节点名**。私有比相对多拼了一层节点名。

如果节点在命名空间 `/car1` 下（节点全名 `/car1/freespace_planner`）：

|写法|解析结果|
|---|---|
|`/max_speed`|`/max_speed`|
|`max_speed`|`/car1/max_speed`|
|`~max_speed`|`/car1/freespace_planner/max_speed`|

---

## 2. 命名空间 (Namespace) 与节点名的关系

- **命名空间**是节点"住在哪个文件夹"，**节点名**是节点自己的"文件名"。
- 节点全名 = 命名空间 + 节点名，例如 `/car1` + `freespace_planner` = `/car1/freespace_planner`。
- 私有命名空间 `~` 之所以叫"私有"，是因为它就是**以节点全名为前缀**的那一层，天然属于这个节点自己，别的节点默认不会去踩。

这解释了为什么私有参数适合放"这个节点独有的配置"（车辆几何、搜索参数），而全局参数适合放"大家共享的东西"（`/use_sim_time`）。

给节点设置命名空间的方式：

```xml
<group ns="car1">
    <node name="freespace_planner" pkg="freespace_planner" type="..."/>
</group>
<!-- 或直接 -->
<node name="freespace_planner" ns="car1" .../>
```

---

## 3. `<param>` vs `<rosparam>`：两种写参数的工具

这是你那个 launch 文件里的核心。两者都往参数服务器写，但粒度不同。

### `<param>`：写**单个**参数

```xml
<param name="max_speed" value="3.0" type="double"/>
```

- 一次一个 key-value。
- `name` 遵循第 1 节的解析规则。**放在 `<node>` 标签内部时，`name` 会被当作私有参数**（自动加 `~`/节点名前缀）——这是 launch 文件的一个特殊便利规则，见第 5 节。

### `<rosparam>`：批量操作，通常配合 **YAML**

```xml
<rosparam command="load" file="$(find freespace_planner)/config/freespace_planner.yaml"/>
```

- `command` 可以是 `load`（从文件加载）/ `delete` / `dump`。
- 能一次性把整个 YAML 的层级结构灌进去，YAML 里的嵌套字典会变成命名空间层级。

**一句话区分：`<param>` 写一个标量，`<rosparam>` 写一整棵（来自 YAML 的）树。**

---

## 4. YAML 文件如何映射到参数路径

YAML 的嵌套结构 = 参数路径的层级。假设 `freespace_planner.yaml`：

```yaml
max_speed: 3.0
vehicle:
  length: 4.8
  width: 2.0
hybrid_astar:
  grid_resolution: 0.1
  max_iter: 10000
```

在你的 launch 文件里，`<rosparam>` 写在 `<node name="freespace_planner">` 内部，所以它被加载到**私有命名空间 `~`**（即 `/freespace_planner/`）下，最终参数服务器上是：

```
/freespace_planner/max_speed              = 3.0
/freespace_planner/vehicle/length         = 4.8
/freespace_planner/vehicle/width          = 2.0
/freespace_planner/hybrid_astar/grid_resolution = 0.1
/freespace_planner/hybrid_astar/max_iter  = 10000
```

节点代码里这样读（私有 handle）：

```cpp
ros::NodeHandle pnh("~");
double v;      pnh.getParam("max_speed", v);              // -> /freespace_planner/max_speed
double len;    pnh.getParam("vehicle/length", len);       // -> /freespace_planner/vehicle/length
```

**加载位置由 `<rosparam>` 放在哪里决定：**

- 放在 `<node>` **内部** → 加载到该节点的私有命名空间 `~`。
- 放在 `<node>` **外部**（launch 顶层）→ 加载到全局 `/`（或当前 `<group ns>` 的命名空间）。

如果想把 YAML 加载到指定子命名空间，用 `ns` 属性：

```xml
<rosparam command="load" file="..." ns="hybrid_astar"/>
```

---

## 5. launch 文件里 `<param>`/`<rosparam>` 的"位置决定前缀"规则（最容易踩坑处）

同一个标签，写在 `<node>` 内 vs 外，前缀完全不同：

|位置|`<param name="foo">` 解析成|
|---|---|
|`<node name="X">` **内部**|`/X/foo`（私有，自动加节点名前缀）|
|launch 顶层 `/`|`/foo`|
|`<group ns="car1">` 内|`/car1/foo`|

所以你 launch 文件里的 `<rosparam command="load">` 因为在 `<node>` 内，所有参数自动进了 `/freespace_planner/` 私有空间——**这正是注释里说的 "into the node private namespace (~)"**。

---

## 6. 代码里的 NodeHandle：句柄决定相对名的基准

C++ 里读参数用哪个 handle，直接决定"相对名"往哪拼：

```cpp
ros::NodeHandle nh;        // 相对句柄，基准 = 命名空间  -> nh.getParam("max_speed") 读 /max_speed
ros::NodeHandle pnh("~");  // 私有句柄，基准 = 节点全名  -> pnh.getParam("max_speed") 读 /freespace_planner/max_speed
```

- **launch 里用私有加载 + 代码里用 `~` 句柄读**，是最常见、最推荐的组合，配套自洽。
- 你 launch 里的 remap `~plan` → `/freespace_planner/plan`，同理：把私有服务名映射成了一个固定的全局名，这样别的节点用绝对路径 `/freespace_planner/plan` 就能稳定调到，不受命名空间变化影响。

---

## 7. 命令行 `rosparam`（运行期操作参数服务器）

launch 里的 `<rosparam>` 标签和命令行 `rosparam` 是同一套东西的两种入口：

```bash
rosparam list                          # 列出所有 key
rosparam get /freespace_planner/max_speed
rosparam set /freespace_planner/max_speed 5.0
rosparam load config.yaml /freespace_planner   # 加载到指定命名空间
rosparam dump backup.yaml /freespace_planner   # 导出
rosparam delete /freespace_planner/max_speed
```

注意：`rosparam set/load` 改的是参数服务器，但**大多数节点只在启动时读一次参数**，运行中改参数服务器不会自动生效（除非节点用了 dynamic_reconfigure 或自己轮询）。

---

## 8. 整套逻辑闭环（一图总结）

```
                    ┌─────────────────────────────────────┐
   写入侧            │        参数服务器 (roscore)          │        读取侧
                    │   全局字典, key 恒为【绝对路径】       │
 YAML 文件 ─────┐    │                                      │
                │    │  /freespace_planner/max_speed = 3.0  │
 <rosparam load>├──► │  /freespace_planner/vehicle/length   │ ◄──┐ NodeHandle("~").getParam("max_speed")
                │    │  /use_sim_time = true                │    │ NodeHandle().getParam("...")
 <param>    ────┤    │                                      │    │ rosparam get / set
                │    └─────────────────────────────────────┘    │
 rosparam CLI ──┘                    ▲                           │
                                     │                           │
             写入位置决定前缀:                         读取句柄决定基准:
             · <node>内 → 私有 ~（/节点名/…）           · nh("~")   → 私有前缀
             · 顶层     → 全局 /                        · nh()      → 命名空间前缀
             · <group ns>→ /命名空间/                   · 绝对 /…   → 直读

  名称解析统一规则（写入和读取都用它）:
     "/foo"  绝对 → /foo
     "foo"   相对 → 命名空间 + foo
     "~foo"  私有 → 节点全名 + foo   （= 命名空间 + 节点名 + foo）
```

**闭环的核心一句话：**

> 参数服务器只认绝对路径；`~`/相对/命名空间都只是**书写简写**，由"名称解析规则"统一翻译成绝对路径。写入时**位置**决定前缀，读取时**句柄**决定基准，只要两端约定的绝对路径一致，参数就能对上。你 launch 文件"私有加载 + `~` 句柄读取 + remap 私有服务到固定全局名"就是这套规则最标准的用法。