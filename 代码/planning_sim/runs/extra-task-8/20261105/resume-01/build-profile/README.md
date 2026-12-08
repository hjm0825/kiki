# ET8-LP-BUILD-PROFILE-20261105

2026-11-05，所属planning_sim，用户明确确认本批构建调整。权威入口为[恢复报告](../README.md)，原方案及用户确认见[模块记录](../../../../../docs/内环/模块/模块修改记录.md)。本批构建/回归与原三场景限定验证完成，ET8整体验收未完成。

修改前配置/缓存/flags/文档及安装指纹见[before/manifest.json](before/manifest.json)，当前增量见[cmake.diff](cmake.diff)。只给单配置且未指定类型的LP包设置默认Release，不改变已有显式配置或其它包。前序ROI/全部业务源码保持，旧运行失败保留。

本批构建预算900秒、方法回归120秒，原三场景单轮900秒/10GiB。原录包代表性输入复用../collision-cost/recorded-input.txt及其fixture-manifest.json；完整原bag不重复复制。输出按本批保留，轻量报告长期保留；构建内部产物可重建，不迁移；精确before副本供回退使用，验收和回退需求结束后审查，无自动清理/删除。未提交、未推送，不改master/B/备份分支或ET9。

## 构建配置检查点

[configuration-review.json](configuration-review.json)确认LP实际空配置变为Release，生产与candidate编译flags为-O3 -DNDEBUG；独立CMake仅配置探针保留显式Debug和-g，未编译/安装该探针。多配置分支仅做条件静态审查，不冒称实测。业务源码及既有测试逻辑与static08一致，仅CMake六行默认改变。源/生成物恢复入口已保留。

[repository-inventory.json](repository-inventory.json)为最终提交前的只读六库清单：decider无改动，其它库仍有既有ET8补丁；move_base的__pycache__是生成物，不能混入模块提交。该清单不是提交授权，也不是最终版本冻结。

## 同源Release构建与回归完成

生产、candidate及两个诊断目标重建通过；原3个测试目标通过，总25.27秒，见[tests-01.log](tests-01.log)与[详细输出](tests-01-details.log)。109合成碰撞比较及同一实际派生输入两种宽度各12重复仍通过。生产/安装同字节，见[source-install-before-runtime.json](source-install-before-runtime.json)。相较static08业务源码未变，只有CMake默认构建类型变化；不将方法性能或退出码代替物理验收。

已按[runtime-plan.json](runtime-plan.json)启动唯一static-09三场景，复用原collector（同一SHA256），无脚本/布局/安全门修改。结果待因果审查；运行期间源码冻结。

## 本轮验证结论

[result.json](result.json)记录static09三场景在原场景口径内通过；原始case/metrics保持不变。绕障自然SUCCEEDED，整车通过，最小外框间隙0.804606m、最大CTE0.384018m；原阻断模板aggregate仍FAIL（到点不是取消、末端保持0.9秒），沿运行前已有绕障专属口径判定，不改成原aggregate通过。清障恢复自然SUCCEEDED，到点误差0.020769m，462帧新链注入时三开关保持false。三场碰撞0、丢记录0、writer_error空。

阻断保持1.150000017秒满足原1秒门，后由取消结束。[原始bag因果核对](static-09/native-stop-causal-review.json)：105.552925957秒原生300点全零及error4/control_stage，随后control_cmd全刹车；105.602925958秒速度已近零，应用反馈稍后记录accepted/full brake。CSV及反馈存在异步快照时差，不按字段强配同周期。首次stale在106.102925965秒，晚于全零0.55秒；运动期间stale样本0，初次停车由原生输出触发。停车后约0.30秒stale仍保留为观察项，不宣称回调调度问题永久根治。原0.5秒保护未改。

[五次完整阻断搜索](planning-timing-review.json)0.243572–0.264757秒，取消后的快速返回不混入统计；上一轮0.687–0.704秒仅作同场景对照，不外推全路径实时保证。[源码/安装后核验](source-install-after-runtime.json)与运行前六项完全一致；stop退出0，自有登记为空，launcher130为停止流程结果。无追加重跑。

## 剩余交付与资产边界

