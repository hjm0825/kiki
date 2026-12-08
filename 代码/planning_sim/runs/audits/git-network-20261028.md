# Git HTTPS 连接诊断（2026-10-28，Asia/Shanghai）

范围：只读诊断用户报告的 git push “Couldn’t connect to server”。未修改 Git/系统网络配置，未发送凭据，未推送。用户确认资料库根仍为契约记录位置；本次不依赖归档数据。

版本：工作区 planning_sim-A，分支 fearture，HEAD 774c3c3；初始 git status --short --branch 无未提交条目，相对本地 origin/fearture 领先 2（未联网刷新，非远端现状证明）。code_staging 的两个目录、README 和空 COLCON_IGNORE 存在。

## 观测与复现

- git remote -v：origin 使用 https://gitlabs.leador.com.cn/imd/robot/corefunction/planning/planning_sim.git。
- git config --show-origin --get-regexp 对 HTTP/HTTPS/remote proxy 及 sslVerify 的定向检查无匹配；本执行环境没有 HTTP_PROXY/HTTPS_PROXY/ALL_PROXY/NO_PROXY（含小写）。不等于用户其他终端环境相同。
- 受限沙箱内 getent/curl 域名解析失败；此结果不用于宿主网络归因。
- 沙箱外 getent ahosts gitlabs.leador.com.cn 返回 198.18.0.42；不经显式代理的 HTTP/HTTPS curl 均退出 7，HTTP 状态 000。
- resolvectl status：eno1 DNS 为 192.168.24.253、192.168.11.11；LightningX_Tun DNS 为 172.19.0.2，DNS Domain 为 ~.。
- resolvectl query --interface=eno1 gitlabs.leador.com.cn 返回 192.168.100.20。
- ip route get 198.18.0.42 及 ip route get 192.168.100.20 均显示 via 172.19.0.2 dev LightningX_Tun table 2022。
- ip -brief link show LightningX_Tun 显示 UP/LOWER_UP；ps 定向查询发现 .lightningx 进程 PID 843。
- curl -q --noproxy '*' --resolve gitlabs.leador.com.cn:443:192.168.100.20 --connect-timeout 5 --max-time 10 探测 HTTPS 根路径和仓库 /info/refs?service=git-receive-pack，均退出 7；追加 --interface eno1 仍失败。没有获得 HTTP 响应，不声称服务器或 Git 权限正常。
- 用户确认浏览器打开的是 HTTPS；未读取浏览器连接信息，浏览器缓存、独立代理/解析及所在环境差异仍待区分。

## 结论与下一步

已证实本执行环境仍存在 LightningX 的 DNS 与路由接管；“关闭 VPN”并未在该环境表现为隧道退出。其与连接失败高度相关，但尚未完成退出 VPN 后的对照，不将残留状态直接等同已排除其他原因的根因。

建议用户在 LightningX 中停用 TUN/虚拟网卡并完全退出，再复查 getent、ip route get 和 HTTPS 连通性；如仍异常，再查公司网络路由/服务状态。涉及系统配置，未擅自执行清 DNS、删除路由、杀进程等操作。

状态：诊断完成，网络恢复及真实 push 待验证；未构建或运行仿真。仅生成本轻量报告，长期保留诊断依据；无新增原始大日志。

## 用户询问网络重置后的复查（同日）

只读复查：NetworkManager 与 systemd-resolved active，systemd-networkd inactive；活动连接为“有线连接 1”(eno1) 与 LightningX_Tun。主路由表公司默认网关为 192.168.24.1、eno1，标记 proto dhcp；表 2022 默认路由仍为 172.19.0.2 / LightningX_Tun，策略规则优先级 9000–9010 仍存在，VPN DNS ~. 仍存在。未执行任何网络重置。

建议恢复范围：退出 LightningX 并关闭其自动连接/启动，保存工作且停止需保留的运行后由用户本机重启，以重建运行态网络；保留已有公司网络连接配置。重启不能保证消除由启动服务重新添加的规则，也不等同删除所有持久配置。下一步核验域名解析、公司目标路由及 HTTPS，再由用户重试 push。尚未验证恢复效果。

## 用户返回解析与选路结果后的续查（同日）

用户终端提供的原始输出：

```text
192.168.100.20  STREAM gitlabs.leador.com.cn
192.168.100.20  DGRAM
192.168.100.20  RAW
192.168.100.20 via 192.168.24.1 dev eno1 src 192.168.24.161 uid 1000
    cache
curl: (7) Couldn't connect to server
HTTP=000
```

当前证据更新：用户终端域名已解析到此前公司 DNS 返回的内网地址，目标选路已显示公司网关/eno1，不能继续把此前 LightningX 的 DNS/选路观测当作当前状态。选路结果不证明端到端可达，也不证明全部隧道规则已清除。HTTPS 仍未建立连接、未获得 HTTP 响应；尚无证据将故障归于证书、Git 凭据或仓库权限。

助手执行通道补测（沙箱外、无凭据、无配置修改）：Python IPv4 TCP connect 到 192.168.100.20 的 443、80 端口，分别设置 5 秒超时，均立即返回 `OSError errno=14 [Errno 14] Bad address`。随后独立 curl 命令复核：

