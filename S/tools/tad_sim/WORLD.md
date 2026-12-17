# 单主车场景的可编辑路障

## 保存和运行

已创建或迁移的场景通过 `POST /api/v2/scenes` 修改。先读取当前场景修订和默认修订，再发送 save，保留已有主车参数时传入空 changes。省略 barriers 保留原有列表，提供列表则整体替换。下面使用局部地图坐标，单位为米和弧度。编号为 1 至 1073741823 的整数，不能与原生静物重号。生成感知对象时按静物类别加上 1073741824。

```json
{
  "action":"save","request_id":"save_b1","ego":"Ego_001","scene_id":2,
  "revision":1,"defaults_revision":0,"changes":{},
  "barriers":[
    {"event":"place","at_ms":2000,"command":{"op":"add","id":77,"x":50,"y":1.5,"yaw":0,"length":2,"width":6,"height":1}},
    {"event":"shift","at_ms":5000,"command":{"op":"move","id":77,"x":51,"y":1.5,"yaw":0}},
    {"event":"clear","at_ms":12500,"command":{"op":"remove","id":77}}
  ]
}
```

时刻必须落在 50 ms 步上。该例用于说明固定时间动作。正式场景 C 的撤障时间取决于主车状态，不能采用上述固定时间。使用保存结果的修订号准备 v2 手动运行。原生静物始终由 Traffic 管理。

## 人工操作

从 `/api/live/{token}` 的 packet.frame.world 读取 epoch 和目标路障的 created_ms。向 `POST /api/v2/sessions/{token}/actions` 发送操作。添加时省略 target_created_ms，移动和撤除时必须提供。请求编号用于去重，换内容须换编号。以下编号和时刻仅举例。

```json
{"request_id":"clear_once","scene_epoch":12345,"target_created_ms":2000,"command":{"op":"remove","id":77}}
```

queued 只表示已受理。暂停时未推进的操作可能随停止而取消。检查 world.results 中的来源、事件号、下发时刻、拒绝原因及生效时刻，并复核 world.entities。每一步先推进车辆并检查与原路障的接触，后执行场景及人工操作，再按变更后的真值生成感知。若在撤除时发生接触，可从 world.script_contacts 和 world.ego_contacts 追溯，撤除后的实体列表中已无该障碍物。主车的 collision 字段会保留本次任务发生过的碰撞。移动取直线平移和最短角旋转，扫掠无法排除接触时拒绝，单步同一实体最多一次生效。

脚本速度条件和实速观测在 script_feedback 中分别记录。现阶段抽取原生单一绝对时间条件中的速度目标。Traffic.time 可能始终为零，按对象自身时间核对上一调度步。感知回读 perception_rx 是 S 的话题订阅观测，不能据此断言 P1 内部处理完成。

录制结束后，向 `/api/v2/scenes` 发送 convert_barriers，带上 ego、scene_id、run_id 和 events（人工请求编号列表）。只转换实际生效且有对应存档帧的操作，使用实际生效时刻。转换不修改录制及场景，检查返回列表后合并到待保存的场景副本。隔离复核脚本为 `python3 -B S/tools/tad_sim/probes/isolated.py production_world`。

## Traffic 许可

在业务元素中画 Traffic 多边形，设置区域编号，将入口触发线放在区界并关联区内的 stop 点。wait 不会转换为 stop。运行时只向本次规划地图副本追加启用的区域和停车点，按话题和服务分别核对。入口由后轴跨界这一仿真步穿过的线确定，零条或多条均保留未确认状态。入口对应的配置点和 P1 在 /global_route_path 发布的分段端点须分别核查。

在事件中选择「区域许可」，从「进出区域」选择进入，或使用条件组合和延时。人工触发时在实况的「事件执行节点」选中相应事件，点击「手动触发放行事件」。按钮触发该事件的全部动作，仍受组合条件和触发上限约束。回放不提供此操作。每个触发实例独立执行下列发送设置。

| 方式 | 规则 |
|---|---|
| 单发、限次 | 默认只发一次。限次按 50 ms 的整数倍间隔，计入首发 |
| 周期 | 持续时间到达或停止条件先满足即停止，该步不再发 |
| 至对应回显 | 仅在收到唯一关联的原始 PointStamped 后停止，可设置超时。回显和超时同时到达时先认回显 |
| 不发送 | 留下触发记录，发送时刻为空 |

