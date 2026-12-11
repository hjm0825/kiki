# TAD SIM 算法模块包 v1

算法作者在 Ubuntu 22.04 amd64、ROS 2 Humble 构建环境运行 `./S/pack.sh 算法/P1`。同一命令适用于 P2、C1、C2。每次从该版本独立源码构建，输出单个 `S/packages/module-bundles/<注册名>.tadmod`。亦可将已经独立构建的安装前缀与对应源码交给打包器，例如：

```bash
python3 S/tools/tad_sim/module_package.py pack 算法/P1 /path/to/P1/install /path/to/output
```

使用者在「主车算法管理」选择文件夹，或打开「发行版模块包」。候选列表仅显示已校验的本地文件。点击导入后，可将一块规划和一块控制拖入对应槽位，填写模组名称，保存并「应用到 T100」。也可以点击模块块选择，点击槽位清空。安装脚本通过同一导入器预装模块，例如 `./S/import.sh /path/to/C1_Control.tadmod`。

## 文件格式

一个包是 ZIP 文件。根目录下有 UTF-8 `package.json`，以及 `install/` 中可迁移的 ROS 合并安装前缀。文件表只接受普通文件；可执行权限随载荷保存。清单字段如下。

| 字段 | 含义 |
|---|---|
| format | `tadsim-module/v1` |
| id、version、role | 注册名、算法版本字符串、角色。当前桌面支持 planning 和 control |
| inputs、outputs | 接口数组，每项包含 name、interface；接口版本包含在 interface 中 |
| platform、requires | 目标平台及所需运行环境。本版为 ubuntu-22.04-amd64、ros-humble 与 t100-ros-v1 |
| entry | install 前缀内的相对启动路径 |
| source_sha256、build_sha256 | 源码和安装树的 SHA-256 指纹；按相对路径排序，对每个文件依次累计 UTF-8 路径、零字节、文件 SHA-256 十六进制和换行。忽略 Python 字节码 |
| protocol_sha256、parameter_sha256 | ROS 接口文件与生效参数摘要，可用现有发布校验器独立重算 |

完整的可运行清单示例可从任一发行包读取：

```bash
unzip -p S/packages/module-bundles/P1_Planning.tadmod package.json | python3 -m json.tool
```

扩展感知或定位时可使用相同结构，例如 `"role":"perception","inputs":[{"name":"lidar","interface":"points-v1"}],"outputs":[{"name":"objects","interface":"objects-v1"}]`，或 `"role":"localization","inputs":[{"name":"imu","interface":"imu-v1"}],"outputs":[{"name":"pose","interface":"pose-v1"}]`。增加运行角色时还需提供桌面执行适配及相应的接口与依赖校验。当前 P/C 组合固定一块规划与一块控制。

发布时从实际运行版本构建，保留源码摘要。已绑定的注册名不允许被其他内容覆盖，改变构建时请使用新版本号。导入阶段校验完整载荷和入口，导入相同内容可重复执行。
