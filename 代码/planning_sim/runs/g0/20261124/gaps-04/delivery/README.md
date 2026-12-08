# 打包、发布与旧复制入口

固定生产脚本逐条件检查 62 项，62 项符合登记预期。环境查询和失败的替换动作采用受控输入，构建安装树由夹具提供。此前两个真实模式的原生构建仍单列。ELF、发布文件、源码 tar、DEB、进程退出码和私有 ROS 目录内的复制均实际读取。

| 原判断 | 实际结果 | 原始回执 |
|---|---|---|
| D-16 | 固定工具收到缺失 setup 和不支持架构的平台查询回执，分别在构建前拒绝。非 Humble 由前批验证。 | [1](trial-05/observed.jsonl#L1)、[2](trial-05/observed.jsonl#L2) |
| D-18 | 九个继承变量均清除。实际执行构建 shell，核对显式及系统两种环境的前缀和两个包的参数。 | [3](trial-05/observed.jsonl#L3)、[4](trial-05/observed.jsonl#L4)、[5](trial-05/observed.jsonl#L5)、[32](trial-05/observed.jsonl#L32)、[33](trial-05/observed.jsonl#L33)、[34](trial-05/observed.jsonl#L34) |
| D-21 | 输入 DEB 由真实工具解包，六种安装配置后缀被改写，两个其他后缀及无旧前缀样本符合预期。 | [8](trial-05/observed.jsonl#L8)、[10](trial-05/observed.jsonl#L10)、[12](trial-05/observed.jsonl#L12)、[14](trial-05/observed.jsonl#L14)、[16](trial-05/observed.jsonl#L16)、[18](trial-05/observed.jsonl#L18)、[20](trial-05/observed.jsonl#L20)、[22](trial-05/observed.jsonl#L22)、[24](trial-05/observed.jsonl#L24) |
| D-22 | 向系统查询接口提供缺失、多归属、唯一归属三种回执，核对真实工具的拒绝及 ON 模式回执。 | [30](trial-05/observed.jsonl#L30)、[31](trial-05/observed.jsonl#L31)、[36](trial-05/observed.jsonl#L36) |
| D-24 | 相同内容合并成功，字节冲突和四种维护脚本分别触发拒绝。 | [6](trial-05/observed.jsonl#L6)、[37](trial-05/observed.jsonl#L37)、[47](trial-05/observed.jsonl#L47)、[48](trial-05/observed.jsonl#L48)、[49](trial-05/observed.jsonl#L49)、[50](trial-05/observed.jsonl#L50) |
| D-25 | 实读 payload 中的八个样本，缺索引、多索引分别拒绝。 | [9](trial-05/observed.jsonl#L9)、[11](trial-05/observed.jsonl#L11)、[13](trial-05/observed.jsonl#L13)、[15](trial-05/observed.jsonl#L15)、[17](trial-05/observed.jsonl#L17)、[19](trial-05/observed.jsonl#L19)、[21](trial-05/observed.jsonl#L21)、[23](trial-05/observed.jsonl#L23)、[38](trial-05/observed.jsonl#L38)、[39](trial-05/observed.jsonl#L39) |
| D-26 | 真实 ELF、readelf 和链接库夹具覆盖错误架构、输出根 RPATH、缺库、GP 与显式依赖提供者先后。系统解析和非 ELF 来自固定原包。 | [40](trial-05/observed.jsonl#L40)、[41](trial-05/observed.jsonl#L41)、[42](trial-05/observed.jsonl#L42)、[44](trial-05/observed.jsonl#L44)、[46](trial-05/observed.jsonl#L46) |
| D-28 | 四种过滤目录与正对照同时核对源码包实际成员和回执指纹。 | [25](trial-05/observed.jsonl#L25)、[26](trial-05/observed.jsonl#L26)、[27](trial-05/observed.jsonl#L27)、[28](trial-05/observed.jsonl#L28)、[29](trial-05/observed.jsonl#L29) |
| D-29 | 三个替换点各注入一次受控 I/O 异常，分别读取磁盘上三件制品，观测旧旧旧、新旧旧、新新旧。 | [52](trial-05/observed.jsonl#L52)、[54](trial-05/observed.jsonl#L54)、[56](trial-05/observed.jsonl#L56) |
| D-30 | 自有 CLI 子进程收到 SIGINT 后 stderr 包含实际错误前缀，退出 1。 | [59](trial-05/observed.jsonl#L59) |
| D-38 | 在私有挂载下实际运行原脚本，0/1/2 个 ROS 目录分别拒绝、复制成功、拒绝。 | [60](trial-05/observed.jsonl#L60)、[61](trial-05/observed.jsonl#L61)、[62](trial-05/observed.jsonl#L62) |

最初两次调用在沙盒内复制固定源码时中止。第一次获准运行的私有挂载未提供可写设备 /dev/null，两个旧脚本判断与预期不符。保留当轮数据，在自有命名空间正常挂载设备后重跑全组。参见[原差异](trial-03/summary.json)、[定版实测](trial-04/summary.json)、[62 项定版](trial-05/summary.json)和[完整运行日志](trial-05.log)。

在工程根执行以下命令，新输出目录须尚未存在。依赖本机 Humble、gcc、dpkg-deb、bubblewrap 及 coverage.py，打包器使用临时目录。

`python3 -B runs/g0/20261124/gaps-04/delivery/replay.py /tmp/g0-delivery-repeat-01`

新增三个断言实际检查第二把锁在打开时报错、第一把锁随即可以重新获取，以及具名管道未进入 payload。两份 Python 文件计数为打包脚本 256/256 个可执行语句、167/167 个分支，启动描述 9/9 个可执行语句。[三项断言及整组回执](trial-05/observed.jsonl) · [固定脚本覆盖率](trial-05/coverage.json)
