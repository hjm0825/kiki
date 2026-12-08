# ET10-P2 本地提交记录

2026-11-11，ET10-COMMIT-20261111-01。用户明确要求本地Git提交，push由用户执行。范围仅已批准的GP诊断开关、GP单DEB及相关文档/轻量验收证据；不新增功能、不重新构建、不系统安装。

## 范围与验证

- global_path_planner：仿真默认ON、装车make默认OFF；一个GP DEB包含route_planner和planning_fault完整安装内容。
- messages：公共原生打包工具独立于module_diagnostics，按模式打包和审计依赖，源码恢复支持缺少诊断包。
- 主仓库：geo_lib共享打包入口、仿真恢复入口、三个验证脚本、需求/部署/逐模块记录、两子库指针及轻量证据。

[精确文件与排除清单](inventory.json)、[子模块提交](module-commits.json)、[实施与本机验收](../gp-diagnostic-switch-01/README.md)。21个执行文件与验收指纹一致；暂存时核对blob内容、范围及空白。本批仅整理提交，不重复功能测试；ARM现场待验，活动安装未更新，其余模块后续推进。

## 证据、保留与恢复

新增release-receipts是原制品JSON回执的逐字节副本，索引保留原位置/哈希。回执中的git_head仍是构建时发现的承载仓，原模块来源见source-origin-map.json；不改写历史回执。轻量JSON、JUnit、探针结果及受控图输入随Git；DEB、构建安装、原始日志录包、before及试制/恢复副本保留本机，不删除或迁移。Git克隆不等于携带全部原始证据。

先提交两子库，再主库登记准确gitlink。仅按清单暂存，保护其他已有改动。恢复依据inventory中的原HEAD及本次差异，不自动reset/revert。主库本次提交号使用 `git log -1 --format='%H %s' --grep=ET10-COMMIT-20261111-01` 查询，避免提交内自引用哈希。

## 用户自行push

在工程根执行，通常耗时取决于内网；每条成功再继续。未由Codex执行，不使用force。

```bash
(
  set -e
  git -C ws/src/messages push origin sim_feature
  git -C ws/src/global_path_planner push origin route_planner_sim_feature
  git push origin fearture
)
```

成功标志为三条push退出0；失败保留报错并停止，远端非快进时先核查差异，不覆盖远端。

## 已完成子模块提交

- ws/src/messages：`b103d071fce93b68b27ac008d1fe33e61fcac65d`（sim_feature）。
- ws/src/global_path_planner：`41aea40f84c02a6fab96d89ba0682101244565e7`（route_planner_sim_feature）。

提交后核对：21个执行文件的Git blob与验收指纹一致，两个子库清洁、主库gitlink正确。本机shell Git仍将部分文本显示为修改，但Python读取视角的git diff为空，属于此前已记录的TSZ封装读取差异；未清理或重写相关文件。本次提交按可读字节核对，不提交封装字节。

## 用户push/pull后只读复核（2026-11-11）

用户澄清仅完成Git上传及pull同步代码，并未运行环境恢复。主库和GP/messages的HEAD与本地远端跟踪引用一致，两个gitlink正确，21文件与验收指纹相同；[检查结果](post-pull-check.json)。三仓实时远端查询均失败，不能据此声称再次核实服务器状态。活动GP构建仍是11月10日P1，缺少新开关缓存和生成的模式头；启动新版仿真前须按部署说明重建。本次未改源码、重建、启动节点或提交推送；此检查记录在本机新增，尚未入Git。
