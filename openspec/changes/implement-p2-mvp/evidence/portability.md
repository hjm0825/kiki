# P2 核心可移植性复核 · 2026-12-27

本机 ThinkStation P5，Ubuntu 22.04 x86-64。按[设计 3.3](../../design-p2-planning/design.md#portable)核对独立 C++17 库。Linux 原生证据支持任务 1.3。Windows 原生任务 1.4 仍缺实际执行和跨平台比对，双平台门槛保持未通过。

| 核验 | 本次结果 |
|---|---|
| Linux 原生，GCC 11.4.0、CMake 3.22.1、Release | 10/10 核心测试，1/1 外部消费测试，10 个公开头文件逐个独立编译，31 个编译单元全部有依赖记录 |
| Windows x64 交叉构建，MinGW GCC 10-posix 20220113 | 同一清单和同名目标，10 个测试与 1 个外部消费者均生成 PE x86-64。已检查链接和导入表，未执行 |
| Windows x64 原生 | P5 未发现原生 Windows 或 MSVC 运行环境，原生构建、CTest、移动安装、独立消费和输出核对均待执行。原生入口也未在 Windows 验证 |

## 证据与判据

- [验证入口](../../../../P2/tests/portable/test_portable.py)以单独的 `bwrap` 环境构建。仅挂载编译及审计工具、系统头和库、核心源码快照与本次输出。无网络、主机工作区、`/opt/ros`、`/usr/local`、旧包或适配器目录。关闭 `P2_BUILD_SIMULATION`。
- 首次安装后物理改名。消费环境不挂载原源码、原构建目录及原安装路径。[独立 CMake](../../../../P2/tests/portable/test_consumer.cmake)只从移动后的前缀查找 P2 2.0.0 配置，按安装头分别生成独立翻译单元，并链接 `P2::pipeline`。2.0.0 是工程目标版本，本次仅为内部候选。
- CTest 同组 ID 为 contracts、mission、navigation、operation、map、gp、ld、lp、validator、pipeline，独立消费 ID 为 relocated_pipeline。核对编译命令、依赖文件、安装头、导出目标和所有测试程序的运行依赖。Linux ELF 直接依赖为 libc、libm、libgcc_s、libstdc++，`ldd` 无缺项。PE 直接导入 KERNEL32.dll、msvcrt.dll、libgcc_s_seh-1.dll、libstdc++-6.dll，按随工具链提供的 DLL 递归检查另有 libwinpthread-1.dll。未发现 ROS、旧规划消息包或 SDK 依赖。
- [固定探针](../../../../P2/tests/portable/test_probe.cpp)交错执行直行与绕行，核对身份、版本、有效期、行为、轨迹、暂停、错车回执、矛盾到达和无设备能力拒绝。仅测试注入回执，无实际 C1 执行或车辆响应。无随机输入。31 项离散值逐项相同，3,603 项米、弧度及米每秒数值按探针预设绝对容差 `1e-8` 检查，Linux 两次原生输出最大差值 0。此容差只用于离线数值复核，安全语义与停稳门槛原样保留。
- 私有 MinGW 使用 7 个 Ubuntu Jammy 包，按本机 APT 清单逐一核对长度与 SHA-256 后解包，未进行系统安装。中间 `mingw05` 因 LD、LP 六个输入文件变化被判不可比。最终两个目录均重新独立构建，46 个输入逐一核对一致。仅使用下列终版证据。

## P5 本地证据

根目录为 `/home/leador/p2-sim-build.YIAPfc/portable/`。两套结果分别在 `linux-final/` 与 `mingw-final/`。各自的 `result.json` 含工具链、执行标记、程序摘要和依赖，`sources.json`、`commands.json` 与各步骤日志保留复核信息。Linux 的 `build-ctest.log`、`consumer-ctest.log`、`vector.log` 和 `vector-repeat.log` 为原生证据。根目录的 `toolchain-inputs.json` 与 `manifest.apt` 保留交叉工具清单。

| 内容 | SHA-256 |
|---|---|
| 两端 sources.json | `c4dc059b0fb6ff289c5eea699030b16ed31b4f5f38ad8674ec400bde399e2f19` |
| Linux vector.log | `b09ab311b58267b7fad61ce4a40206f61b3d3ccc51db66af42851270d8cf9132` |
| Linux reference.zip | `dcdd3aa2156024216b3172d76366dcb1b089d46b12b8429ac8f9cc6cd8765026` |

## 可复核入口

从仓库根运行，输出目录必须尚不存在。下列命令复用已解包的私有工具链。

```bash
B=/home/leador/p2-sim-build.YIAPfc/portable
/usr/bin/python3 -B P2/tests/portable/test_portable.py --output "$B/check-linux"
/usr/bin/python3 -B P2/tests/portable/test_portable.py --output "$B/check-cross" \
  --mingw "$B/mingw" --reference "$B/check-linux"
```

Windows 原生复核需干净、未安装 ROS 的 x64 系统，同一份源码字节和测试输入，CMake 3.22+、Python 3.10+、MSVC 及 Windows SDK。将 Linux 终版 `reference.zip` 的三个文件解压至 `C:\P2Reference`。从 Visual Studio x64 Native Tools 命令行在仓库根执行[快速入口](../../../../P2/tests/portable/test_windows.cmd)。

```bat
P2\tests\portable\test_windows.cmd C:\P2NativeCheck C:\P2Reference
```

成功后仍须保留原生系统环境说明，核查 `result.json` 中的 `windows-native`、`executed=true`、测试清单、两份 CTest 日志及完整数值比对。缺少、变更或冲突的参考记录不得推定通过。本项不计入仿真 36 次或性能证据。

## B 候选复核 · 2026-12-27

上文 A 的结果和已知缺口保留。B 使用独立新目录 `/home/leador/p2-sim-build.YIAPfc/portable/linux-B/` 和 `mingw-B/`，复用相同隔离环境、编译器和私有工具链。两端 46 项输入逐一同源核验，核心部分另与 `/home/leador/p2-sim-build.YIAPfc/B/source/` 对照一致。

- Linux Release 原生 CTest 为 10/10，移位安装后的独立消费为 1/1，10 个公开头文件和 31 个编译单元均检查。两轮固定探针的 3,634 项输出完全一致，最大差值 0。依赖检查与上文一致。
- MinGW 为同一清单交叉构建 11 个 PE x86-64 程序，依赖和链接检查通过，`executed=false`。仍无 Windows 原生执行证据，任务 1.4 保持待验，未计入闭环或性能样本。复核 B 时应使用本轮 Linux 参考压缩包。

| B 本地材料 | SHA-256 |
|---|---|
| 两端 sources.json | `90378aad9bb5a5a18b68baec50af919d9df93f902ac418b457788ea2c5a02559` |
| linux-B/vector.log | `b09ab311b58267b7fad61ce4a40206f61b3d3ccc51db66af42851270d8cf9132` |
| linux-B/reference.zip | `9194337195b0bae29745b8a3865599889b43ff6d26b83f7fab67469c61737f8b` |
| linux-B/result.json | `da3743b2b7cdbd0bcbfd0ed5f48c348c3ca515e16174b99d2dbc8c9536a21a9f` |
| mingw-B/result.json | `d51a03286add086bf7eed5ea7a2358236d6a64b9ee8c6d3989278aab3fe2f4a4` |

## 候选 E 的本地复核包

E 的纯 C++17 源码、测试及外部消费输入共 46 项，按原始字节与 Linux B 参考清单逐一核对一致。B 到 E 的变化在仿真和 ROS 2 适配层。保留 B 的原生和交叉构建证据，不把它们计为 Windows 原生通过。

已在本机独立构建区创建 `/home/leador/p2-sim-build.YIAPfc/portable/P2-MVP-E-Windows-check.zip`，SHA-256 为 `588ec52a91ddd6764e1a4a334825584a159f769f329b1796cd1fde36e0edbc5f`。包内 53 项，含不依赖 ROS 的同源核心、测试驱动、Windows 入口和 Linux 参考三文件。已核对解包文件及参考向量。无原车数据和仿真运行目录，未上传或发布。包内 README 记录运行方式。

从该包解压到 `portable/E-package/` 后重新运行 Linux 隔离构建、安装、移位、外部消费和向量比对。`portable/E-package-check/result.json` 显示 3,634 项（含 31 项离散结果）与原参考逐项一致，最大差值 0。最终候选 F 只修正 Python 端退出等待计时，纯 C++ 核心与包内 46 项输入不变。此处仍无 Windows 原生结果。

## G1 双平台复核 · 2026-12-28

G1 构建记录有 84 个实现输入，其中 44 个核心输入与 Linux B 及 MinGW B 清单逐项同源，加入外部消费和探针后共 46 项。旧包、旧交叉构建和原始结果原样保留。新版[核验驱动](../../../../P2/tests/portable/README.md)检查实际独立消费、原生系统及工具、编译依赖、JUnit 结果和 Linux 参考，固定输出差异口径。驱动反例 7/7。常用前缀及工具检查仅证明其可见范围，整机无 ROS 环境仍需独立环境证据。

- 本机目录 `/home/leador/p2-sim-build.YIAPfc/portable/` 下 `G1-linux` 以 Ubuntu 与 GCC 在 bubblewrap 中重新构建。10/10 原生 CTest、1/1 移位消费、10 个公开头、31 个编译单元、3,634 项参考对照均通过，最大差值 0。与 B 比对只复用了三份已核对确切指纹的 Linux 参考。
- `P2-MVP-G1-Windows-check.zip` 共 55 项。逐项核对 54 条文件摘要。含同源核心、核验工具、README 和 G1 的 Linux 参考。未上传。解包至 `G1-package`，再从解包目录独立执行同组 Linux 构建、安装、移位及对照，结果 `G1-package-check` 为 10/10、1/1，3,634 项最大差值 0。不能用 Linux 复测或 MinGW 交叉构建代替 Windows 原生测试。
- 原生 Windows 仍未执行。在干净的 Windows x64 MSVC 环境将包解压到短路径，打开 x64 Native Tools 命令行，在解压根目录执行 `P2\tests\portable\test_windows.cmd "%CD%\native-result" "%CD%\reference"`。记录实际工具、环境、安装与移动、JUnit、消费者和逐值对照后才可审查 1.4。

| 原件 | SHA-256 |
|---|---|
| G1-linux/result.json | `16d7d7318645a5787731a6ac6583a9618569f8a495f820c82fb7e5a654329dc4` |
| G1-linux/reference.zip | `59a32c7be92428b690d0322845a8e215a219c49b6de823bfbc918ad33ad5dd52` |
| P2-MVP-G1-Windows-check.zip | `a60e80b88f5ae5dc6cf257130859cab2bdfe6548851b3a5f40a8ac3cc08dba99` |
| G1-package-check/result.json | `e3ca0221d7c76d3c81ff1ae1c7695478b56cc08d794da9ff10209d4d72f6c080` |

## G2 的 Windows 证据边界

G2 确认继续使用 G1 的 84 项实现输入。C++17 核心和原生探针未更改。沿用本页 G1 核验包。复查包内 54 项摘要、46 项核心和消费端源码（44 项属于闭环冻结范围，另 2 项为移位消费测试），均与当前文件一致。Linux 参考与脚本入口不变。工作区额外提供[回传复核器](../../../../P2/tests/portable/review_native.py)，只读核对程序、移位安装、编译命令、工作目录、编译单元、头文件、导入表、JUnit、原始向量和日志摘要。复核器在 P5 执行，不需要把平台或仿真数据传出本机。

- Linux 两份实际目录各 10 项核心测试、1 项外部消费、31 个编译单元、3,634 个对照值，最大差值 0。缺 Windows 时只读入口返回 2。
- [驱动反例](../../../../P2/tests/portable/test_portable_evidence.py) 7 项、[回传核验](../../../../P2/tests/portable/test_review_native.py) 15 项全部通过。Windows 风格路径、短路径、命令错配、跳过用例、缺文件和错误依赖的合成反例只检验规则。没有运行 Windows 的结论。
- 当前指定机器为 Linux P5，无已就绪的本机 Windows 环境。保留任务 1.4、3.8。须核对 Windows 原生执行、无 ROS 的环境凭据及两端结果后才能关闭，不将交叉生成的 PE 或同平台复测登记为 Windows 通过。

## G3 同源与回传复核

- G3 正式采集后逐项核验 G1 本机原包 54 条摘要及 Linux 的三份参考。46 项核心与消费输入均相同，44 项直接在 G3 的 84 个实现输入内，另两项为 `test_consumer.cmake` 和 `test_probe.cpp`。原生驱动和入口一致，工作区的核验说明另附加了回传步骤。未修改原包、原生驱动或已有结果。
- 独立复审发现 P5 回传复核器原先只按 CTest 路径末段取程序，另一输出根的同名程序可能误配。现核对 CMake 包根、CTest 工作目录、单程序命令和详细执行日志，按已知模块路径在本机读取实物。对 Windows 盘符和根目录做完整校验。未执行任何回传命令或程序。
- [回传复核](../../../../P2/tests/portable/test_review_native.py) 19 项和[驱动证据](../../../../P2/tests/portable/test_portable_evidence.py) 7 项全部通过。包含改盘符、换模块、错误工作目录、错执行日志、错误消费根等内存反例。两份 Linux 目录重新核对均为 10/10、1/1、31 个编译单元、3,634 个值最大差 0。仅提供 Linux 时两次均返回缺证码 2。这些材料不产生 Windows 原生结论。
- 建议将同源包解压到如 `C:\P2` 的纯 ASCII 短目录，使用英文 x64 工具输出。在该目录的 x64 Native Tools 命令行执行前述 `test_windows.cmd`。须保留全目录。NMake 实际生成的编译数据库格式和本机包含路径编码仍需在原生环境确认。仅做过静态核对，不能把 Windows 整机无 ROS 或测试执行视为已证实。

### G3 补充诊断

另取同一批 46 份核心与外部消费输入，摘要与 G1 的 Linux 参考相同。在 P5 的独立无 ROS 环境用 GCC 11.4.0 构建 Debug 版本，开启 ASan、UBSan、浮点除零及范围转换检查和 `_GLIBCXX_ASSERTIONS`。覆盖 31 个编译单元。10 项核心 CTest、安装移位后的独立消费 1 项均通过，重新执行探针所得 3,634 个值与冻结 Linux 参考最大差 0。上述测试范围内未报告运行时检查错误。未用该构建替换实际采集程序。

原始目录为 `/home/leador/p2-sim-build.YIAPfc/portable/G3-safety-0a_f41_y/linux/`。37 份日志与测试原件均按清单重验，`supplementary.json` 的 SHA-256 为 `7cba639daee657e22e9c5531e4514d77f37f72c48a5d5a6c77955d8bb8b8675a`。

同一源码的 10 个业务编译单元另用 Cppcheck 2.7 按 unix64 和 win64 数据模型静态检查。两种模型各报告相同的一处 `duplicateAssignExpression`。在[扫掠校验](../../../../P2/core/lp/validator.cpp#L66)中，区间上下界从同一个投影值出发，随后分别取所有车角的最小值和最大值，保证当前位置也包含在区间内。保留原实现及诊断。上级目录 `cppcheck.json` 的 SHA-256 为 `9cb4e5e401aa69cd1651b20816449e5f80e162c9e6a114b7ec822619324ef150`。静态数据模型检查不能证明 Windows 实际可构建或运行。
