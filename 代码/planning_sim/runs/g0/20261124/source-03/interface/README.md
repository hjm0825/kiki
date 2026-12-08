# 两种安装包中的公开结构

OFF、ON 的外部 C++ 程序分别默认构造 Params，并读回两种规则结构的字段。缺省 d_line 为 3、底盘为 20、五条规则和文件路径均为空。运行时 YAML 和实际节点的配置由独立代码加载。用于样例的两个原生制品摘要随记录保留。[OFF 实际与预期](run-02/off.json) · [ON 实际与预期](run-02/on.json)

首次 CMake 在沙箱内无法完成编译器自检，原日志保留。重跑从工程根执行以下命令，使用新目录名。

```bash
python3 -B runs/g0/20261124/source-03/interface/replay.py run-fresh
```
