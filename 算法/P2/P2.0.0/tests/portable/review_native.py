"""Read-only product review on Linux. Never execute binaries or commands in returned evidence.

python3 -B review_native.py --linux DIR --linux-sha256 LOCAL_ANCHOR [--windows DIR]
0 = evidence agrees (environment still needs human review), 2 = Windows missing,
1 = damaged, partial, mismatched or out-of-scope evidence.
"""

import argparse
from hashlib import sha256
import json
import math
import ntpath
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


# A Linux result is pinned by the independent, locally retained evidence record.
# Returned Windows files are never a source of trusted hashes.
DRIVER = sha256(Path(__file__).with_name("test_portable.py").read_bytes()).hexdigest()
CORE = set("contracts mission navigation operation map gp ld lp validator pipeline vehicle diagnostics orders navigator actions road routing rules inspector motion execution".split())
HEADERS = CORE | {"closures", "alternatives", "positioning"}
CONSUMER = {"relocated_pipeline"}
TRIO = {"result.json", "sources.json", "vector.log"}
FORBIDDEN = re.compile(r"(?<!\w)(?:lib)?(?:ros(?:2(?:_\w*)?)?|rcl\w*|roscpp\w*|rosidl\w*|"
                       r"rospy|tf2\w*|nav2\w*|ament\w*|ld_planning_msgs|carla_sim_msgs|"
                       r"sta_nav_msgs|txsim\w*)\b", re.I)


def need(ok, message):
    if not ok:
        raise ValueError(message)


def unique(items):
    obj = dict(items)
    need(len(obj) == len(items), "duplicate JSON field")
    return obj


def ids(actual, expected):
    need(len(actual) == len(expected) and set(actual) == expected, "wrong or duplicate test IDs")


def compare(actual, reference):
    a, b = actual.splitlines(), reference.splitlines()
    need(len(a) == len(b) == 3655, "incomplete probe")
    peak, seen, exact = 0., set(), 0
    for line, expected in zip(a, b):
        tag, key, val = line.split("\t")
        kind, name, baseline = expected.split("\t")
        need((tag, key) == (kind, name) and key not in seen, "probe field identity")
        seen.add(key)
        if tag == "exact":
            need(val == baseline, "discrete result changed: " + key)
            exact += 1
        else:
            delta = abs(float(val) - float(baseline))
            need(tag == "number" and math.isfinite(delta) and delta <= 1e-8, "numeric mismatch: " + key)
            peak = max(peak, delta)
    need(exact == 39, "discrete probe count")
    return peak


def junit(raw, expected):
    need(b"<!DOCTYPE" not in raw.upper(), "unexpected XML declaration")
    root = ET.fromstring(raw)
    cases = root.findall("testcase")
    ids([case.get("name") for case in cases], expected)
    need(root.tag == "testsuite" and int(root.get("tests")) == len(cases)
         and all(root.get(k, "0") == "0" for k in ("failures", "errors", "disabled", "skipped"))
         and all(case.get("status") == "run" and not any(c.tag in {"skipped", "failure", "error"}
                 for c in case) for case in cases), "unexecuted or failed CTest")


def windows_tools(env, report):
    visible = env["visible_ros"]
    need(report["windows"] == env and env["system"] == report["host"]
         and env["system"].startswith("Windows-") and env["native_arch"] == "AMD64"
         and "x64" in report["compiler"].lower() and visible["detected"] is False
         and {"ros2", "roscore", "rospack", "colcon", "ament", "catkin_make"} <= set(visible["tools_checked"])
         and visible["prefixes_checked"], "Windows or ROS scope evidence missing")
    for name in ("cl", "nmake", "dumpbin", "rc", "mt"):
        tool = env["tools"][name]
        path = tool["path"].replace("\\", "/").lower()
        version = env["sdk"] if name in ("rc", "mt") else env["msvc"]
        need(re.fullmatch(r"\d+(?:\.\d+){2,3}", version) and "/"+version+"/" in path
             and path.endswith("/x64/"+name+".exe") and re.fullmatch("[a-f0-9]{64}", tool["sha256"]),
             "wrong MSVC/SDK identity: " + name)
    inputs = env["tool_inputs"]
    need({k.replace("\\", "/").split("/")[-1].lower() for k in inputs}
         == {"windows.h", "kernel32.lib", "ucrt.lib", "vector", "libcpmt.lib"}
         and all(re.fullmatch("[a-f0-9]{64}", v) for v in inputs.values()), "SDK headers/libraries")


