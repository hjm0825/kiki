# ET7 检查点54：真实故障后的显式会话恢复

所属planning_sim，fearture，96f17bb＋45/49–53，源码不再修改。前序[53 fault-02](../bounding-box-detail-53/README.md)已按原探针完成四对象真实失联/物理停稳/故障锁存/拒绝请求收集；本批执行此前48既定恢复模式：全套正常重启→公共LoadScene加载其保存v5场景→新session/epoch/启动来源、四对象初始位姿/配置核对→分别start新motion实际运动→显式stop并实际停稳/归档/UI。不是同进程清锁，也不是GP成功解锁。

48/50/51/52时序失败不取消；53两轮无慢帧不能证明修复。恢复范围可独立验证，同时原53只读timing保留以观察新场景。原验收门不变。probe完全沿用原48版本；runner沿53-v2，仅批次/case/先前场景定位改为当前显式引用。输入身份为53 fault-02保存场景及result，hash见input-bindings.json；外部CARLA/安装环境沿当前工程契约。

单场≤10分钟，观察≤512MiB，2秒只读尾采集后正常stop，失败亦照常清理。轻量报告/脚本随工程，原始失败/争议证据留到ET7验收及回退/争议结束，2026-11-29复查。不清理归档提交。

recovery-01采集完成：probe/observer/normalstop均0，launcher130，847源码不变，55有效timing/547源帧，无>100ms；17记录进程实例退出registry空。公共LoadScene恢复后新session/epoch、配置与初始位姿检查、新motion实际运动及显式stop/归档/UI由原探针收集通过，独立raw审计待。

另发现两次受控数据面退出期间scene进程take_message抛RuntimeError（Unable to convert call argument to Python object）并exit1，发生在stop阶段；不能用normalstop退出码0掩盖。原日志保留，是否影响既有退出门及根因待独立核验。没有以异常过滤/吞错制造通过。
