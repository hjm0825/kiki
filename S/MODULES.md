# TAD SIM 算法模块包与主车配置

算法作者在 Ubuntu 22.04 amd64、ROS 2 Humble 构建环境运行 `./S/pack.sh 算法/P1`。同一命令适用于 P2、C1、C2。每次从该版本独立源码构建，输出单个 `S/packages/module-bundles/<注册名>.tadmod`。亦可将已经独立构建的安装前缀与对应源码交给打包器，例如：

```bash
python3 S/tools/tad_sim/module_package.py pack 算法/P1 /path/to/P1/install /path/to/output
```

在「主车算法管理」选择文件夹，或打开「发行版模块包」。选择已校验的文件导入，按规划或控制分类查看版本、默认参数与差异。「设为默认」只影响以后新增的主车和主动恢复默认的配置。安装脚本通过同一导入器预装模块，例如 `./S/import.sh /path/to/C1_Control.tadmod`。

打开已保存的 T100 场景，进入「主车配置」的「算法配置」，分别选择规划和控制版本。参数窗口内的「确定」交回草稿，「取消」放弃本次修改。右下角「保存」才写入当前场景主车。「恢复默认」同时恢复当前车的规划和控制，核对后再保存。缺包时请重新导入原包。选择保存在 S 状态目录的 ego-config.sqlite，备份时连同原生场景库一起保留。

## 版本和注册身份

S 用算法版本选择模块，用原生注册名定位独立的安装目录。已保存的场景应同时固定两者和源码、构建、参数、协议的完整 SHA-256。新版本使用新的注册名，原有目录不覆盖。重复导入相同内容可以复用，同名异构建或同版本绑定到另一个注册名会被拒绝。

| 完整版本 | 注册名 | 旧清单 version | 启动包 |
|---|---|---|---|
| P1.0.0 | P1_Planning | 1 | p1_planning |
| C1.0.0 | C1_Control | 1 | c1_control |

这两条映射只适用于[冻结清单](tools/tad_sim/frozen_modules.json)中的确切记录。校验交付时还要核对 .tadmod 文件摘要及本机实际安装树。旧 P2_Planning 和 C2_Control 测试包仍可由旧流程识别，不为它们推断完整版本。旧模块和历史录制的注册名、参数及清单保持原样。

新版本在源码与安装目录的 release.json 中同时声明 `algorithm_version`，格式为 P 或 C 加三段十进制数字，不带多余前导零。启动包 package.xml 的 version 和数字部分一致。例如新注册名 C32_Control 可声明 C3.2.0，启动包 c32_control 的版本为 3.2.0。打包器据此选择 v2，清单使用完整版本。缺少显式声明时只生成兼容旧流程的 v1。场景选择完整版本时遇到缺包、歧义或协议不兼容会报错。

## 参数来源与选择

冻结版本按安装包中启动文件的加载顺序读取 YAML。T100 的车身参数取自车型库，任务编号、代次、日志与地图路径在发车时提供。C1 的基础前视距离在代码中为 1.00 m，交付配置为 0.50 m。场景参数独立保存，切换版本时仅在主动选择继承后复制兼容项。旧命名组合沿用原交付值，不套用之后编辑的版本默认值。

显式版本可在 release.json 的 `parameters` 内按 `节点名/参数原名` 声明有效启动值和规则。下例表示正数且下次发车生效。

```json
{
  "parameters": {
    "c32_control/lookahead_base": {
      "value": 0.5,
      "rule": {
        "label": "基础前视距离",
        "meaning": "零速前视距离，不能超过最大前视距离",
        "unit": "m",
        "limits": {"gt": 0},
        "effect": "next_start"
      }
    }
  }
}
```

声明应包括全部有效算法参数。数值上下界可用 gt、ge、lt、le。生效条件可选 next_start、immediate、conditional，最后一种还需 condition。声明本身不能代替运行回执。没有可调规则的参数只读。未提供有效参数表的非冻结版本可导入，不能据此推断可执行的场景参数。

## 文件格式

一个包是 ZIP 文件。根目录下有 UTF-8 `package.json`，以及 `install/` 中可迁移的 ROS 合并安装前缀。文件表只接受普通文件；可执行权限随载荷保存。清单字段如下。

| 字段 | 含义 |
|---|---|
| format | `tadsim-module/v1` 旧版本，`tadsim-module/v2` 显式完整版本 |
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
