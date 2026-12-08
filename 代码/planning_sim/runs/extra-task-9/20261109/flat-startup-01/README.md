# ET9 D4-R02：平地图启动修复

2026-11-09，planning_sim，ET9-FLAT-STARTUP-20261109-01。用户明确批准D4-R02修复与零任务验证；**平地图出生缺陷已修复并经实际ImportMap验证，B01实际LoadScene恢复及停机通过。** 窄道任务未运行，ET9整体未完成。[权威范围与确认](../../../../docs/内环/阶段/E/ET9/接入批次与修改方案.md)。

只改主库adapter启动与批准测试/采集；地图/规划算法与已有场景不改。修改前3文件保存在before/，身份见before-source.json，保护原runtime未提交改动；恢复材料保留至缺陷/争议/回退需求结束后审查，不自动删除或归档。小型脚本/清单/报告随工程，原始会话/请求/事件流及安装构建产物仅引用，不整批git add。15分钟整车预算、零任务、10GiB原始/512MiB观察；平地图核验一次，之后独立恢复B01并实际LoadScene再停机。旧D4失败不覆盖。

2026-11-09离线检查点：4个批准文件已实施；平地图走实际manifest/世界哈希、中心出生及原支撑门，schema2/3和手工入口保留。源码与活动安装各60项通过，adapter单包构建2.39秒；实际导入模块与源文件一致。首次30通过/29夹具初始化错误因test-tmp父目录缺失，补目录后重验，原source-tests.xml/log保留。新增schema2兼容参数例属原批准范围，未放宽断言。[差异](implementation.diff)、[实施复核](implementation-review.json)、[安装身份](installation-review.json)、[命令](commands.json)。

运行前冻结388项文件，活动地图指针为批准可变状态；ImportMap会重建同身份平地包的生成信息，因此原失败包已保存在before-import/，不覆盖旧失败日志。新collector已审查，分别flat-01与recovery-01输出；当前正在零任务平地图验证，尚无运行结论。

## 最终复盘

以上“正在”段落为运行前检查点。实际完成修改点D4-R02-P01/P02/T01/V01：supervisor对所有已支持schema传活动manifest；runtime新增schema1中心出生分支，原道路选段与物理支撑检查抽为本地方法，原支撑判断逐字节一致；修改原supervisor测试、新增runtime启动测试及独立观察脚本。没有算法/地图源/场景变更，无提交推送。[最终验证](verification.json)、[脚本来源](collector-provenance.json)、[脚本审查](collector-review.json)、[运行源清单](runtime-source.json)。

| 实际阶段 | 结果与证据 |
| --- | --- |
| 源码/安装 | 各60项通过；adapter单包构建2.39秒；安装模块与当前源一致。首次29项临时目录夹具错误保留，未改产品判据 |
| 平地图切换 | 一次原ImportMap，从B01切到B04 schema1包，4节点/3边真实地图服务及当前map_file一致；真实世界哈希与包匹配。自车actor中心约(-0.000001,-0.000203,0.001805)m，三次观察速度最大1.74e-6m/s，四轮底高度绝对值小于0.000087m，未坠落；[原结果](flat-01/result.json)、[逐消息复核](flat-review.json) |
| 原B01恢复 | 平地图先正常停止，停机选择原B01包，再一次实际LoadScene；后轴位置/航向误差均0，资源/目标匹配、三维停稳、正常停机。[原结果](recovery-01/result.json) |
| 范围/退出 | 合计100.576秒（44.590+55.986），零StartTask、零任务档案、零授权控制/非零油门；两轮原stop返回0、launcher正常中断130，登记空、三端口释放。388项运行冻结文件保持，父库暂存及七子模块组合未变 |

原始会话分别为[平地图日志](../../../../log/startup-20261109-162008/one-click-launch.log)、[B01恢复日志](../../../../log/startup-20261109-162120/one-click-launch.log)，会话合计9,685,775字节、观察9,969,778字节，均在预算内。零任务所以没有任务录包，不创建空录包冒充验证。观察记录见flat-01/recovery-01的events.jsonl、requests.jsonl，原始数据仅引用。ImportMap仅更新原平地map_manifest.created_at，旧完整包保存在before-import/；停机恢复仅使活动指针committed_at更新，包/地图/世界身份恢复原值。原失败包及记录可独立复核，未删除/归档。

有界异常核查：旧数据面收到SIGINT后出现HeartBeatPub“uninitialized or ROS2 invalid”，日志随后记录正常退出；不据此扩大排查或改日志/关闭门。零任务期间LD INPUT_WAIT及runtime control_not_allowed符合本轮无任务输入与控制许可状态，不能写成LD算法验证通过。

本批解决平地图准备阻塞，在schema1真实切图和B01恢复范围未发现新增功能故障。B04道路配置/真实收窄/通过退出仍未验证、未交付scene.json；跨图新任务的GP消费与平台错误回滚未覆盖。B02/B03失败、D3布局待决、B05未测及父库发布/独立取回待办保持。下一步另列D4-R03道路收窄任务方案，不自动重跑旧脚本。

资料保留：4文件代码/测试、采集、轻量命令/清单/报告随有效工程保留；before/和before-import/为本机恢复/争议材料，当前继续保留，结论及回退/争议需求结束后审查；test-tmp/、build-log/、observer-ros/和原始会话均不整批入Git。无迁移/清理授权或动作。[最终入口与范围核对](final-review.json)。
