# 原始源码基线范围

Git 精简仓库保留：

- `20260921-115021/manifest.json`；
- `20260921-115021/worktree-audit.json`；
- `20260921-115021/git_heads/` 中各原仓库已记录提交的归档。

完整的 `original_worktree.tar.gz` 约 337 MB，不进入普通 Git；它保留在用户的完整
工程备份中。运行、构建和恢复精简仓库不依赖该压缩包。