```bash
curl -q --noproxy '*' --resolve gitlabs.leador.com.cn:443:192.168.100.20 --connect-timeout 5 --max-time 10 -v -o /dev/null https://gitlabs.leador.com.cn/
```

```text
* Added gitlabs.leador.com.cn:443:192.168.100.20 to DNS cache
* Hostname gitlabs.leador.com.cn was found in DNS cache
*   Trying 192.168.100.20:443...
* Immediate connect fail for 192.168.100.20: 错误的地址
* Closing connection 0
curl: (7) Couldn't connect to server
```

该执行通道未得到可判定为远端拒绝或网络超时的结果；不能把此异常外推成用户终端或服务器故障。下一步请用户在原终端运行同一详细 curl 探测，取得 `Trying` 后的具体失败原因，区分执行环境差异、连接拒绝和超时后再缩小问题面。暂不建议继续网络重置、修改 DNS、关闭证书校验或更换 Git 凭据。

本轮仅追加诊断记录；HEAD 仍为 774c3c3，分支 fearture，既有未跟踪文件为本报告。已核对待整合区两个目录及空 COLCON_IGNORE；未改源码、系统配置、资料库或执行 push。构建/仿真与此网络诊断无关，未执行；网络恢复仍待验证。

## 用户确认相同 EFAULT 后的系统调用定位（同日）

用户在原终端使用上述详细 curl 命令，同样返回 `Immediate connect fail for 192.168.100.20: 错误的地址`，退出 7。用户进一步明确：测试时 LightningX 已退出，之后重新开启。因此助手本轮读取到的 LightningX_Tun UP、策略表 2022、目标经 172.19.0.2 的状态属于重新开启后，不能用来否定用户退出时的公司网关路由，也不能直接解释退出时失败。

只读补查及短时验证：

- `/usr/bin/curl` 7.81.0；`dpkg -V curl libcurl4` 退出 0、无差异输出，仅覆盖包管理器可核验项目，不证明整个运行环境正常。
- `strace -f -e trace=socket,connect,getsockopt -s 100` 跟踪无凭据 curl，得到：`connect(5, {sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("192.168.100.20")}, 16) = -1 EFAULT`。socket 创建成功，失败发生在 connect 系统调用。
- Python 进程临时绑定 127.0.0.1 随机端口、listen/connect/accept 自测成功，全部套接字随后关闭；没有持久监听服务。因此并非所测 TCP 连接一概失败。
- 补测 Python 进程 `NoNewPrivs: 0`、`Seccomp: 0`、`Seccomp_filters: 0`；仅代表该次沙箱外进程。环境存在 LD_LIBRARY_PATH，未输出其值；没有 LD_PRELOAD/LD_AUDIT，`/etc/ld.so.preload` 不存在。
- 使用 `env -u LD_LIBRARY_PATH -u LD_PRELOAD -u LD_AUDIT` 启动 `/usr/bin/curl`，添加 `--interface eno1` 并保留固定目标、5 秒连接/10 秒总超时，strace 仍返回同一 EFAULT；排除这几个环境变量是该补测失败的必要条件，不声称接口绑定完整排除了策略路由。
- `/proc/modules` 与 `/sys/module/LSDEfs` 显示 LSDEfs 已加载，taint 为 OE；存在 LMonitor、LMonitorFileOP、LWMHelper、Lrdlv3 进程。`/etc/systemd/system/startLSDEfsSvr.service` 的 Description 为 LMonitor、ExecStart 为 `/usr/local/.OCular/LMonitor`；可读的 Lrdlv3 可执行路径为 `/usr/local/.OCular/Lrdlv3`。只据此登记第三方组件线索，不认定厂商、产品功能或故障责任。
- `modinfo LSDEfs` 未找到模块元数据，不能据此否认模块已加载。`journalctl -k -b --no-pager -n 15 --grep='LSDEfs|EFAULT|LMonitor|OCular'` 无匹配项，不代表所有产品日志无异常。

解释依据：Linux man-pages 的 [connect(2)](https://www.man7.org/linux/man-pages/man2/connect.2.html) 将 EFAULT 定义为套接字地址结构位于进程用户地址空间之外；它不同于远端拒绝 ECONNREFUSED 和超时 ETIMEDOUT。这里“错误的地址”不应解读成 GitLab IP 写错。strace 能解码传入的 IPv4 地址，且此前 Python 与 curl 都失败，优先调查本机系统调用处理/第三方内核组件或兼容问题；这属于待验证推断，尚未证明 LSDEfs 导致失败，也未通过抓包证明是否发送过 SYN。

下一步：由有权限的本机/公司终端维护人员核对上述组件的来源、版本、网络策略与兼容性日志，并在批准的维护窗口做可恢复对照；不自行停用、卸载或卸载内核模块，不以关闭证书校验、改凭据或重置网络替代归因。仍需独立验证 GitLab 服务可达性和真实 push。仅追加本报告，保留前序失败及状态时序；无源码、系统或安全软件配置修改。
