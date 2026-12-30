# P2 独立核心原生核验

本目录验证 C++17 核心、公共头与移位安装后的外部消费。固定探针使用注入回执。脚本自测、MinGW 交叉产物均不构成 Windows 原生执行、真实 C1 响应或仿真验收证据。

## 使用顺序

Linux 从项目根目录运行。输出目录须在 P2 外且尚不存在。需要 CMake 3.22+、GCC、Python 3.10+ 和 bubblewrap。

```bash
python3 -B P2/tests/portable/test_portable.py --output /tmp/P2LinuxNew
```

Windows 使用相同字节的源码与测试文件，用本目录的新版驱动。另将 Linux 原生 reference.zip 中的三个文件解压至独立目录。用未安装 ROS 的干净 x64 Windows，安装 Visual Studio x64 MSVC、英文工具输出组件、Windows SDK、CMake 3.22+ 和 x64 Python 3.10+。从 x64 Native Tools 命令行运行，目标目录必须不存在。

```bat
P2\tests\portable\test_windows.cmd C:\P2NativeCheck C:\P2Reference
```

仅允许已执行的 Linux 原生参考。新参考须同驱动、同输入，并有隔离、移位、CTest 与依赖记录。旧 B 参考也随 E 包提供，仅当 result.json、sources.json、vector.log 三项 SHA-256 与脚本内 B_REFERENCE 全部一致且当前 46 项输入相同时接受。旧 E 包中的驱动未升级。复核旧参考时只使用其 reference 子目录，保留原包。Linux 对 Linux 仅计重复性。交叉构建不运行 Windows 程序。

## 证据边界

- 留存 Windows 系统版本、干净镜像或软件清单及独立的未安装 ROS 说明、源码提交或候选编号、工具链版本和输出目录。驱动检查环境变量、PATH、常见安装前缀、实际编译头和链接导入。未检出只涵盖这些范围，不证明整机没有其他安装。
- 核对 windows-environment.json 中 AMD64、MSVC 和 SDK 的路径、版本与摘要。确认 result.json 中 target 为 windows-native、executed 为 true、comparison_kind 为 native-windows-vs-linux，参考摘要与独立保存的 Linux 材料相符。摘要仅证明内容一致，不能独自证明执行环境或来源。
- 核对 10 个核心用例与 relocated_pipeline 的 CTest 日志和 native.xml，保留编译命令、安装记录、移位后消费记录、11 个程序的 PE 与导入信息。31 个编译单元按编译数据库用同一 cl 追加 /Zs /showIncludes 独立复核，保留两套 headers.json 与原始日志。缺少英文包含记录时中止核验。
- 核对 vector.log 的 31 项离散值逐项一致、3603 项物理量绝对差不超过 1e-8。检查 evidence_sha256 和对照结论。该容差仅用于离线探针。
- 在本目录运行 `python3 -B -m unittest -v test_portable_evidence`，只检验拒绝分支和证据规则。新版驱动仍需 Windows 真机验证。

## 从 P5 核对 G1 证据

[只读复核器](review_native.py)校验完整的本机 G1 目录，不执行回传的二进制或命令。以本次原生包中随附的 Linux 参考为准。以下命令在项目根目录运行。仅传入 Linux 会明确返回 2 并列出 Windows 缺证。

```bash
B=/home/leador/p2-sim-build.YIAPfc/portable
python3 -B P2/tests/portable/review_native.py --linux "$B/G1-linux"
```

收到 Windows 原生完整结果后，在上述命令末尾加 `--windows /实际输出目录`。完整目录须包含编译与安装实物、依赖和测试日志以及向量，不能只带回三文件参考包。返回 1 表示无效、缺项或不一致。返回 0 只代表两套材料一致，还须核对真实原生环境和系统无 ROS 证明。此核验器专用于已冻结 G1，其他候选另核对输入与参考。
