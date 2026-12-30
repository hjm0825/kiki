"""Independent install/relocation check. Output must be a new directory outside P2."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import zipfile

PROBES = Path(__file__).resolve().parent
ROOT = PROBES.parents[1]
WINDOWS = os.name == "nt"
ABS_TOL = 1e-8  # SI quantities in this deterministic offline probe only.
BANNED = re.compile(
    r"/opt/ros|(?<!\w)(?:lib)?(?:rcl\w*|ros(?:2(?:_\w*)?)?|roscpp\w*|rospy|rosidl\w*|tf2\w*|nav2\w*|ament\w*|"
    r"ld_planning_msgs|carla_sim_msgs|sta_nav_msgs|txsim\w*)\b", re.IGNORECASE)


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, obj):
    path.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)+"\n").encode("utf-8"))


def materialize(out):
    files = {}
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if (not p.is_file() or rel.parts[0] == "adapters" or PROBES in p.parents
                or (p.name != "CMakeLists.txt" and p.suffix not in (".cpp", ".hpp", ".h", ".cmake", ".in"))):
            continue
        target = out/"source"/rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(p.read_bytes())
        files[rel.as_posix()] = digest(target)
    for source, name in (("test_probe.cpp", "test_probe.cpp"), ("test_consumer.cmake", "CMakeLists.txt")):
        target = out/"external"/name
        target.write_bytes((PROBES/source).read_bytes())
        files["external/"+source] = digest(target)
    write_json(out/"sources.json", files)


def compare_numbers(output, reference):
    values = output.splitlines()
    expected = reference.splitlines()
    check(len(values) == len(expected) > 0, "probe vector length changed")
    largest = 0.
    seen = set()
    for actual, original in zip(values, expected):
        tag, key, value = actual.split("\t")
        ref_tag, ref_key, ref_value = original.split("\t")
        check(key not in seen and (tag,key) == (ref_tag,ref_key), "field identity mismatch: "+key)
        seen.add(key)
        if tag == "number":
            delta = abs(float(value)-float(ref_value))
            check(math.isfinite(delta) and delta <= ABS_TOL, "numerical mismatch: "+key)
            largest = max(largest, delta)
        else:
            check(tag == "exact" and value == ref_value, "discrete mismatch: "+key)
    return largest



# The archived B reference is also the exact reference shipped in E.
# Accept those three bytestrings together, never an arbitrary legacy driver.
B_REFERENCE = {
    "result.json": "da3743b2b7cdbd0bcbfd0ed5f48c348c3ca515e16174b99d2dbc8c9536a21a9f",
    "sources.json": "90378aad9bb5a5a18b68baec50af919d9df93f902ac418b457788ea2c5a02559",
    "vector.log": "b09ab311b58267b7fad61ce4a40206f61b3d3ccc51db66af42851270d8cf9132",
}
CORE_IDS = {"contracts", "mission", "navigation", "operation", "map", "gp",
            "ld", "lp", "validator", "pipeline"}
EXPECTED = {"build": CORE_IDS, "consumer": {"relocated_pipeline"}}


def require_ids(names, expected):
    check(len(names) == len(expected) and set(names) == expected, "different or duplicate test IDs")


def junit_ids(content, expected):
    from xml.etree import ElementTree
    cases = ElementTree.fromstring(content).findall(".//testcase")
    require_ids([case.get("name") for case in cases], expected)
    check(all(case.get("status") == "run" and not any(case.find(k) is not None
              for k in ("skipped", "error", "failure")) for case in cases),
          "non-executed or unsuccessful CTest case")


def check_reference(base, signatures, driver, current_inputs):
    check(base["target"] == "linux-native" and base["executed"] is True,
          "an executed Linux native reference is required")
    check(base["inputs"] == signatures["sources.json"] == current_inputs
          and base["vector_sha256"] == signatures["vector.log"], "reference content mismatch")
    check(base["absolute_tolerance"] == ABS_TOL and base["compiled_units"] == 31
          and base["discrete_values"] == 31 and base["values"] == 3634
          and math.isfinite(base["maximum_delta"]) and 0 <= base["maximum_delta"] <= ABS_TOL,
          "unexpected reference coverage or tolerance")
    require_ids(base["tests"], CORE_IDS)
    require_ids(base["external"], EXPECTED["consumer"])
    if signatures == B_REFERENCE:
        return "archived-linux-B"
    check(base.get("driver_sha256") == driver and base.get("evidence_schema") == 2
          and base.get("isolation") == "linux-bwrap" and base.get("relocated") is True
          and base.get("native_ctest") is True and base.get("dependency_units") == 31,
          "unrecognized or incomplete Linux reference")
    return "same-driver-linux"


def load_reference(folder, out):
    files = {key: (folder/key).read_bytes() for key in B_REFERENCE}
    hashes = {key: hashlib.sha256(data).hexdigest() for key, data in files.items()}
    base = json.loads(files["result.json"])
    kind = check_reference(base, hashes, digest(Path(__file__)), digest(out/"sources.json"))
    vector = files["vector.log"].decode("utf-8")
    compare_numbers(vector, vector)
    return base, vector, dict(kind=kind, sha256=hashes, driver_sha256=base["driver_sha256"])


def check_x64(binary):
    # COFF Machine is independent of Visual Studio's command prompt and locale.
    with binary.open("rb") as stream:
        check(stream.read(2) == b"MZ", "missing PE header")
        stream.seek(60)
        offset = stream.read(4)
        check(len(offset) == 4, "truncated PE header")
        stream.seek(int.from_bytes(offset, "little"))
        check(stream.read(6) == b"PE\x00\x00\x64\x86", "not an AMD64 PE: "+str(binary))


def check_environment(env, visible, prefixes):
    keys = {"AMENT_PREFIX_PATH", "COLCON_PREFIX_PATH", "CATKIN_PREFIX_PATH", "ROS_ROOT"}
    paths = {"PATH", "INCLUDE", "LIB", "LIBPATH", "CMAKE_PREFIX_PATH", "PYTHONPATH"}
    for k, v in env.items():
        k = k.upper()
        check(not v or (not k.startswith("ROS_") and k not in keys
              and (k not in paths or not BANNED.search(v))), "ROS environment: "+k)
    check(not visible and not prefixes, "ROS tools or installation prefix visible")


def windows_evidence():
    import ctypes
    check(sys.platform == "win32" and sys.maxsize > 2**32
          and os.getenv("VSCMD_ARG_TGT_ARCH", "").lower() == "x64",
          "native Windows x64 Python and MSVC developer shell required")
    system = ctypes.create_string_buffer(128)
    ctypes.WinDLL("kernel32").GetNativeSystemInfo(ctypes.byref(system))
    check(int.from_bytes(system.raw[:2], "little") == 9 and
          not hasattr(ctypes.WinDLL("ntdll"), "wine_get_version"), "not native Windows AMD64")
    tools = ("ros2", "roscore", "rospack", "colcon", "ament", "catkin_make")
    roots = [Path(os.environ["SystemDrive"] + "\\"), Path.home()]
    roots += [Path(os.environ[k]) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
              if os.getenv(k)]
    paths = [base / sub for base in roots for sub in
             ("ros", "ros2", "opt/ros", "dev/ros2", "dev/ros2_humble")]
    found = [str(p) for p in paths if p.exists()]
    found += [str(p) for base in roots for p in base.glob("ros2_*") if p.is_dir()]
    check_environment(os.environ, [k for k in tools if shutil.which(k)], found)
    check(not any(os.getenv(k) for k in ("CL", "_CL_", "LINK", "_LINK_")),
          "implicit compiler or linker overrides")
    vc = Path(os.environ["VCToolsInstallDir"]).resolve(strict=True)
    sdk = Path(os.environ["WindowsSdkDir"]).resolve(strict=True)
    version = os.environ["WindowsSDKVersion"].rstrip("\\/")
    check(re.fullmatch(r"\d+\.\d+\.\d+\.\d+", version) and
          vc.name == os.environ["VCToolsVersion"].rstrip("\\/"), "SDK or MSVC version mismatch")
    binaries = {}
    for tool in ("cl", "nmake", "dumpbin", "rc", "mt"):
        path = Path(shutil.which(tool+".exe") or "").resolve(strict=True)
        root = sdk/"bin"/version if tool in ("rc", "mt") else vc/"bin"
        check(path.is_file() and path.is_relative_to(root) and path.parent.name.lower() == "x64",
              "unexpected MSVC/SDK tool: "+tool)
        check_x64(path)
        binaries[tool] = dict(path=str(path), sha256=digest(path))
    inputs = [sdk/"Include"/version/"um/Windows.h", sdk/"Lib"/version/"um/x64/kernel32.lib",
              sdk/"Lib"/version/"ucrt/x64/ucrt.lib", vc/"include/vector", vc/"lib/x64/libcpmt.lib"]
    return dict(system=platform.platform(), native_arch="AMD64", msvc=vc.name, sdk=version,
                tools=binaries, tool_inputs={str(p):digest(p) for p in inputs},
                visible_ros=dict(tools_checked=tools, prefixes_checked=list(map(str, paths)),
                                 detected=False, scope="environment, PATH, standard prefixes only"))


def native_headers(out, build, commands, cl):
    # NMake may consume /showIncludes internally. Replay each recorded compile
    # command with syntax-only /Zs for auditable per-translation-unit traces.
    # Reuse the verified compiler only. Never invoke cmd.exe.
    traces = []
    for i, row in enumerate(commands):
        match = re.fullmatch(r'\s*(?:"([^"]+)"|(\S+))\s+(.+)', row["command"])
        check(match, "missing compiler command")
        exe = match[1] or match[2]
        check(Path(shutil.which(exe) or exe).samefile(cl), "compiler differs from checked MSVC")
        cwd = Path(row["directory"]).resolve(strict=True)
        check(cwd.is_relative_to(out/build), "unexpected compile directory")
        cmd = '"'+cl+'" '+match[3]+' /Zs /showIncludes'
        proc = subprocess.run(cmd, executable=cl, cwd=cwd, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, env=dict(os.environ, VSLANG="1033"))
        log = out/f"{build}-headers-{i:02}.log"
        log.write_bytes(proc.stdout)
        text = proc.stdout.decode("mbcs", errors="replace")
        includes = [s.strip() for s in re.findall(r"(?im)^\s*Note: including file:[ \t]*(.+)$", text)]
        check(proc.returncode == 0 and includes and not BANNED.search(text),
              "missing or forbidden compiler dependency trace: "+log.name)
        headers = [Path(p).resolve(strict=True) for p in includes]
        root = out/("relocated" if build == "consumer" else "source")
        check(any(p.is_relative_to(root) and p.parent.name == "p2" for p in headers),
              "no checked P2 headers: "+log.name)
        traces.append(dict(file=row["file"], command=cmd, cwd=str(cwd), log=log.name,
                           sha256=digest(log), includes=sorted({str(p) for p in headers})))
    write_json(out/(build+"-headers.json"), traces)
    return len(traces)


class Check:
    def __init__(self, out, mingw):
        self.out, self.mingw = out, mingw
        self.logs = []
        self.consumer = False
        self.platform = "windows-native" if WINDOWS else ("windows-cross" if mingw else "linux-native")
        self.dependency_units = 0
        self.windows = None
        if WINDOWS:
            check(not mingw and sys.version_info >= (3, 10), "use native Python 3.10+")
            self.windows = windows_evidence()
        else:
            check(sys.platform.startswith("linux") and shutil.which("bwrap"), "Linux bubblewrap required")
        check(out != ROOT and ROOT not in out.parents, "choose a build path outside P2")
        out.mkdir(parents=True, exist_ok=False)
        for name in ("source", "external", "build", "prefix", "consumer"):
            (out/name).mkdir()
        materialize(out)
        if WINDOWS:
            write_json(out/"windows-environment.json", self.windows)
        self.direct, self.transitive = set(), set()
        self.compilation_units = 0
        self.binaries = {}

    def path(self, name):
        return (self.out/name).as_posix() if WINDOWS else "/"+name

    def isolate(self):
        if WINDOWS:
            return []
        path = ("/cross/usr/bin:" if self.mingw else "") + "/usr/bin:/bin"
        cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
               "--setenv", "HOME", "/tmp", "--setenv", "PATH", path, "--setenv", "LANG", "C.UTF-8",
               "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
               "--symlink", "usr/lib64", "/lib64", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp"]
        # Mount only the native compiler, its headers/libraries and CMake tooling.
        for directory in ("/usr/include", "/usr/lib/gcc", "/usr/lib/x86_64-linux-gnu", "/usr/lib64",
                          *(str(p) for p in Path("/usr/share").glob("cmake-*") if p.is_dir())):
            cmd.extend(["--ro-bind", directory, directory])
        for name in ("sh bash env cmake ctest cc c++ g++ gcc ar as nm ld make gmake ranlib readelf "
                     "ldd awk cat sed grep uname mkdir touch").split():
            cmd.extend(["--ro-bind", "/usr/bin/"+name, "/usr/bin/"+name])
        if self.mingw:
            cmd.extend(["--ro-bind", str(self.mingw), "/cross"])
        names = ("external", "relocated", "consumer") if self.consumer else ("source", "build", "prefix")
        for name in names:
            flag = "--bind" if name in ("build", "consumer", "prefix") else "--ro-bind"
            cmd.extend([flag, str(self.out/name), "/"+name])
        return cmd + ["--"]

    def run(self, key, *args):
        command = self.isolate()+list(args)
        self.logs.append(command)
        write_json(self.out/"commands.json", self.logs)
        result = subprocess.run(command, cwd=self.out, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (self.out/(key+".log")).write_bytes(result.stdout)
        text = result.stdout.decode("utf-8", errors="replace")
        if result.returncode:
            raise RuntimeError(f"{key} failed ({result.returncode})\n{text[-4000:]}")
        return text

    def configure(self, source, build, extra):
        flags = ["-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_CXX_STANDARD=17",
                 "-DCMAKE_CXX_STANDARD_REQUIRED=ON", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"]
        if self.mingw:
            flags += ["-DCMAKE_SYSTEM_NAME=Windows", "-DCMAKE_SYSTEM_PROCESSOR=x86_64",
                      "-DCMAKE_CXX_COMPILER=/cross/usr/bin/x86_64-w64-mingw32-g++-posix",
                      "-DCMAKE_RC_COMPILER=/cross/usr/bin/x86_64-w64-mingw32-windres"]
        if WINDOWS:
            flags += ["-G", "NMake Makefiles", "-DCMAKE_CXX_FLAGS=/EHsc /showIncludes /utf-8"]
        else:
            suffix = " && test ! -e /source && test ! -e /build && test ! -e /prefix" if self.consumer else ""
            self.run(build+"-isolation", "/bin/sh", "-ec",
                     "test ! -e /opt/ros && test ! -e /home && test ! -e /usr/include/rclcpp"
                     " && ! command -v ros2 && ! command -v colcon" + suffix + " && env")
        self.run(build+"-configure", "cmake", "-S", self.path(source), "-B", self.path(build), *flags, *extra)
        self.run(build+"-compile", "cmake", "--build", self.path(build), "--parallel", "2", "--verbose")
        inventory = self.run(build+"-inventory", "ctest", "--test-dir", self.path(build), "--show-only=json-v1")
        entries = json.loads(inventory)["tests"]
        require_ids([t["name"] for t in entries], EXPECTED[build])
        if not self.mingw:
            self.run(build+"-ctest", "ctest", "--test-dir", self.path(build), "-V",
                     "--output-on-failure", "--output-junit", self.path(build)+"/native.xml")
            junit_ids((self.out/build/"native.xml").read_bytes(), EXPECTED[build])
        return entries

    def audit(self, build, tests):
        root = self.out/build
        pattern = "*.obj.d" if self.mingw else "*.o.d"
        data = [p.read_text(errors="replace") for p in root.rglob(pattern)]
        commands = (root/"compile_commands.json").read_text(encoding="utf-8")
        units = len(json.loads(commands))
        check(units > 0, "empty compilation database")
        if WINDOWS:
            count = native_headers(self.out, build, json.loads(commands), self.windows["tools"]["cl"]["path"])
        else:
            count = len(data)
        check(count == units, "compiler dependency traces incomplete")
        self.dependency_units += count
        self.compilation_units += units
        data.extend([commands, (self.out/(build+"-compile.log")).read_text(errors="replace")])
        for test in tests:
            program = test["command"][0]
            artifact = Path(program) if WINDOWS else self.out/program.lstrip("/")
            if WINDOWS:
                check(artifact.resolve(strict=True).is_relative_to(root), "test outside build tree")
                check_x64(artifact)
            self.binaries[test["name"]] = digest(artifact)
            inspector = (["dumpbin", "/DEPENDENTS"] if WINDOWS else
                         ["x86_64-w64-mingw32-objdump", "-p"] if self.mingw else ["readelf", "-d"])
            info = self.run(build+"-deps-"+test["name"], *inspector, program)
            data.append(info)
            if self.mingw:
                check("file format pei-x86-64" in info, "wrong cross target")
                self.direct.update(re.findall(r"DLL Name:\s*(\S+)", info))
            elif WINDOWS:
                imports = re.findall(r"(?im)^\s*(\S+\.dll)\s*$", info)
                check(imports, "empty dumpbin imports for "+program)
                self.direct.update(imports)
            else:
                self.direct.update(re.findall(r"Shared library: \[([^\]]+)\]", info))
                resolved = self.run(build+"-ldd-"+test["name"], "ldd", program)
                check("not found" not in resolved, "unresolved runtime dependency")
                data.append(resolved)
        for item in data:
            match = BANNED.search(item)
            check(not match, "forbidden dependency: "+(match.group() if match else ""))
        return len(data)

    def imported_dlls(self):
        # Read PE imports recursively for the supplied runtime. Do not execute a cross target.
        libs = {p.name.lower(): p for p in self.mingw.rglob("*.dll")}
        seen = set()
        pending = list(self.direct)
        while pending:
            name = pending.pop().lower()
            if name in seen:
                continue
            seen.add(name)
            if name in ("kernel32.dll", "msvcrt.dll"):
                continue
            check(name in libs, "missing runtime library: "+name)
            path = "/cross/"+libs[name].relative_to(self.mingw).as_posix()
            info = self.run("imports-"+name, "x86_64-w64-mingw32-objdump", "-p", path)
            for dependency in re.findall(r"DLL Name:\s*(\S+)", info):
                check(not BANNED.search(dependency), "forbidden runtime: "+dependency)
                self.transitive.add(dependency)
                pending.append(dependency)

    def execute(self, reference):
        check(not WINDOWS or reference is not None, "Windows requires a Linux reference")
        if reference:
            base, vector, reference_evidence = load_reference(reference, self.out)
        cmake = self.run("cmake", "cmake", "--version").splitlines()[0]
        check(tuple(map(int, cmake.split()[2].split(".")[:2])) >= (3, 22), "CMake 3.22+ required")
        if WINDOWS:
            compiler = self.run("compiler", self.windows["tools"]["cl"]["path"], "/?").splitlines()[0]
            check("x64" in compiler.lower(), "MSVC does not report an x64 target")
        else:
            compiler = self.run("compiler", "x86_64-w64-mingw32-g++-posix" if self.mingw else "g++",
                                "--version").splitlines()[0]
        tests = self.configure("source", "build",
                               ["-DBUILD_TESTING=ON", "-DP2_BUILD_SIMULATION=OFF",
                                "-DCMAKE_INSTALL_LIBDIR=lib", "-DCMAKE_INSTALL_PREFIX="+self.path("prefix")])
        count = self.audit("build", tests)
        self.run("install", "cmake", "--install", self.path("build"))
        prefix = self.out/"relocated"
        (self.out/"prefix").rename(prefix)
        headers = sorted(p.name for p in (prefix/"include/p2").glob("*.hpp"))
        check(len(headers) >= 10, "incomplete installation")
        for p in prefix.rglob("*"):
            if p.suffix not in (".hpp", ".cmake"):
                continue
            text = p.read_text()
            check(not BANNED.search(text), "forbidden export dependency: "+str(p))
            for old in ("source","build","prefix"):
                check(self.path(old)+"/" not in text, "non-relocatable export: "+str(p))
        if WINDOWS:
            # The native consumer cannot resolve the source or build paths of the former package.
            for directory in ("source", "build"):
                (self.out/directory).rename(self.out/("retained-"+directory))
        check(not (self.out/"prefix").exists() and prefix.is_dir(), "installation was not moved")
        self.consumer = True
        external = self.configure("external", "consumer", ["-DP2_PREFIX="+self.path("relocated")])
        count += self.audit("consumer", external)
        check(self.direct, "no direct dependencies identified")
        if self.mingw:
            self.imported_dlls()
        names = [t["name"] for t in tests]
        report = dict(target=self.platform, host=platform.platform(), cmake=cmake, compiler=compiler,
                      inputs=digest(self.out/"sources.json"), headers=headers, tests=names,
                      external=[t["name"] for t in external], inspected=count,
                      compiled_units=self.compilation_units, direct=sorted(self.direct),
                      indirect=sorted(self.transitive-self.direct), binaries=self.binaries,
                      driver_sha256=digest(Path(__file__)), executed=not self.mingw, absolute_tolerance=ABS_TOL)
        check(self.compilation_units == self.dependency_units == 31 and len(headers) == 10,
              "unexpected MVP translation-unit or public header count")
        report.update(evidence_schema=2, native_ctest=not self.mingw, relocated=True,
                      dependency_units=self.dependency_units,
                      isolation="windows-visible-scope" if WINDOWS else "linux-bwrap")
        if WINDOWS:
            report["windows"] = self.windows
        if reference:
            report["reference_evidence"] = reference_evidence
            report["comparison_kind"] = ("native-windows-vs-linux" if WINDOWS else
                                         "cross-build-only" if self.mingw else "linux-repeat-only")
            for k in ("headers","absolute_tolerance","inputs","compiled_units"):
                check(report[k]==base[k], "different reference: "+k)
        if not self.mingw:
            result = self.run("vector", external[0]["command"][0])
            report["reference"] = str(reference) if reference else "repeated native probe"
            other = vector if reference else self.run("vector-repeat", external[0]["command"][0])
            report["maximum_delta"] = compare_numbers(result, other)
            report["values"] = len(result.splitlines())
            report["discrete_values"] = sum(line.startswith("exact\t") for line in result.splitlines())
            report["vector_sha256"] = digest(self.out/"vector.log")
            check(report["values"] == 3634 and report["discrete_values"] == 31,
                  "incomplete probe vector")
        evidence = [p for p in self.out.iterdir() if p.is_file() and p.suffix in (".json", ".log")]
        if not self.mingw:
            evidence.extend([self.out/("retained-build" if WINDOWS else "build")/"native.xml",
                             self.out/"consumer/native.xml"])
        report["evidence_sha256"] = {p.relative_to(self.out).as_posix():digest(p) for p in evidence}
        write_json(self.out/"result.json", report)
        if not self.mingw:
            with zipfile.ZipFile(self.out/"reference.zip", "x", zipfile.ZIP_DEFLATED) as archive:
                for name in ("result.json", "sources.json", "vector.log"):
                    archive.write(self.out/name, name)
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mingw", type=Path, help="private extracted toolchain root, build only")
    parser.add_argument("--reference", type=Path, help="native result directory with vector.log")
    options = parser.parse_args()
    if WINDOWS and not options.reference:
        parser.error("native Windows requires the matching Linux reference directory")
    Check(options.output.resolve(), options.mingw and options.mingw.resolve()).execute(options.reference)
