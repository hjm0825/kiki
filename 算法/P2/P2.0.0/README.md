# P2.0.0 开发与核验

本目录与仓库根部 `P2/` 内的 G3 分开。候选保存在仓库外的独立目录。P1 与 C1 安装包只读。只允许本地新 S 仿真，不连接实车。原始位置、补充专项与工程诊断分开统计。

## 独立核心

在本目录运行下列命令。CMake 默认关闭仿真适配，核心不需要 ROS。独立检查在 Linux 的隔离环境构建、测试和安装，移走安装目录后逐个编译公共头并执行外部消费端。

```bash
cmake -S . -B "$HOME/p2-dev-build" -DCMAKE_BUILD_TYPE=Release -DP2_BUILD_SIMULATION=OFF
cmake --build "$HOME/p2-dev-build" --parallel 2
ctest --test-dir "$HOME/p2-dev-build" --output-on-failure
python3 -B tests/portable/test_portable.py --output "$HOME/p2-dev-portable"
```

复核时以独立保管的 Linux `result.json` 摘要作为 `--linux-sha256` 参数。运行 `python3 -B tests/portable/review_native.py --linux 结果目录 --linux-sha256 已登记摘要`。缺少 Windows 时退出码 2。对照原生 Windows 时加 `--windows 完整结果目录`。Windows 在独立工作目录下使用同源工程、解压后的 Linux `reference.zip` 和 x64 Native Tools 命令行，运行 `tests\portable\test_windows.cmd 新结果目录 Linux参考目录`。不得将交叉编译或仅有移植包计成 Windows 验证。

## 真实闭环

在仓库根目录核对 `python3 -B 算法/P2/P2.0.0/tools/scope.py` 和 OpenSpec 实施变更。如下命令只创建新候选，不派发场景。构建记录会列出候选绝对路径和规划程序摘要。

```bash
export P2_PROJECT="$PWD"
export P2_SRC="$PWD/算法/P2/P2.0.0"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$P2_SRC/adapters/simulation:$P2_SRC/tools:$P2_SRC:$PWD:$PWD/S/maps:$PWD/S:$PWD/S/tools/tad_sim"
S/venv/bin/python -B -m p2_product.candidate
```

正式采集前核对候选、C1.0.0、原位置及种子、空闲主机和本地隔离。用 `算法/P2/P2.0.0/simulate.sh --build 候选目录 --acceptance --slots 位置号列表` 单实例执行。禁止同时运行仿真、构建、测试、桌面复核、批外分析或其他资源密集操作。工具为每批创建独立状态目录。补充条件仅通过 `--supplement 已登记名称` 单列成批。非正式运行使用 `--development-control 独立接口目录`，不带 `--acceptance`。采集中不改代码、不复写记录。

完成后在同源环境运行 `S/venv/bin/python -B -m p2_product.assessment 批次目录 --bind-report`。正式报告只允许首次写入。用 `./S/p2-product.sh 批次目录` 进入原生报告或播放列表。工程批次使用 `--diagnose` 只读复算。回放与可用交互见 [S 平台说明](../../../S/tools/tad_sim/product/README.md)。未执行、不支持或不完整录制不能生成替代回放。具体结果见 [实施记录](../../../openspec/changes/implement-p2-product/evidence/development.md)。
