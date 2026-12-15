"""从已构建 P1 的 Unix Makefiles 读取编译参数和依赖，单独链接观测入口。"""
import pathlib
import shlex
import subprocess
import sys

probe, root, out = sys.argv[1:]
package, target = {"ld": ("local_decision", "local_decision_node"),
                   "lp": ("local_path_planner", "local_path_planner")}[probe]
folder = pathlib.Path(root).resolve() / "build" / package
meta = folder / "CMakeFiles" / (target + ".dir")
flags = []
for line in (meta / "flags.make").read_text().splitlines():
    if line.startswith(("CXX_DEFINES =", "CXX_INCLUDES =", "CXX_FLAGS =")):
        flags.extend(shlex.split(line.split("=", 1)[1]))
cmd = shlex.split((meta / "link.txt").read_text())
main = "local_decision_node.cpp" if probe == "ld" else "main.cpp"
obj = next(i for i, x in enumerate(cmd) if x.endswith("/" + main + ".o"))
src = pathlib.Path(next(x.split("=", 1)[1] for x in (folder / "CMakeCache.txt").read_text().splitlines()
                    if x.startswith("CMAKE_HOME_DIRECTORY:")))
exe = str(pathlib.Path(out).resolve() / probe)
test = pathlib.Path(__file__).resolve().with_name(probe + ".cpp")
subprocess.run([cmd[0], *flags, "-O0", "-g0", "-fno-access-control", "-I" + str(src/"src"),
                "-c", str(test), "-o", exe+".o"], cwd=folder, check=True)
cmd[obj] = exe + ".o"
cmd[cmd.index("-o")+1] = exe
subprocess.run(cmd, cwd=folder, check=True)
