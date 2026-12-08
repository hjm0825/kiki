# ET9-GP-PACK-COMMIT-20261116

用户明确授权本轮本地Git提交，push由用户执行。提交前登记：

- GP route_planner_sim_feature@d065fc7ec66cc0591a8ffa8f8d4371834e232077：仅tools/package_gp.py、test_package_gp.py、README.md三文件，工作树与最终已测SHA256完全一致。恢复旧DEB名/路径及直接覆盖重建；不改业务源码、公共消息或内部版本策略。
- 主库 fearture@7cd2814a911c67af3b8a0843cfb3d13b2b783e25：GP指针、ET9方案新增章节、六份共享文档的本轮新增段落、本批小型脚本/结果/回执/必要日志。暂存区为空；精确构造共享文档索引内容，保留同文件其它未提交修改。无关工作树哈希留临时复核。
- 不提交workspace源码副本/构建/安装/DEB/源码包、外部依赖原件、本机PROJECT_CONTRACT.md；保留本地文件，不清理，不push。

验证沿用本批12边界、真实默认重复构建、失败保护与最终OFF/ON构建；提交前已核源码指纹，无源码新改动，不重复无关测试。实际ARM/安装仍待验。精确文件范围见git-inventory.json；提交结果在本记录追加，主库最终号从本文件git log查询。

GP已提交：`6e37572a92f76434b6ef6e21b580dba85d26f883`，工作树干净；三个提交文件与source-identity.json最终测试指纹一致。主库将记录此gitlink；未push。

提交前复核：精确38项（31完整文件、6份文档本轮段落及GP指针），约369KB；暂存版本的方案/报告/必要证据文件链接可达，六份文档Git基线尾部逐字节保持，无关工作树文件哈希未变。代码/脚本/文档格式检查通过；原始日志和patch中工具空白按原样保留，不改写证据。主库最终提交号通过 `git log -1 --format=%H -- runs/extra-task-9/20261116/gp-packaging-layout-01/git-commit-record.md` 查询。
