# GP 运行入口与交付边界

先从两个包的 CMake、原生入口、Python 打包和 launch 及旧复制脚本冻结 38 项，再与原包回执和新增用例逐项对照。生产 C++ 的规划行为在其他三组单列。

26 项新增检查实际调用固定 Python 函数或原生脚本，26 项结果符合对照。包括从无关工作目录走两个 make.sh、查缺失 DEB 不创建输出、用实际生成的 DEB 构造架构和索引不符、确认无效标记及已有非目录的保护。旧复制脚本用专用临时目录和已知字节样本验证。仅复制脚本的样本使用模拟库文件；正式布局和消费沿用从固定源码构建的原 DEB。[逐项实测](observed-02.jsonl)

首轮在创建临时夹具文件时遇到 PermissionError（临时目录下 copy/gp/route_planner/tools/package_gp.py），在进程退出前未产生一份完整运行清单。随后在允许的临时测试环境重跑。重跑命令从工程根执行，参数指定一个新回执文件。

```bash
python3 -B runs/g0/20261124/source-03/delivery/replay.py /tmp/g0-delivery-fresh.jsonl
```

另以真实固定版源码和原依赖 DEB 跑通一次 OFF 发布。在自有源码副本添加已知字节的 deb_tmp/fixture.txt，实测源码 tar 排除了它，JSON 的 source_files 却仍包含其指纹。Python 覆盖率合并后，打包程序命中 234/256 条语句、149/167 个分支。首次测量在临时夹具写入阶段被沙箱拒绝，第二次因测量脚本未将 ldconfig 所在目录纳入 PATH，构建两包后在发布前结束。第三次纠正测量环境后取得制品。[实测成员与指纹](python-03/package-check.json) · [运行回执](python-03/native.log) · [第二次原始日志](python-02/native.log) · [重跑测量程序](measure.py)
