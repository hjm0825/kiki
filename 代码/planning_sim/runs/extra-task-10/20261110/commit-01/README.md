# ET10-P1 本地提交记录

2026-11-10，ET10-COMMIT-20261110-01。用户明确要求整理修改描述并本地提交，push由用户执行。只提交既有ET10实现和相关需求/评估/轻量证据，不新增算法或重跑整车，不系统安装，不改pending。

## 提交范围

| 仓库 / 分支 | 内容与理由 | 验证和边界 |
| --- | --- | --- |
| messages / sim_feature | 抽出module_diagnostics，旧诊断头兼容转发；统一五消息包与公共诊断的ROS2正式构建/原生DEB入口，精确依赖和架构、来源组合记录，修复多架构版本查询 | 公共Source测试、真实旧消费者构建、九DEB依赖/解包运行及APT模拟；ARM/ROS1真实构建待验 |
| global_path_planner / route_planner_sim_feature | 合入3.0.21新版六端点/心跳日志，保留边ID/故障隔离；切公共诊断依赖；GP与planning_fault原生打包入口 | 独立九包、原生/真实B01重映射/DEB解包/活动安装探针通过；自由路径仅接线，ARM待验 |
| move_base / move_base_sim_feature | 六文件仅迁移诊断测试类型、话题和测试依赖 | 四诊断目标及cycle timing通过；生产算法不变，ET9待修改问题保持 |
| local_path_planner / local_path_planner_sim_feature | 四文件仅迁移两个诊断测试与依赖/隔离remap | 两诊断目标通过；生产算法未改 |
| 主仓库 / fearture | adapter五节点诊断及GP六业务remap、Python公共类型、RViz公共类型/依赖、geo_lib打包入口；更新四子模块指针；ET9新版GP评估、ET10需求/设计/部署/简明记录及轻量证据 | 9/30/32包构建、所选回归、101项Python安装身份/接线、8项打包保护、九包199依赖、APT模拟及节点探针；本批未重新跑CARLA整车 |

另三个子模块decider、decision_planning、route_map_server无变更，不创建空提交。准确文件清单和原位保留范围见[inventory.json](inventory.json)，详细验证与失败仍见[实施报告](../gp-implementation-01/README.md)。本机amd64结果不能替代ARM车端验收，ET10整体未完成。

## 暂存与恢复

先四子模块本地commit，再主库登记准确gitlink。使用明确文件清单；DEB/build/install/原始日志录包/失败试制制品/旧库二进制保留本机不提交、不删除。轻量报告、源码身份和恢复清单进入Git，但不代表原始证据也随克隆携带。PROJECT_CONTRACT本机绑定及pending维持既有不跟踪约定。

本机Git直接读取部分文件呈现TSZ封装，Python读取为已验证源码；沿用ET9方式，把同一可读字节写入Git对象并核对索引，避免提交加密封装或制造无真实内容差异的改动。不改工作区源文件。恢复依据原提交与本次commit差异，未经另行授权不reset/revert。

实际子模块提交将登记module-commits.json；父库本批提交用 `git log -1 --format='%H %s' --grep=ET10-COMMIT-20261110-01` 查询，避免提交内自引用哈希。用户发布时先push子模块、后push主仓库；本次不执行网络push。

## 已完成子模块提交

| 仓库 | 分支 | 本地提交 |
| --- | --- | --- |
| messages | sim_feature | 6e8e9d33784dfd87dae1e235aec64a5e3ff97710 |
| global_path_planner | route_planner_sim_feature | 0d0fd99ec229d1cb405e49f161d9c319de8c2563 |
| move_base | move_base_sim_feature | a08453fd3ea6c5a0cf4ce758e6f8ea03b1c25530 |
| local_path_planner | local_path_planner_sim_feature | e7a637fed17625890a5ab9f61c628b1efc76623c |

主仓库提交信息包含ET10-COMMIT-20261110-01，可用上方命令查询；commit-01目录记录纳入主库。暂存审核包括实际blob与可读工作树一致、源码范围和空白检查，不因纯提交重复运行功能测试。

## 用户手工push顺序

在工程根执行，通常取决于内网连接；每条成功后继续，首条失败即停止并保留完整错误。没有force，不先发布依赖尚未推送的主库gitlink。

```bash
(
  set -e
  git -C ws/src/messages push origin sim_feature
  git -C ws/src/global_path_planner push origin route_planner_sim_feature
  git -C ws/src/move_base push origin move_base_sim_feature
  git -C ws/src/local_path_planner push origin local_path_planner_sim_feature
  git push origin fearture
)
```

以上命令未由Codex执行；成功标志为四个子库和主库push均退出0。若远端拒绝非快进，不自行force或丢弃本地提交，先核查远端差异。

暂存检查发现新探针一行尾随空白，已仅移除该空白并同步最终文件指纹；Python语法复核通过，功能逻辑未变，不重复运行节点。各历史input-hashes继续保留实测脚本原指纹。Git自动把公共实现/测试识别为重命名，精确清单核对使用--no-renames同时检查迁移来源与目标。
