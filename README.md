# HuTools 云效问题分析

选择 HuTools，输入「运行」，工具会打开固定云效项目。首次运行确认使用者姓名和存储根目录，以后直接沿用。需要登录时在云效页面完成操作。

- **指定单号**：读取缺陷正文、字段、全部评论和附件，自行检索固定分支中的 ROS1、ROS2、叉车、无人机、MPC 和共用源码，给出「问题根因」和「解决方案」。
- **分析分给我的所有问题**：按当前负责人收齐本轮单据，从创建时间最新的一张开始。每完成一单，展示评论全文和适合说明问题的配图，由你选择发布、修改或跳过。
- **本地记录**：每张单的材料、SQLite 草稿和发布记录位于 `存储根目录/问题单号/`。已发布且材料相同的单在下次批量分析时跳过。根目录失效时重新确认路径。

两种模式都按现场证据决定是否配图。发布前可以一起审阅正文和实际图片；换图或改字后重新确认。图文评论须在同一条云效评论中核实正文和配图后才记为成功。

## 安装

需要支持插件和浏览器操作的 Codex 宿主、Python 3（含 sqlite3）、Git，以及对固定云效项目和 GitHub 业务源码的访问权限。当前实现使用 Linux 文件锁。

```sh
codex plugin marketplace add https://github.com/hjm0825/kiki.git --ref hutools
codex plugin add hutools@hutools
```

在新对话中选择 HuTools。使用本地检出做隔离验收时，可将第一条命令中的远端来源换为检出目录。Python 工具可从任意目录调用；用户数据独立于插件安装位置。

## 检查

```sh
python3 -m unittest discover -s tests
python3 scripts/check_bundle.py
```

产品约定、发布核实规则与验收示例见[需求方案](docs/yunxiao-issue-analysis.md)。安装包内的执行说明见[云效单据流程](plugins/hutools/skills/hutools/references/yunxiao.md)。