def winpath(path):
    """Pure Windows syntax on Linux. Never resolve or open a reported drive."""
    need(isinstance(path, str) and path and not re.search(r'[\0\r\n]', path), "invalid Windows path")
    value = ntpath.normcase(ntpath.normpath(path)).replace("\\", "/")
    if value.startswith("//?/unc/"):
        return "//"+value[8:]
    return value.removeprefix("//?/")


def win_alias(raw, resolved):
    # The driver checked samefile() on Windows. NMake often writes the short
    # spelling of the compiler. Linux can only check lexical consistency.
    left, right = winpath(raw).split("/"), winpath(resolved).split("/")
    return len(left) == len(right) and left[-1] == right[-1] and all(
        a == b or (re.fullmatch(r"[^~]{1,6}~\d{1,6}(?:\.[^.]{1,3})?", a) and a[0] == b[:1])
        for a, b in zip(left, right))


def msvc_trace(stage, root, compiler, row, trace, log):
    # The frozen driver substituted the checked compiler path, copied the
    # original argument tail byte-for-byte, then appended the two trace flags.
    command = re.fullmatch(r'\s*(?:"([^"]+)"|(\S+))\s+(.+)', row["command"])
    need(command, "missing MSVC command")
    exe, args = command[1] or command[2], command[3]
    need(winpath(exe) in ("cl", "cl.exe") or win_alias(exe, compiler), "unexpected MSVC compiler")
    need(trace["command"] == '"'+compiler+'" '+args+' /Zs /showIncludes', "MSVC replay mismatch")
    tokens = [v.replace('"', '') for v in re.findall(r'(?:[^"\s]+|"[^"]*")+', args)]
    standards = [v.lower()[1:] for v in tokens if v.lower().startswith(("/std:", "-std:"))]
    need(standards and set(standards) == {"std:c++17"}, "unexpected MSVC language standard")
    cwd = winpath(trace["cwd"])
    base = root+"/"+stage
    need((cwd == base or cwd.startswith(base+"/")) and win_alias(row["directory"], cwd),
         "MSVC working directory mismatch")
    source = winpath(row["file"])
    inputs = [v for v in tokens if v.lower().endswith(".cpp")]
    need(len(inputs) == 1 and win_alias(ntpath.join(cwd, inputs[0]), source)
         and winpath(trace["file"]) == source, "MSVC input mismatch")

    # Every generated standalone consumer must observe its own public header.
    # Raw MSVC logs may use a local code page for the parent directory.
    tree = "/source/" if stage == "build" else "/relocated/"
    logged = [winpath(p.strip()) for p in re.findall(
        r"(?im)^\s*Note: including file:[ \t]*(.+)$", log)]
    paths = [winpath(p) for p in trace["includes"]]
    expected = ""
    if stage == "consumer":
        name = ntpath.basename(source).removeprefix("header_").removesuffix(".cpp")
        expected = root+tree+"include/p2/"+("pipeline" if name == "test_probe" else name)+".hpp"
    for p in paths:
        if not p.startswith(root+tree) or "/include/p2/" not in p or (expected and p != expected):
            continue
        if any(win_alias(h, p) or ("\ufffd" in h and h.endswith(p[len(root):])) for h in logged):
            return
    raise ValueError("wrong included header root or standalone header")


