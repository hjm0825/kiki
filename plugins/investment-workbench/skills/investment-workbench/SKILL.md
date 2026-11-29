---
name: investment-workbench
description: 启动投资交易工作台、选择已有或新建本地资料库，并进入投资业务。
---

# 投资交易工作台

本插件使用本机 Node.js 22.13 或更新版本。以本技能文件所在目录为基准解析 ../../tools/workbench.mjs，使用其绝对路径运行 node。首次调用先执行 status。若返回 choose_library，询问用户是否已有投资资料库及其位置。在用户实际选择并授权前停止，不搜索磁盘或猜测路径。已有资料库执行 existing <用户选择的绝对路径>，新建执行 new <用户确认的空目录>。返回绑定结果后告知所用路径。后续先检查 status；绑定失联时提示重新定位，不能自动创建替代账本。已绑定使用 start 打开本地工作台；业务命令统一从 cli 进入。

单独要求安装或核验时只执行相应动作。用户有业务意图时按 ../investment-director/SKILL.md 和 ../../workbench/docs/team-operations.md 处理。用户只说运行时先完成资料绑定，再展示可用入口。凭证和资料只进入已绑定的本地目录。
