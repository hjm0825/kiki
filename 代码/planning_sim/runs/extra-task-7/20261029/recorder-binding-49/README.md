# ET7 检查点49：记录器当前工作区绑定修复

所属planning_sim，fearture，96f17bb＋45修复/46测试。前序[48真实失败](../dynamic-safety-48/README.md)。48 motion manifest查实记录器默认旧工程project_root/vehicle_spec_path，源码hash至少scene_manager与A不同。不能以错误metadata声明A版本。

本批限定修改既有s7启动配置，显式传PLANNING_SIM_ROOT作为project_root、当前包share/config/vehicle_spec.yaml作为车辆配置；不改消息格式、记录格式、地图/车辆配置内容、算法/安全锁/阈值，不新增进程或依赖。现有45去启动跨根依赖与继续ET7授权覆盖，独立review同意无需再确认契约。原文件修改前副本before/s7_infrastructure.launch.py。旧raw不重写。

验证计划：安装launch实际参数展开→真实TaskRecorderNode使用该参数生成manifest，核root/source/spec hash；隔离换目录/缺失当前源不回退旧root；受影响包构建和实际下一次motion归档核验。仅对象/方法验证不能代替真实motion归档。运行停顿仍为独立阻断，后续缩小BEFORE_TRUTH调用范围并重验48。

轻量报告/补丁/脚本保留随工程，临时重建配置/结果在本批，旧根只读比对不迁移/修改。过程备份到本修复验收及回退期后复查；原始失败保留至ET7验收/争议关闭，2026-11-29复查。不归档删除或Git提交推送。

受影响adapter构建通过（build.log，3.10秒）；installed-binding.json三项安装launch→真实TaskRecorderNode构造及_manifest调用通过，分别旧根可读、旧根禁止、移动root/包资源且禁止原ws/maps/log路径。各11源码与spec SHA匹配当前指定资源。该测试只验证实际配置/manifest方法，不是完整Python/C++安装迁移或真实motion归档；后者仍待下一批。旧raw保留。增量patch见incremental.patch，独立复审待登记。

50四份真实motion manifest核验通过：real-motion-binding-50.json记录各11项当前A源码hash与当前安装包spec路径/hash一致。49元数据修复的真实运行验证完成；不代表物理测试或完整归档审计通过。