可指定不同的发送编号，或按本次运行内从 1 开始的序号重播原文。P1 仅能匹配编号。原文相同的多次发送在回显中保留候选序号。过期时刻及车辆、请求、访问、版本附注均只供 S 复核，不改变原始消息。

在帧内核对 world.permits 的 visits、sends、replies，按 navigation.states 和 checks 查看 P1 状态和日志，另查 speed 实速。observed_ms 是回调时 S 的仿真时钟，frame_ms 是归档帧，read_ms 是读取日志的仿真时刻。动作完成只表示发送流程结束。状态 5 表示区域等待，单一状态码可能遮蔽其他停因。旧入口的固定输入单列在 fixed_inputs。新版入口不再自动发布 1 和 48。

## 冻结、步进及独立导航暂停

在新版手动运行的底栏点击「暂停导航」，再从车辆状态查看实速。主车请求受控停车，世界和其他参与者仍在推进。播放器的暂停键冻结整个世界。再次按播放键只恢复世界，另点「继续导航」才请求 P1 解除导航暂停。按钮显示最近的下发请求，实际响应查看 navigation.states 和实速。

冻结后可单步，或输入步数或秒数再点「前进」。每步为 50 ms，0.5 秒实际执行十步。步进后保持世界冻结。长暂停可能导致控制门控暂时拒绝，检查 control.lease_age 的仿真与墙钟年龄、wall_only_expired、control.accepted 和 reason。

通过同一运行的 actions 接口操作时，scene_epoch 来自当前帧 world.epoch。步进指定冻结时刻 at_ms，并任选 steps 或 duration_ms。导航暂停及继续指定 task 和 navigation，分别使用 pause 和 continue。冻结时提交的编辑或导航操作还需指定 frozen_ms，须等于当前冻结时刻。使用以下相互独立的请求格式。

```json
{"request_id":"pause1","scene_epoch":12345,"task":"运行编号/1","navigation":"pause"}
{"request_id":"edit1","scene_epoch":12345,"frozen_ms":9050,"event_edit":{"撤障":{"condition":{"type":"time","ms":9600},"actions":{"执行":{"command":{"op":"remove","id":71}}}}}}
{"request_id":"undo1","scene_epoch":12345,"frozen_ms":9050,"undo":"edit1"}
{"request_id":"step1","scene_epoch":12345,"at_ms":9050,"duration_ms":500}
```

冻结中的编辑先列入实时查询的 previews。可用「撤销预览」撤回最后一项，或通过 undo 指定待撤回的请求编号。首次步进或恢复时由 SDK 读取保留的请求，实际执行仍校验路障位置、实例及扫掠。查看 manual_requests、world.results 和 world.event_overrides。event_edit 将新增或尚未触发的完整事件合并在一份预览中，不能改写既有触发。若需要人工触发，先应用事件修改。冻结编辑不会改写原场景。新建场景、切换道路几何、车型或算法版本应另行启动。

相同请求编号、相同内容的重试返回原回执。步进中若 SDK 回读缺失、跨代或时钟异常，禁止自动重试。查询实际帧，并停止后重新初始化。

### 临时脚本车和行人

冻结后点「临时交通」。界面以主车后轴为原点，向前、向左为正，相对朝向用度。提交后核对预览，可在推进前撤销。单步后检查 world.results，再从列表选择已生效的临时对象来调速、改路线、移动或移除。原场景中的车、行人和静物继续由 Traffic 管理，不会出现在这个编辑列表。只有主车运行算法。

接口使用地图平面坐标（米）和弧度。下面两次请求分别在加入前和生效后提交，实际使用时替换场景代号、冻结时刻、坐标及创建时刻。

```json
{"request_id":"walk1","scene_epoch":12345,"frozen_ms":9050,"command":{"op":"add","kind":"pedestrian","id":1,"x":17,"y":-1.4,"yaw":1.570796,"length":0.45,"width":0.55,"height":1.7,"speed":1.4,"route":[[17,2.8]]}}
{"request_id":"hold1","scene_epoch":12345,"frozen_ms":9100,"target_created_ms":9100,"command":{"op":"script","kind":"pedestrian","id":1,"speed":0}}
```

vehicle 和 pedestrian 各自使用 1 至 536870911 的本地编号。后续操作用 world.entities 的 script_id 和 created_ms 指定实例。轨迹按仿真时间以指定速度（米/秒）依次驶向 route 中的绝对目标点，转角处直接切换方向，终点停车。可用 script 替换速度、剩余目标点或两者。感知对象不含未来路线。脚本无自主避障，接触只记录，不替主车制动。查看 world.script_contacts 和 world.ego_contacts 时需对照来源时刻，原生对象可能来自上一步。主车转向时仅核对离散帧轮廓。