ET8尚未验收：模块补丁未提交、父库固定组合及独立clone/原位置不可用恢复、用户内网推送后可取仍待；历史static02/03轮角RPC故障不能被本轮成功或ET7录制停顿豁免。独立审查沿上级报告继续记录。

[父库只读样本](parent-blob-read-review.json)和[受影响源码检查](parent-modified-source-review.json)表明旧HEAD的三处源码/测试输入含TSD封装，另两处route_map_server测试cpp为TSZ封装，当前工作文件可读，其中两个ws文件与static08基线一致。此为已知类别的Git恢复风险，未当作本批LP改动，未覆盖/暂存。最终提交前须明确保留/恢复范围。历史证据txt差异亦保留，不批量纳入提交。

提交候选清单尚非授权；pycache、explicit-debug生成树、根symlink_install_manifest.txt和before副本均不能整目录暂存。messages/CMakeLists.txt.orig是原父库历史跟踪资产，保留并明确归属，不能按扩展名删除。全部原始失败/本轮成功证据继续原位保留；轻量摘要随工程，原始log/录包和大观察流为本机证据，由索引定位，尚未归档。不改变生命周期、自动迁移或删除。

## 下一批精确提交与独立恢复方案（ET8-DELIVERY-PIN-20261105，待确认）

路径清单与修改前提交见[commit-payload.json](commit-payload.json)。拟在原开发分支只提交列出的现有成果：move_base 15文件、GP 5文件、LP 16文件、decision_planning 2个隔离标记、messages 79文件；decider无变化，不造空提交。随后父库fearture提交六个精确gitlink、既有转换、平台配置/恢复入口/治理文档和清单内小型证据。主库已有暂存652路径均属于.gitmodules与六子模块转换，无其它暂存混入。保留messages的历史CMakeLists.txt.orig，排除pycache及生成树。大型会话log、bag、逐消息流、大证据、before快照和显式Debug构建树留本机；清单列出的8个小型GP ROS失败/服务日志作为有限证据随Git保留，其余大原件，由批次索引定位，不作Git完整证据副本承诺；manifest逐路径记录分类。未列出的历史txt/backup差异不纳入。

父库另需明确包含清单中的5个当前可读文件：tools/lights/lights/__main__.py，carla_sim_adapter的__init__.py，以及route_map_server/test的map3.txt、map_server_test.cpp、route_map_test.cpp。旧HEAD分别为TSD/TSZ封装，不能靠“旧提交可取”声称可构建。此方案只把当前工作文件的确切内容入库，不重写工作文件、不解密/重写历史；4个ws文件已与static08源码基线相同，tools入口另以当前哈希固定。不能从不透明旧blob证明两版语义完全相同。范围与哈希见parent-modified-source-review.json；若出现新的源码差异，停止并重新说明。

固定提交后，拟在尚不存在的/tmp/planning-sim-et8-restore-20261105-01独立clone；通过Git本地对象传输取得六个固定提交，禁止alternate或依赖原worktree的.git。此为本地可恢复性验证，不冒充远端已发布。使用已审阅restore_environment.sh，从明确绑定且校验的CARLA_0.9.16.tar.gz重建vendor、venv及30包安装；不复制旧build/install/venv。输入包只读绑定，原始包不搬移/删除。

原位置不可用由bwrap临时进程挂载命名空间屏蔽A目录实现；已只读实测可屏蔽A且ROS系统环境可读，退出即恢复，不重命名A、不改主机配置。新clone目录为唯一构建写入根（加临时目录）；干净构建环境不继承A安装前缀。检查固定提交/实际源码、隔离包、LP Release flags、安装前缀和消费者，并运行已有受影响回归。恢复预算30分钟、磁盘100GiB，若核心失败或越界则停止，不通过改源码/放宽门临时补过。不启动新仿真、不触碰其它worktree。

提交前复核清单当前哈希及diff；测试失败仍保留新增本地提交和证据，不自动reset。旧HEAD与before恢复依据保留，若回退需明确新方案。构建/恢复目录为可重建验证产物，保留到本次交付/回退审查结束，不自动删除。最终证据补充可在同一批准交付范围形成追加文档提交；生产源码不得随之变化。用户内网push仍由用户执行，先子库后父库；发布后再核远端固定提交可取。未获确认前不git add/commit，不推送、不改master/B/副本。

