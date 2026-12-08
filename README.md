# HuTools 云效问题分析

在 Codex 中输入 `$hutools 运行`，按单号或当前负责人分析固定项目的云效缺陷。提供单号和故障时段可以直接开始，例如 `$hutools 分析 <单号>，检查 14:00–14:15`。登录后，HuTools 会复查目标项目并接续原单据。

- **指定单号**　核对字段、评论、附件和故障时段，对照实际业务源码，起草「问题根因」和「解决方案」。关键材料缺失时列出最小缺项。只有已有材料能定位具体观测缺口且现场具备复现条件时，才提供针对性的采集工具。
- **分析分给我的所有问题**　收齐当前负责人名下各页缺陷，按创建时间从新到旧逐张处理。草稿逐单确认，支持修改、跳过和中断后继续。
- **发布与归档**　材料和发布记录按单号存放。先展示评论全文与实际配图；确认后发布一次，重新打开云效核对文字和图片。批量复查时跳过已发布且材料未变的单。

## 安装独立 Skill

运行环境需要支持浏览器交互的 Codex、Linux、Python 3（含 SQLite）、Git，以及固定云效项目与 GitHub 业务源码的访问权限。

首次安装时，检出本仓库的 `hutools` 分支并复制完整技能目录。以下命令在目标位置尚无同名 Skill 时执行：

```sh
git clone --single-branch --branch hutools https://github.com/hjm0825/kiki.git hutools-src
mkdir -p "$HOME/.agents/skills"
test ! -e "$HOME/.agents/skills/hutools" && cp -R hutools-src/skills/hutools "$HOME/.agents/skills/hutools"
```

从旧版插件迁移时，用 `codex plugin remove hutools@hutools` 卸载旧版。配置保存在 `${XDG_CONFIG_HOME:-$HOME/.config}/hutools/issue-profile.json`，材料、草稿和回执仍位于原单号目录。在新对话里选 `$hutools`，即可从原有资料继续。首次使用会询问姓名和本地存储根目录。

## 检查

在仓库根目录运行：

```sh
python3 -m unittest discover -s tests
python3 scripts/check_bundle.py
```

[脱敏验收用例](validation/standalone/README.md) · [云效操作说明](skills/hutools/references/yunxiao.md)
