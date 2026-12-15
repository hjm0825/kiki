# 1.5 与 1.6 构建及全量测试

2026-12-15，Ubuntu 22.04.5 amd64，GCC 11.4，CMake 3.22.1，ROS 2 Humble。本地有与提交不一致的文件，故单独导出 81c17086。源归档、车参、P1 和 C1 包 SHA-256 与 [12 月 14 日](../cloud-humble-20261214.md) 一致。原始日志在本机 S/runs/基线-20261215/build/，含 release.log、build.log、test.log、result.log 和 extra/。运行输出与部署分离。

- 两次构建均完成 30 包。发布用时 186 秒，测试构建 228 秒。release.json 与导入信息逐字段一致，启动文件及 8 份配置在源码、发布安装目录与部署目录 9/9 一致。五个节点的可执行文件摘要均不同，详见 [摘要](summary.json)。未替换原包。
- [30 包清单](packages.csv) 中 23 包有注册项，7 包零注册。[476 个 CTest 入口](registered.csv) 执行 224 秒。27 个功能入口全过，包括 18 个 GoogleTest 入口的 225 例、1 个 pytest 入口的 2 例和 8 个原生测试程序。449 个静态检查入口有 9 个失败，440 个返回通过，后者含检查器主动跳过。
- [逐项明细](cases.csv) 含 6,198 条 xUnit 记录，3,768 通过、677 失败、2 错误、1,751 跳过。colcon test-result 还计入上层 476 个入口，故显示 6,674 条、686 失败、2 错误、1,751 跳过。两层存在重复，不能按此计算业务通过率。
- [未注册文件](unregistered.csv) 按 test 目录及文件名含 test 的 C++、Python 和 shell 脚本核对，排除已链接进注册入口的源文件，包含辅助脚本、常驻 ROS 节点和旧代码。另跑 [独立消费端](consumer.log) 11/11 和 [打包](package.log) 12/12，均通过。未把未注册源码一律当作可运行用例。

| 包 | CTest 失败入口 | 直接证据 |
|---|---|---|
| ld_logger_msgs | flake8_rosidl_generated_py、pep257_rosidl_generated_py | MqttLogger 的 from 字段在生成的 _mqtt_logger.py 第 117 行产生 self.from 语法错误，Python 无法解析 |
| local_path_planner | flake8、lint_cmake、uncrustify、xmllint | Python 导入及格式问题、CMake 规范、格式化工具报错、package.xml 第 60 行 test_depend 的位置不符合模式 |
| move_base | copyright、cpplint、uncrustify | 版权头和格式检查，未注册的 move_base_test_gtest.cpp 第 48 行括号不匹配 |

所有默认跳过项来自 cppcheck 2.7。对 137 个 cppcheck 入口用 ctest --show-only=json-v1 读取原命令，设置 AMENT_CPPCHECK_ALLOW_SLOW_VERSIONS=1，另写 extra/。补跑有 32 项通过、1,719 项失败，其中 1,656 项报告无法解析字符，其他还包括引号无法配对、把 C++ 头按 C 解析、旧测试语法和 offsets.front() 的告警。该批结果受检查工具读取和解析限制，不能归为 1,719 个算法缺陷。原始结果与补跑分别保留。

## 复核

以下在仓库根执行，保留两个独立输出。原始测试执行时开启模块诊断，使用本机回环和独立 ROS 域。全量检查有非零退出，保留退出状态及报告。

```bash
out=$(mktemp -d)
git archive 81c17086 算法/P1 S/vehicle/t100.yaml | tee "$out/source.tar" | tar xf - -C "$out"
sha256sum "$out/source.tar" S/vehicle/t100.yaml S/packages/module-bundles/{P1_Planning,C1_Control}.tadmod > "$out/input.sha256"
source /opt/ros/humble/setup.bash
export CMAKE_BUILD_PARALLEL_LEVEL=3 PLANNING_SIM_BUILD_WORKERS=4
export ENABLE_MODULE_DIAGNOSTICS=ON ROS_DOMAIN_ID=153 ROS_LOCALHOST_ONLY=1 ROS_LOG_DIR="$out/ros-log"
src="$out/算法/P1/src"
bash "$out/算法/P1/build.sh" "$out/release" >"$out/release.log" 2>&1
mkdir "$out/test"
(
  cd "$out/test"
  MAKEFLAGS=-j3 colcon build --base-paths "$src" --merge-install --parallel-workers 4 --continue-on-error --cmake-args -DBUILD_TESTING=ON -DCMAKE_BUILD_TYPE=Release >../build.log 2>&1
  colcon test --merge-install --base-paths "$src" --parallel-workers 2 --event-handlers console_direct+ >../test.log 2>&1
  colcon test-result --verbose >../result.log 2>&1
)
python3 -B "$src/route_planner/tools/test_package_gp.py" -v >"$out/package.log" 2>&1
(cmake -S "$src/route_planner/core/test/consumer" -B "$out/consumer" -DCMAKE_PREFIX_PATH="$out/release/install" &&
 cmake --build "$out/consumer" -j3 && ctest --test-dir "$out/consumer" --output-on-failure) >"$out/consumer.log" 2>&1
```

[collect.py](collect.py) 以输出目录为参数，重新生成同目录下的清单和摘要。extra 不存在时补跑统计为空。