### 提交前恢复输入核查与执行门

2026-11-05再次核查确认契约第3/生命周期章节登记的CARLA原始安装包缺失仍属实；不能把当前vendor存在当作原发行包完整。已向用户询问其它本机可读位置，当前未获路径。上述完整restore_environment.sh流程以原包到位、大小/哈希匹配为前提；缺包时只开展不依赖它的固定提交、独立clone和源码/ROS构建验证，完整CARLA解包/环境恢复仍记待验证。不默默绑定旧vendor、复制旧venv或宣称完整恢复通过，不为完成任务改恢复脚本入口。

recorded-input.txt（约529KB）在精确清单中为本机原包派生输入，标准新clone回归不会自动重跑24次录包派生比较；已完成的24次记录属于A当前构建，不移称新clone结果。新clone只按实际执行目标报告，需要该输入时须显式绑定和核对身份。

独立reviewer已核117个子库候选哈希全匹配，六库变化全部覆盖；父362候选存在/无重复/symlink，排除生成物和before；确认前上述日志分类与外部fixture口径已补充。清单本身独立纳入（不递归自算哈希）。未进行git add/commit。

### 恢复输入缺口已补核（2026-11-05）

沿既有恢复说明的明确候选位置只读检查后，在`/home/leador/planning_sim/packages/CARLA_0.9.16.tar.gz`找到原发行包；本次实际sha256sum退出0，8,346,095,504字节及SHA256 `09e3ebb28df17962f0c997e66f4b914ad5ea6f1d6a6dbbf13c9f87eb38346d57`与契约完全一致。见[输入核验](recovery-input-location-review.json)。A内缺包仍属实，但完整恢复输入现可定位、身份已核实，上述“尚待提供路径”为早一步状态。

拟恢复时仅将这一个发行包只读绑定到新clone的packages入口，再屏蔽A；明确使用此外部输入，不借用原工程的源码、构建/安装或venv，不修改/搬动原包。原工程只是已验证外部发行包持有位置，不是恢复源码来源。无需用户再寻找此包；精确本地提交授权仍待回复。

## 用户已确认本地提交，开始执行

2026-11-05用户明确选择方案1，并要求每个子库commit简短准确说明修改；commit-payload.json现记录批准状态及五个提交说明。117个源码/配置/测试文件哈希和各库基线、分支再次核对一致。根部code_staging/COLCON_IGNORE为空且两个暂存目录存在，未改输入区。用户复制的A/packages原包大小匹配，完整校验后优先用A包，旧原工程包保留不动。

## 五个子库提交完成，父库固定组合中

[module-commits.json](module-commits.json)保存五个新提交与decider原提交；全部117个批准文件的工作/暂存blob哈希一致。提交说明按用户要求简短说明修改，未push。CSV CRLF及既有接口尾空白的非功能性检查结果见[记录](commit-whitespace-review.json)，未改被测试文件。用户复制的A/packages/CARLA包本次完整校验通过，后续恢复优先明确只读使用该副本，不需要借用原工程包。

## 独立恢复执行检查点

父库本地固定组合为62b62b5e9482bf942cf99e7238407d3569753abf，[parent-commit.json](parent-commit.json)与[module-commits.json](module-commits.json)分别记录主/子库；未推送。clone位于/tmp/planning-sim-et8-restore-20261105-01，通过file Git传输取得浅克隆和六个精确提交，Git管理目录均在新clone内、无alternates，随后origin恢复公司地址；这证明本地对象独立，不证明远端可取。

[运行版本绑定](runtime-commit-binding.json)核对A的1154个采集清单文件不变；[clone源码核对](clone-source-review.json)中1149个非缓存文件与static09相同，另5个pytest缓存按约定不进入Git/恢复。五处历史封装对应的当前可读内容已随父库保存。

