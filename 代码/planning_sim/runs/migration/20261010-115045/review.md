# 迁移 Review / Done Gate

日期：2026-10-10  
结论：文件与目录迁移静态验收通过；环境恢复、构建及联机验收按用户要求延后。

| 用户要求 | 实现与证据 |
| --- | --- |
| 迁移至 Git 管理的 planning_sim | 工程与 Git 根目录统一，旧嵌套目录已移除；verification.json 的 flat_root |
| 保持当前源码真实逻辑 | 738个原Git源码文件逐字节保留；769个源码/地图/工具/入口文件的内容及可执行位核验；没有修改tracker或算法 |
| 带入最新docs与审计 | 当前25份文档按当前版带入，保留Git版恢复说明；24份审计、18份需求证据原样导入；imported_docs_and_evidence_identical |
| 后续恢复Codex开发上下文 | 根目录AGENTS.md、README及当前开发状态，真实性约束与S8待验收状态明确；旧hook不启用 |
| 保留恢复能力和用户资产 | 原Git历史、迁移前tag、Git bundle及工作树备份；planning_sim1检查范围内源码/文档/记录共用原始指纹核验未改变 |
| 用户先上传然后恢复 | 已留上传与恢复说明；本轮未运行恢复、构建、仿真或推送 |

## 差异与验证

机器可读结果为 verification.json（12项静态检查）；逐文件清单、遗漏大证据范围及
校验为 migration-manifest.json。待提交树通过Git archive检查，证明所验证内容进入
Git而不是仅留在本地。源目录的额外未跟踪.orig备份未批量带入；原先已跟踪的7个
.orig文件按原样迁移，避免此次混入清理操作。所有旧版本内容仍可通过迁移前tag查看。

初次全量空白检查退出2，原因是历史source-baseline.diff中的空格/tab和保留的原
README末尾空行；诊断完整保存在whitespace-initial.json。这些是原始证据，按要求
保留原字节；有效工程文件空白检查通过，Markdown两空格换行允许。没有修改原始
差异来让格式检查通过。

## 剩余边界

- 未验证CARLA实际解压、恢复后构建/安装态、联机运行；迁移静态通过不等于这些项目通过。
- S8原生障碍减速停车重新验收仍待执行，ET2–ET7功能仍未实施。
- 原始大日志、rosbag、环境和完整源码压缩包仍在planning_sim1；未进入Git。完整异机备份仍由用户后续落实。
- 不修改系统配置、全局Codex登录/Hook、旧工程权限或历史只读目录。
- Git push由用户执行。上传后在Codex打开planning_sim根目录继续后续任务。