class Review:
    def __init__(self, root, windows=False):
        self.root, self.win = Path(root), windows
        self.build = "retained-build" if windows else "build"
        self.source = "retained-source" if windows else "source"
        self.used, self.imports = set(), set()

    def file(self, key):
        # Only locally derived relative names. Never follow returned links or
        # interpret recorded drive paths, reference paths or commands as input.
        need(not Path(key).is_absolute() and ".." not in Path(key).parts, "unsafe path")
        p = self.root/key
        need(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(self.root.resolve())
             and p.stat().st_size <= 32*1024*1024, "missing/unsafe file: "+key)
        return p

    def data(self, key):
        raw = self.file(key).read_bytes()
        need(raw, "empty evidence: "+key)
        return raw

    def text(self, key):
        return self.data(key).decode("utf-8", errors="replace")

    def obj(self, key):
        return json.loads(self.data(key), object_pairs_hook=unique)

    def digest(self, key):
        return sha256(self.data(key)).hexdigest()

    def log(self, key):
        self.used.add(key)
        raw = self.data(key)
        need(sha256(raw).hexdigest() == self.report["evidence_sha256"][key], "changed log: "+key)
        return raw.decode("utf-8", errors="replace")

    def package(self):
        self.log("sources.json")
        self.sources = self.obj("sources.json")
        need(len(self.sources) == 104 and not (self.root/"prefix").exists(), "installation not moved")
        if self.win:
            need(not any((self.root/k).exists() for k in ("source", "build")), "old Windows build visible")
        for name, expected in self.sources.items():
            src = name.replace("test_consumer.cmake", "CMakeLists.txt") if name.startswith("external/") else self.source+"/"+name
            need(self.digest(src) == expected, "source changed: "+name)
            if "/include/p2/" in name:
                dest = "relocated/include/p2/"+Path(name).name
                need(self.digest(dest) == expected, "header mismatch: "+name)
        exported = ""
        for name in ("P2Targets", "P2Targets-release", "P2Config", "P2ConfigVersion"):
            exported += self.text("relocated/lib/cmake/P2/"+name+".cmake")
        need(not FORBIDDEN.search(exported), "ROS in export")
        self.log("install.log")
        ids([p.name for p in (self.root/"relocated/include/p2").glob("*.hpp")], set(self.report["headers"]))
        for name in HEADERS:
            header = self.text("consumer/header_"+name+".cpp").strip()
            need(header == "#include <p2/"+name+".hpp>", "not a standalone header: "+name)
        for name in CORE:
            need("P2::"+name in exported, "missing imported target: "+name)
            lib = ("p2_"+name+".lib") if self.win else ("libp2_"+name+".a")
            module, = [s.split("/include/p2/")[0] for s in self.sources if s.endswith("/include/p2/"+name+".hpp")]
            installed = self.data("relocated/lib/"+lib)
            need(lib in exported and installed.startswith(b"!<arch>\n")
                 and installed == self.data(self.build+"/"+module+"/"+lib), "wrong static archive: "+lib)

    def units(self, stage, folder):
        count = 56 if stage == "build" else 25
        raw = self.text(folder+"/compile_commands.json")
        records = self.obj(folder+"/compile_commands.json")
        names = ({"/source/"+n for n in self.sources if n.endswith(".cpp") and not n.startswith("external/")}
                 if stage == "build" else {"/consumer/header_"+k+".cpp" for k in HEADERS} | {"/external/test_probe.cpp"})
        need(len(records) == len(names) == count and not FORBIDDEN.search(raw), "compile database")
        for row in records:
            path = winpath(row["file"]) if self.win else row["file"].replace("\\", "/")
            matches = [n for n in names if path.endswith(n)]
            need(len(matches) == 1, "missing/duplicate translation unit: "+path)
            if self.win:
                need(win_alias(path, self.win_root+matches[0]), "wrong Windows source root")
            names.remove(matches[0])
        if self.win:
            index = json.loads(self.log(stage+"-headers.json"), object_pairs_hook=unique)
            need(len(index) == count, "incomplete MSVC header traces")
            for i, (trace, row) in enumerate(zip(index, records)):
                key = f"{stage}-headers-{i:02}.log"
                log = self.log(key)
                need(trace["log"] == key and trace["sha256"] == self.digest(key)
                     and not FORBIDDEN.search(log+str(trace)), "invalid MSVC trace: "+key)
                msvc_trace(stage, self.win_root, self.report["windows"]["tools"]["cl"]["path"],
                           row, trace, log)
        else:
            files = list((self.root/folder).rglob("*.o.d"))
            need(len(files) == count, "incomplete GCC header traces")
            remaining = {r["file"] for r in records}
            for p in files:
                deps = self.text(p.relative_to(self.root).as_posix()).replace("\\\n", " ").split()
                need(len(deps)>1 and deps[1] in remaining and not FORBIDDEN.search(" ".join(deps))
                     and any("/include/p2/" in d and (stage=="build" or d.startswith("/relocated/"))
                             for d in deps), "invalid GCC dependencies")
                remaining.remove(deps[1])

    def recorded_path(self, value, relative):
        # Windows output roots came from the driver's resolved absolute CMake
        # paths. Match the full location, never just an executable basename.
        # Linux CTest runs with /build or /consumer mounted at the virtual root.
        if self.win:
            return winpath(value) == winpath(self.win_root+"/"+relative)
        return value == "/"+relative

    def test_artifact(self, stage, test, ctest):
        key = test["name"]
        if stage == "consumer":
            need(key == "relocated_pipeline", "unexpected consumer")
            suffix = "p2_consume"
        else:
            need(stage == "build" and key in CORE, "unexpected core test")
            module, = (s.split("/include/p2/")[0] for s in self.sources
                       if s.endswith("/include/p2/"+key+".hpp"))
            suffix = module+"/test_"+key
        if self.win:
            suffix += ".exe"
        relative = stage+"/"+suffix
        command = test["command"]
        need(isinstance(command, list) and len(command) == 1 and
             self.recorded_path(command[0], relative), "unexpected test executable: "+key)
        working = [v["value"] for v in test["properties"] if v["name"] == "WORKING_DIRECTORY"]
        need(len(working) == 1 and self.recorded_path(working[0], relative.rsplit("/", 1)[0]),
             "unexpected CTest working directory: "+key)
        logged = re.findall(r"(?m)^[ \t]*\d+:[ \t]+Test command:[ \t]+(.+)$", ctest)
        programs = [s.strip() for s in logged]
        programs = [s[1:-1] if s.startswith('"') and s.endswith('"') else s for s in programs]
        need(sum(self.recorded_path(s, relative) for s in programs) == 1,
             "CTest execution path mismatch: "+key)
        # Only the locally derived, known relative name is read on P5.
        return suffix

    def stage(self, stage, folder, expected):
        cache = self.text(folder+"/CMakeCache.txt").replace("\\", "/")
        if stage == "build":
            need("P2_BUILD_SIMULATION:BOOL=OFF" in cache, "CMake configuration")
        else:
            package = re.findall(r"(?m)^P2_DIR:PATH=(.+)$", cache)
            need(len(package) == 1 and self.recorded_path(package[0].strip(), "relocated/lib/cmake/P2"),
                 "wrong relocated package root")
        if not self.win:
            need("PATH=/usr/bin:/bin" in self.log(stage+"-isolation.log"), "Linux isolation")
        build_log = self.log(stage+"-compile.log")+self.log(stage+"-configure.log")
        need(not FORBIDDEN.search(build_log), "unexpected build dependency")
        self.units(stage, folder)
        tests = json.loads(self.log(stage+"-inventory.log"), object_pairs_hook=unique)["tests"]
        ids([t["name"] for t in tests], expected)
        junit(self.log(folder+"/native.xml").encode(), expected)
        ctest = self.log(stage+"-ctest.log")
        need(f"100% tests passed, 0 tests failed out of {len(expected)}" in ctest, "CTest not complete")
        if stage == "consumer":
            lines = [s[3:] for s in ctest.splitlines() if s.startswith(("1: exact\t","1: number\t"))]
            need(lines == self.vector.splitlines(), "CTest and probe output disagree")
        for t in tests:
            key = t["name"]
            suffix = self.test_artifact(stage, t, ctest)
            target = folder+"/"+suffix
            blob = self.data(target)
            need(sha256(blob).hexdigest() == self.report["binaries"][key], "binary changed: "+key)
            dep = self.log(stage+"-deps-"+key+".log")
            if self.win:
                offset = int.from_bytes(blob[60:64],"little")
                need(blob[:2]==b"MZ" and blob[offset:offset+6]==b"PE\0\0\x64\x86","not AMD64 PE")
                imports = re.findall(r"(?im)^\s*(\S+\.dll)\s*$", dep)
            else:
                need(blob[:4]==b"\x7fELF" and blob[18:20]==b"\x3e\0", "not AMD64 ELF")
                imports = re.findall(r"Shared library: \[([^\]]+)\]", dep)
                dep += self.log(stage+"-ldd-"+key+".log")
            need(imports and "not found" not in dep and not FORBIDDEN.search(dep), "dependency: "+key)
            self.imports.update(imports)

    def verify(self, linux=None, *, anchor=None):
        r = self.report = self.obj("result.json")
        target = "windows-native" if self.win else "linux-native"
        need(r["target"] == target and r["executed"] is True and r["native_ctest"] is True
             and r["relocated"] is True, "wrong platform or not executed: "+target)
        self.trio = {k:self.digest(k) for k in TRIO}
        need(r["evidence_schema"] == 2 and r["driver_sha256"] == DRIVER
             and self.trio["sources.json"] == r["inputs"]
             and self.trio["vector.log"] == r["vector_sha256"], "driver/input/vector mismatch")
        need(r["inspected"] == (26 if self.win else 129)
             and r["compiled_units"] == r["dependency_units"] == 81 and r["values"] == 3655
             and r["discrete_values"] == 39 and r["absolute_tolerance"] == 1e-8, "wrong coverage")
        ids(r["tests"], CORE)
        ids(r["external"], CONSUMER)
        ids(r["headers"], {s+".hpp" for s in HEADERS})
        ids(r["binaries"], CORE | CONSUMER)
        if self.win:
            need(linux and not linux.win and self.trio["sources.json"] == linux.trio["sources.json"]
                 and r["comparison_kind"] == "native-windows-vs-linux"
                 and r["isolation"] == "windows-visible-scope" and r["reference_evidence"] ==
                 dict(kind="same-driver-linux", sha256=linux.trio, driver_sha256=DRIVER),
                 "wrong Linux reference for Windows")
            windows_tools(json.loads(self.log("windows-environment.json"), object_pairs_hook=unique), r)
        else:
            need(self.trio["result.json"] == anchor
                 and r["host"].startswith("Linux-") and r["isolation"] == "linux-bwrap"
                 and r["comparison_kind"] == "linux-repeat-only", "Linux result is not pinned to this product record")
        self.vector = self.log("vector.log")
        delta = compare(self.vector, linux.vector if self.win else self.log("vector-repeat.log"))
        need(delta == r["maximum_delta"], "maximum delta differs")
        version = re.match(r"cmake version (\d+)\.(\d+)", r["cmake"])
        need(self.log("compiler.log").splitlines()[0] == r["compiler"] and
             self.log("cmake.log").splitlines()[0] == r["cmake"] and version and
             tuple(map(int, version.groups())) >= (3, 22), "tool version mismatch")
        cmds = self.log("commands.json")
        need("-DP2_BUILD_SIMULATION=OFF" in cmds and "-DCMAKE_CXX_STANDARD=17" in cmds
             and "-DP2_PREFIX=" in cmds and "--install" in cmds and "--output-junit" in cmds
             and ("NMake Makefiles" if self.win else "bwrap") in cmds, "missing build commands")
        if self.win:
            commands = json.loads(cmds)
            configs = [cmd for cmd in commands if cmd[:2] == ["cmake", "-S"] and cmd[3:4] == ["-B"]]
            need(len(configs) == 2, "missing Windows CMake configurations")
            self.win_root = ntpath.dirname(winpath(configs[0][4]))
            need(ntpath.isabs(self.win_root) and ntpath.splitdrive(self.win_root)[0],
                 "missing Windows output root")
            for cmd, src, dst in zip(configs, ("source", "external"), ("build", "consumer")):
                need(winpath(cmd[2]) == self.win_root+"/"+src and winpath(cmd[4]) == self.win_root+"/"+dst
                     and "-DCMAKE_CXX_STANDARD=17" in cmd and "NMake Makefiles" in cmd,
                     "inconsistent Windows CMake roots")
        self.package()
        self.stage("build", self.build, CORE)
        self.stage("consumer", "consumer", CONSUMER)
        need(sorted(self.imports)==r["direct"] and not r["indirect"], "import manifest mismatch")
        need(set(r["evidence_sha256"]) == self.used, "missing or unexpected evidence entries")
        with ZipFile(self.file("reference.zip")) as z:
            ids(z.namelist(), TRIO)
            for item in z.infolist():
                need(item.file_size < 2**22 and sha256(z.read(item)).hexdigest() == self.trio[item.filename],
                     "packaged reference differs")
        return dict(target=target, sha256=self.trio["result.json"], cases=21, consumer=1,
                    dependency_units=81, values=3655, maximum_delta=delta)


def review(linux, windows=None, *, anchor=None):
    first = Review(linux)
    result = {"linux":first.verify(anchor=anchor), "windows":"缺证", "status":"缺少 Windows 原生完整输出"}
    if windows is not None:
        result.update(windows=Review(windows, True).verify(first), status="材料一致，待人工复核原生环境")
    result["limit"] = "不执行回传程序。材料一致性不能证明实际运行平台或整机无 ROS。"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--linux", type=Path, required=True)
    parser.add_argument("--linux-sha256", required=True, help="result.json hash from local record")
    parser.add_argument("--windows", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(review(args.linux, args.windows, anchor=args.linux_sha256), ensure_ascii=False))
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, ArithmeticError, OSError,
            ET.ParseError, BadZipFile, RuntimeError) as err:
        print(json.dumps(dict(status="材料无效", error=str(err)), ensure_ascii=False))
        return 1
    return 0 if args.windows else 2


if __name__ == "__main__":
    raise SystemExit(main())