restore01在构建前因隔离挂载使/dev/null不可用而退出，原日志/失败报告保留；独立验证标准private /dev挂载通过后，只修正bwrap启动参数继续restore02，不改工程脚本或源码。当前恢复在原A/主工程目录均不可见、只有安装包单文件只读挂载的命名空间运行；原环境不作构建依赖。完整结果待终态与安装消费者核验，不能提前标PASS。

## 恢复失败与不可变对象复核（当前状态）

restore02终态退出2，解包期间部分.py/.txt无法打开；恢复脚本按既有退出逻辑清理了它自身创建的未完成解包暂存目录，原包、clone源码及失败日志保留。没有进入编译。主代理[只读访问比较](isolation-access-review.json)确认同一clone的CMakeLists.txt在正常宿主可读，而最小bwrap中拒绝读取；不改系统加密策略、权限或尝试绕过。原目录不可用条件下的恢复当前未通过；不把环境失败写成工程算法失败。

独立reviewer与主代理分别直接检查不可变Git对象，见[精确40项清单](git-object-recovery-audit.json)。static09清单1149个非缓存文件中1109个Git blob与运行内容一致，40个父库旧对象以TSZ#开头。它们当前工作文件仍全部匹配static09；但先前clone工作树一致仅证明本机解封环境可读，不能外推跨机器恢复。已批准117子库文件及5个父库表示修正仍全部匹配，六gitlink正确，没有夹带。两份绑定报告已收窄结论。

提交说明澄清：MB17c9978正文“默认关闭新决策链”在模块层表述不精确。模块参数默认true，ET8的父库simulation_overrides.yaml显式false；正确表述为“模块提供开关，ET8仿真配置关闭新链”。生产配置与已验证行为未变，不擅自amend固定提交。

### 下一批方案：ET8-PARENT-PLAINTEXT-20261105（待确认）

仅将git-object-recovery-audit.json列出的40个当前可读文件内容按已核验哈希补入父库，形成追加提交；不修改文件内容、不改业务算法、测试判据或历史提交。范围为route_map_server10项、carla_sim_rviz_panel测试1项、carla_sim_adapter29项（13生产Python、4launch、12tests）。每项工作字节都与static09一致。暂存后须直接核对Git blob为期望字节且不含TSZ封装，任一不符即停止，提交后再次逐项核验。原62b62b5可作恢复依据，无自动reset。

随后在新的/tmp/planning-sim-et8-restore-20261105-02独立clone固定组合，使用正常宿主可读环境重新执行既有恢复脚本；只复制这一份已核验CARLA发行包作显式输入，不复制旧vendor/build/install/venv，不改脚本。预算30分钟/100GiB，保留旧01及两次失败证据；新增可重建目录在交付/回退审查后处置，不自动删除。宿主重建是原路径仍可见条件下的验证，不能替代“原位置不可用”测试；后者须有允许合法读取的隔离环境再验，不擅自放宽要求或绕过加密保护。

按AGENTS第5.1节，40个文件超出原5个表示修正范围，按第5.2节当前存在隔离访问异常，须提交以上只读证据及方案由用户决定。未执行40项暂存或新恢复。父库追加交付记录在已授权范围内继续整理；push仍由用户操作。

## ET8-PARENT-PLAINTEXT获确认

用户明确确认40项入库及正常宿主新目录重建。当前父库084a85ea已包含交付失败记录；本批继续追加，不改写已有提交。40项清单仍由原Git对象审计固定，实施前对当前HEAD的旧blob、工作字节及static09指纹逐项复核。原位置不可用项仍待，不使用本次宿主结果替代。

## 40项已补入Git，第二目录宿主恢复运行中

[plaintext-commit.json](plaintext-commit.json)记录父库追加提交1d5005b3：仅40项表示修正，暂存/提交对象均逐项匹配原运行内容，工作文件不变。随后[全部Git对象核验](git-object-recovery-after.json)确认1149个非缓存文件全部与static09一致（1109原已一致＋40本批修正）；不再依赖“同机clone读得出来”作为Git内容证明。

[clone02身份](clone-02-identity.json)固定新父库与同一六子库，无alternates。按用户确认，在新目录/tmp/planning-sim-et8-restore-20261105-02正常宿主执行恢复，使用显式复制的已校验CARLA包、干净环境和新vendor/venv/build/install。旧目录01和两次失败不覆盖。新流程不是原位置不可用验证，后者继续待验。当前命令/预算见restore-command-03.json，结果待实际终态。

