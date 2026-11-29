# 投资交易工作台

从用户选定的本地投资资料库开展持仓检查、记账、研究和复盘。工作台程序、网页、对话桥接及岗位技能都随插件安装。

## 安装

需要 Node.js 22.13+ 和支持插件的 Codex。

```sh
codex plugin marketplace add https://github.com/hjm0825/kiki.git --ref investment-workbench
codex plugin add investment-workbench@investment-workbench
```

在新对话选择「投资交易工作台」并发送“运行”。首次选择已有工程、知识库或数据目录，也可指定新的空目录。账本通过 active-store.json 定位。独立空库或已恢复的便携备份使用 workbench.sqlite。绑定保存在用户主目录的 .investment-workbench/library.json 中，插件更新后继续生效。账本、凭证与研究原件保存在选定的本机资料库。

工作台监听 127.0.0.1:8787。已有服务只在实际数据目录相同时复用。若要迁至另一台电脑，可在无活跃任务时运行 workbench/scripts/team-backup.mjs create <账本文件> <数据目录> <空备份目录> [授权的知识库根目录] [原工程根目录]；在新电脑上用 restore <备份目录> <空目标目录> 还原后绑定该目录。另行保留未登记的个人笔记及其他原件。

研究使用当前 Codex 登录及公网数据源。Python 增强解析与宏观数据依赖见 workbench/scripts/requirements*.txt 和 research-requirements.txt。可用 WORKBENCH_RESEARCH_PYTHON 指定解释器。原工程已有 vendor 环境时复用其中的依赖。