## 运行调参

手动发车后等待 frame.tuning.ready。参考下列两次独立的 actions 请求。冻结时另带 frozen_ms。第一项只申请修改，冻结预览可撤销。第二项须在下一帧确认调参状态后主动提交，引用原申请，另读当前场景和默认修订。

```json
{"request_id":"apply","scene_epoch":12345,"tune":{"role":"control","version":"C1.0.0","key":"c1_control/lookahead_base","value":0.6}}
{"request_id":"save","scene_epoch":12345,"save_tuning":"apply","revision":1,"defaults_revision":0}
```

在 frame.tuning.events 查当步变化，在 latest 查各参数最近一次申请。默认范围仅限本次运行。冻结 P1/C1 仅有 next_start，不向运行进程下发。主动保存只写此场景的主车配置，返回新修订并在 ego-config.sqlite 的 tuning_saves 保留来源。发车快照不变。下次发车另查 module-readback.json。基线和批量禁用临时调参。

新包按声明使用 ROS 参数服务。immediate 可直接请求。conditional 的「静止时」按 S 实测速度等于零检查，未满足时等待，其他无法验证的条件不下发。只有模块原子设置成功、对应参数变更消息携带有效时间、独立读回同类型同值时才报告参数生效。条件项还需提交时刻的静止证据。缺项保留 unconfirmed，拒绝为 rejected。参数生效时刻取模块消息时间扣除 ROS 时钟偏移，不能据此认定算法已在某一帧使用该数值。

## 运行干预面板与右键菜单

手动导航出现实时帧后，点底栏「运行干预」。左侧面板可收起。主车固定为 Ego_001。选择路障、临时车辆或行人，填写尺寸和朝向。临时脚本默认沿指定朝向走完填写的行程后停车。在「交通控制」或地图右键选择对象，按创建时刻绑定本次实例。可移动、删除、停车、启动、调速。已到终点的脚本需先在冻结编辑器中重设路线。原有对象归 Traffic，右键仅显示来源和限制。

* 地图直接放置切换到俯视图。鼠标移动预览，绿色表示当前空闲，红色表示重叠，每格滚轮转 15°。左键提交，Esc 取消，退出后滚轮恢复地图缩放。对象移动还需在实际执行帧通过全程扫掠检查。
* 立即放置采用相对主车坐标。默认正向从车头量至对象近端，负向从车尾反向量，旋转后按轮廓投影重算。后轴模式改为指定对象中心。横向左正右负。纵向间距和最小轮廓净距分列。执行结果核对 world.results 中的 placement、实际指令坐标与 effective_ms。
* 接口在 command 外加 reference，取 boundary 或 axle。仅用于新增，command.x、y、yaw 分别为有符号纵距、左偏和相对朝向（弧度）。脚本 route 为以落点为原点、沿执行帧主车前向及左向的米制偏移点列。不带 reference 时沿用世界坐标。预览不占位，实时与冻结均按执行时刻重新检查。
* 「场景事件与 Traffic 放行」可手动请求触发，另从执行节点复核条件与实际发送。冻结时可编辑事件定义，修改后先预览，单步或恢复才执行。环境和感知控制的可用性按实际接入通道展示。
* 在「本次干预记录」勾选已生效的对象操作，点「将所选操作转为事件」。停止导航，在当前场景或通过原生另存得到的同图副本打开「事件」，点击「导入干预」。选择暂存在当前窗口内。初始条件取各自生效时间，位置取实际落点。检查编号及动作顺序，调整触发条件，逻辑检查后主动保存。原录制保持不变。调参单独保存，不把预览、拒绝、导航暂停或算法回执转换成场景对象。

### 冻结 P1 的能力限制

「改路与异常」为单独标明的模拟演示。模拟候选图聚焦阻塞位置，紫色为原路，橙色为候选。暂不处理可再次展开，拒绝、原路恢复、候选变化或运行上下文变化会使旧授权失效。模拟二级重试预算示例为两次，三级须依次核实停稳、排除故障、重建上下文及用户确认，四级另需人工复位及任务重评。普通继续不解锁，收起面板仍有提示。演示选项仅用于核验界面流程，实况车速单独显示。没有向 P1 发送模拟决定，也不能作为 P1 主动改路、制动、恢复或专项通过证据。