## 用户后续push/pull的操作边界

本地git add/commit由Codex按批准清单完成；远端push仍由用户在公司网络及已有Git权限下操作。以下命令须在本批最终交付记录和版本确认后执行；当前宿主恢复仍运行，不把push成功当ET8验收。

在A的终端执行（无需启动ROS/CARLA，网络耗时取决公司GitLab；遇到首个错误即停止，反馈仓库名和错误尾部，不force push）：

```bash
cd /home/leador/planning_sim-A
set -e
git -C ws/src/messages push origin sim_feature
git -C ws/src/decider push origin decider_sim_feature
git -C ws/src/global_path_planner push origin route_planner_sim_feature
git -C ws/src/move_base push origin move_base_sim_feature
git -C ws/src/local_path_planner push origin local_path_planner_sim_feature
git -C ws/src/decision_planning push origin decision_planning_sim_feature
git push origin fearture
```

必须先子库后父库，保证父库gitlink引用的提交已能在远端取得。decider虽然无新代码提交，其开发分支仍需在远端存在并可取。成功标志为上述命令均退出0、显示推送完成或已是最新；然后再核对远端提交，不以终端无报错代替下载复核。

另一台机器的新目录：

```bash
git clone --branch fearture --recurse-submodules https://gitlabs.leador.com.cn/imd/robot/corefunction/planning/planning_sim.git planning_sim
cd planning_sim
git submodule status --recursive
```

已有对应fearture克隆、且本地改动已妥善保存时：

```bash
git pull --ff-only
git submodule update --init --recursive
git submodule status --recursive
```

普通pull不一定更新子模块工作树；update按父库固定提交恢复，不加--remote或--force。子模块detached HEAD可用于恢复验证，开发前再按恢复说明切对应分支。Git不会携带vendor/venv/build/install、发行包、完整录包或本机PROJECT_CONTRACT；换机仍须按已记录恢复入口重建环境，不能理解为pull完即可直接运行。

## 当前交付结论：宿主独立恢复通过，ET8还有两项未完成

restore03实际退出0，30包构建用时6分44秒；含安装包重新校验/解压/新venv/构建/安装检查的总耗时553.56秒，观察峰值30.55GB，均在预算内。[原恢复报告](restore03-original-result.md)、[终态](restore-process-03.json)和[完整日志](restore-03.log)保留。

[安装消费者核验](installed-consumer-review.json)：9个关键包前缀和carla/adapter实际导入均来自新目录；rclpy使用已声明系统ROS。LP实际-O3/-DNDEBUG，构建与安装二进制同字节，动态库无缺失、未解析到A或原工程；5类环境前缀无旧根。[11目标回归](restore-tests-result.json)实际JUnit计数核验通过，失败/错误/跳过均0，5份原XML随本批保存。包括LP3、MB4、消息诊断2、地图2。candidate实际109合成碰撞比较，未提供本机录包派生fixture，不冒称新目录重新覆盖24次派生比较。

[源码后核验](clone02-source-after.json)确认1149非缓存文件构建/测试后未变。[警告有界审查](build-warning-review.json)保留218个既有编译警告及适用边界，不声称warning-free、不扩改无关代码。独立reviewer复核终态、5份JUnit及其哈希、安装消费者和声明边界，未发现需要重跑或新增修复的结论。

**ET8仍未完整验收。** 当前仅剩两项：①原位置不可用条件须在允许合法读取源码的隔离环境完成；两次bwrap失败保留，正常宿主通过不替代它；②用户先push子库后push父库，再核最终固定提交远端可取。RPC已知限制已由用户接受，不重复确认。当前未push、不运行新仿真、不改master/B/副本。

新clone02及其约30.55GB环境/构建产物为可重建验证数据，保留至交付/回退审查；clone01失败现场与两次原失败仍保留，均无自动清理。独立clone未携带本机资料库、原始录包或PROJECT_CONTRACT；这些不属于Git恢复完整证据副本。此节为当前状态，前文运行中/40项待确认/未构建均保留为过程时点。
