# 真实服务的源码覆盖率

在固定 GP 提交 `6e37572a92f76434b6ef6e21b580dba85d26f883` 源码上，使用 GCC/Gcov 11、有效优化级别 `-O0` 和原子计数，分别重新构建带计数的 OFF/ON 正式节点和 planning_fault 库。实际执行器收到的编译命令经过记录中的启动器，在项目自带的 `-O2` 后追加 `-O0 --coverage -fprofile-abs-path -fprofile-update=atomic`。正式产物、工程源码和系统安装沿用原版本。[启动器](compile.sh) · [OFF 源码、构建与指纹](build-off-01/execution.json) · [ON 构建明细](build-on-01/route_planner-build.log)

每个模式保留 10 组计数，合计真实发送 172 笔请求。包含首批 132 笔、故障与边界续测 22 笔、历史与终点规则补测 6 笔，以及诊断检查中的 12 笔；还分别观测 3 种启动状态。每组使用独立私有回环、PID 和 IPC 命名空间。服务运行结束后该组的 8 个生产翻译单元（分别编译的 .cpp）都有真实的 .gcda 文件。首批运行九组，随后补入 history 组，两个模式的最终导出都包括十组。[OFF 历史补测](off-01/history/return.json) · [ON 历史补测](on-01/history/return.json)

| 真实服务运行覆盖的生产 .cpp | OFF | ON |
| --- | ---: | ---: |
| 执行过的可执行源码行 / 可执行行 | 1,966 / 2,689（73.11%） | 2,058 / 2,793（73.68%） |
| 有过执行的 GCC 分支弧 / 全部弧 | 2,809 / 8,522（32.96%） | 3,013 / 9,062（33.25%） |
| 执行过的函数 / 编译计数函数 | 92 / 108（85.19%） | 100 / 114（87.72%） |

范围为 8 个生产 .cpp。每个模式的可执行行按文件与行号去重。分支计数保留 GCC 编译器记录的每条弧，包含异常路径，模板和内联实现也可能影响分母。生产头文件的逐行、逐弧和函数记录另随 canonical.json.gz 保存，便于与库级测试按来源合并。两个模式按各自编译后的分母统计。逐文件未覆盖行、函数、分支可从下列导出检查。[OFF 逐文件与未覆盖行](export-off-02/summary.json) · [ON 逐文件与未覆盖行](export-on-02/summary.json)

## 与原始功能证据的逐笔对照

344 笔输入的请求字段全部一致，旧业务日志故障码也逐笔一致。344 笔响应中，去掉 RoutePath 的响应时间戳后，有 340 笔的 ROS 展开字段与原运行相同。另四笔均为两个有效非起点停车候选的随机选择：原运行得到 C，本轮得到同一候选集中的 A。192 笔的完整响应 CDR 逐字节相同；时间戳和序列化的非字段字节会影响逐字节比较。每笔保留原始 CDR 哈希、原文行号和两次响应。诊断专组复用原 15 条条件的检查，覆盖两个模式的业务返回、旧日志、诊断状态和启动观察，15 条均通过。[请求与响应逐项比较](compare-01/requests.json) · [诊断判据](compare-01/diagnostic-cases.json) · [判据与原版对照](compare-01/diagnostic-comparison.json)

## 原始产物与复跑

每个模式的运行目录按组保留输入、请求与响应、启动参数、日志、写出的 .gcda、客户端退出码和库身份。导出使用 `gcov-tool-11 merge` 合并同一构建产生的计数，再以 `gcov-11 --json-format --branch-probabilities --branch-counts` 逐个读取 8 个对象。原始 JSON 包括依赖；canonical.json.gz 仅抽取固定 GP 源文件和经过 SHA 核对的生产头。canonical 顶层按对象列出 `tu`、`raw`、`raw_sha256` 和 `files`。每个文件保留 GCC 的 functions / lines / branches（包括零计数）。首次普通沙箱在读取安装头时遇到 EACCES；可读性核验后使用新输出目录完成导出。[OFF 原版 gcov JSON](export-off-02/raw/) · [ON 原版 gcov JSON](export-on-02/raw/) · [OFF 生产文件计数](export-off-02/canonical.json.gz) · [ON 生产文件计数](export-on-02/canonical.json.gz) · [OFF 编译计数结构](export-off-02/gcno.tar.gz) · [ON 编译计数结构](export-on-02/gcno.tar.gz)

在 A 工程根执行以下命令，参数使用新目录。驱动使用仓内冻结输入和依赖 DEB，可从空的 /tmp 重建干净的 amd64 制品、测试端、诊断监听器和插桩节点。需要本机 Humble、GCC 11、用于 ROS 的私有命名空间支持，以及项目记录的依赖文件。若已有同提交、同模式和相同依赖的解包回执，可通过 `--off-runtime`、`--on-runtime` 指定。每个服务组上限五分钟，构建及导出在独立目录完成。[重跑程序](replay.py)

```bash
python3 -B runs/g0/20261124/full-02/coverage-service/replay.py /tmp/g0-service-gcov-repeat
```
