"""Run from this directory with P2_PRODUCT_LINUX set to the new Linux output and P2_PRODUCT_SHA256 to its signed-off hash.
The tests only read existing artifacts and mutate copies in memory.
"""

import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

if __package__:
    from . import review_native as audit
else:
    import review_native as audit


class Rules(unittest.TestCase):
    def test_junit_rejects_skips_failures_missing_or_duplicate_ids(self):
        case = '<testcase name="a" status="run"/>'
        for block in ("", case+case, case.replace("run", "notrun"),
                      case.replace("/>", "><failure/></testcase>"),
                      case.replace("/>", "><skipped/></testcase>")):
            with self.assertRaises(ValueError):
                audit.junit(('<testsuite tests="1">'+block+'</testsuite>').encode(), {"a"})

    def test_windows_tools_cannot_be_inferred_from_claim(self):
        for env in (dict(visible_ros={}, system="Linux", native_arch="AMD64"),
                    dict(visible_ros={}, system="Windows-11", native_arch="ARM64"),
                    dict(visible_ros={"detected":True}, system="Windows-11", native_arch="AMD64")):
            report = dict(windows=env, host=env["system"], compiler="x64")
            with self.assertRaises(ValueError):
                audit.windows_tools(env, report)

    def test_no_ambiguous_metadata_or_escaped_paths(self):
        with self.assertRaises(ValueError):
            json.loads('{"executed":false,"executed":true}', object_pairs_hook=audit.unique)
        for name in ("/etc/passwd", "../result.json"):
            with self.assertRaises(ValueError):
                audit.Review(".").file(name)


class TestInventoryPaths(unittest.TestCase):
    """Synthetic CTest strings only. No Windows run is inferred."""

    def setUp(self):
        self.reviewer = audit.Review(".", windows=True)
        self.reviewer.win_root = "c:/my run"
        self.reviewer.sources = {"core/lp/include/p2/validator.hpp": ""}
        self.cwd = r"C:\My Run\build\core\lp"
        self.exe = self.cwd+r"\test_validator.exe"
        self.row = dict(name="validator", command=[self.exe],
                        properties=[dict(name="WORKING_DIRECTORY", value=self.cwd)])
        self.log = '9: Test command: "'+self.exe+'"\r\n'

    def check(self):
        return self.reviewer.test_artifact("build", self.row, self.log)

    def test_canonical_core_and_consumer_locations(self):
        self.row["command"] = [r"\\?\C:\MY RUN\build\core\lp\test_validator.exe"]
        self.assertEqual(self.check(), "core/lp/test_validator.exe")
        row = dict(name="relocated_pipeline", command=["C:/My Run/consumer/p2_consume.exe"],
                   properties=[dict(name="WORKING_DIRECTORY", value="c:/My Run/consumer")])
        log = '1: Test command: "C:\\My Run\\consumer\\p2_consume.exe"\n'
        self.assertEqual(self.reviewer.test_artifact("consumer", row, log), "p2_consume.exe")
        self.assertFalse(self.reviewer.recorded_path("d:/My Run/relocated/lib/cmake/P2",
                                                     "relocated/lib/cmake/P2"))

    def test_same_basename_another_root_or_module(self):
        for command in ([self.exe.replace("C:", "D:")], [self.exe.replace("My Run", "My Copy")],
                        [self.exe.replace("My Run", "MYCOPY~1")], [self.exe.replace("lp", "gp")],
                        [self.exe, "--unused"], [], [r"build\core\lp\test_validator.exe"]):
            with self.subTest(command=command), patch.dict(self.row, command=command):
                with self.assertRaisesRegex(ValueError, "unexpected test executable"):
                    self.check()

    def test_working_directory_and_verbose_execution(self):
        for properties in ([], self.row["properties"]*2,
                           [dict(name="WORKING_DIRECTORY", value=r"D:\My Run\build\core\lp")]):
            with patch.dict(self.row, properties=properties), self.assertRaisesRegex(ValueError, "working directory"):
                self.check()
        for log in ("", self.log*2, self.log.replace("C:", "D:"), self.log.replace("lp", "gp")):
            with self.subTest(log=log), self.assertRaisesRegex(ValueError, "execution path mismatch"):
                self.reviewer.test_artifact("build", self.row, log)

    def test_linux_mounted_directory_has_no_host_prefix(self):
        reviewer = audit.Review(".")
        row = dict(name="relocated_pipeline", command=["/consumer/p2_consume"],
                   properties=[dict(name="WORKING_DIRECTORY", value="/consumer")])
        log = "1: Test command: /consumer/p2_consume\n"
        self.assertEqual(reviewer.test_artifact("consumer", row, log), "p2_consume")
        row["command"] = ["/other/consumer/p2_consume"]
        with self.assertRaisesRegex(ValueError, "unexpected test executable"):
            reviewer.test_artifact("consumer", row, log)


class MsvcTrace(unittest.TestCase):
    """Only strings from the frozen driver's format. No Windows execution."""

    def setUp(self):
        self.root = "c:/my run"
        self.cl = r"C:\Program Files\MSVC\bin\Hostx64\x64\cl.exe"
        self.args = r'/nologo /TP -std:c++17 /I"C:\My Run\relocated\include" /Fofoo.cpp.obj -c "C:\My Run\consumer\header_gp.cpp"'
        self.row = dict(directory="C:/My Run/consumer/", file="C:/My Run/consumer/header_gp.cpp",
                        command='"'+self.cl+'" '+self.args)
        self.header = r"C:\My Run\relocated\include\p2\gp.hpp"
        self.trace = dict(cwd=r"c:\MY RUN\consumer", file=self.row["file"], includes=[self.header],
                          command=self.row["command"]+" /Zs /showIncludes")
        self.log = "Note: including file:   "+self.header+"\r\n"

    def check(self):
        audit.msvc_trace("consumer", self.root, self.cl, self.row, self.trace, self.log)

    def test_windows_paths_and_unchanged_argument_tail(self):
        for compiler in ('"'+self.cl+'"', "cl", "CL.EXE", r'C:\PROGRA~1\MSVC\bin\Hostx64\x64\cl.exe'):
            with self.subTest(compiler=compiler):
                self.row["command"] = compiler+" "+self.args
                self.trace["cwd"] = r"\\?\C:\My Run\consumer\."
                self.check()
        self.assertEqual(audit.winpath(r"\\?\UNC\HOST\Share\Folder"), "//host/share/folder")
        self.row["command"] = 'cl.exe /std:c++17 /c .\\header_gp.cpp'
        self.trace["command"] = '"'+self.cl+'" /std:c++17 /c .\\header_gp.cpp /Zs /showIncludes'
        self.check()

    def test_database_trace_and_root_disagreements(self):
        for where, field, value in (
                (self.row, "command", self.row["command"].replace("17", "20")),
                (self.row, "command", self.row["command"].replace("relocated", "elsewhere")),
                (self.row, "command", self.row["command"].replace("MSVC", "other")),
                (self.trace, "command", self.trace["command"]+" /Dother"),
                (self.trace, "command", self.trace["command"].replace("cl.exe", "other.exe")),
                (self.row, "directory", "C:/other/consumer"),
                (self.trace, "cwd", "C:/other/consumer"),
                (self.trace, "file", "C:/My Run/consumer/header_lp.cpp"),
                (self.trace, "includes", [r"D:\other\relocated\include\p2\gp.hpp"])):
            with self.subTest(field=field, value=value), patch.dict(where, {field:value}), self.assertRaises(ValueError):
                self.check()

    def test_matching_commands_with_incorrect_input_or_standard(self):
        for args in (self.args.replace("header_gp", "header_lp"), self.args.replace("c++17", "c++14"),
                     self.args.replace("-std:c++17", ""), self.args+" /std:c++20"):
            self.row["command"] = "cl "+args
            self.trace["command"] = '"'+self.cl+'" '+args+" /Zs /showIncludes"
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.check()

    def test_core_source_relative_to_subdirectory(self):
        source = self.root+"/source/core/lp/lp.cpp"
        args = r'-std:c++17 -c ..\..\..\source\core\lp\lp.cpp'
        row = dict(directory=self.root+"/build/core/lp", file=source, command="cl.exe "+args)
        inc = self.root+"/source/core/lp/include/p2/lp.hpp"
        trace = dict(cwd=row["directory"], file=source, includes=[inc],
                     command='"'+self.cl+'" '+args+' /Zs /showIncludes')
        audit.msvc_trace("build", self.root, self.cl, row, trace, "Note: including file: "+inc)
        with self.assertRaises(ValueError):
            audit.msvc_trace("build", self.root, self.cl, row, trace,
                             "Note: including file: "+inc.replace(self.root, "d:/other"))

    def test_consumer_database_and_index_are_bound(self):
        reviewer = audit.Review(".", windows=True)
        reviewer.win_root = self.root
        reviewer.report = {"windows":{"tools":{"cl":{"path":self.cl}}}}
        db, traces, logs = [], [], {}
        for i, name in enumerate([*sorted(audit.HEADERS), "test_probe"]):
            unit = "/external/test_probe.cpp" if name == "test_probe" else "/consumer/header_"+name+".cpp"
            header = "pipeline" if name == "test_probe" else name
            inc = self.root+"/relocated/include/p2/"+header+".hpp"
            source = self.root+unit
            args = '-std:c++17 -c "'+source+'"'
            db.append(dict(file=source, command='cl '+args, directory=self.row["directory"]))
            key = f"consumer-headers-{i:02}.log"
            logs[key] = ("Note: including file: "+inc+"\n").encode()
            traces.append(dict(file=source, cwd=self.trace["cwd"], includes=[inc], log=key,
                               command='"'+self.cl+'" '+args+' /Zs /showIncludes',
                               sha256=audit.sha256(logs[key]).hexdigest()))
        logs["consumer-headers.json"] = json.dumps(traces).encode()
        reviewer.report["evidence_sha256"] = {k:audit.sha256(v).hexdigest() for k,v in logs.items()}
        logs["consumer/compile_commands.json"] = json.dumps(db).encode()
        with patch.object(reviewer, "data", logs.__getitem__):
            reviewer.units("consumer", "consumer")
            db[0]["command"] += " /DUNRECORDED"
            logs["consumer/compile_commands.json"] = json.dumps(db).encode()
            with self.assertRaisesRegex(ValueError, "MSVC replay mismatch"):
                reviewer.units("consumer", "consumer")

    def test_single_header_even_if_other_p2_headers_are_present(self):
        self.log = self.log.replace("gp.hpp", "contracts.hpp")
        with self.assertRaises(ValueError):
            self.check()
        self.trace["includes"] = [self.header.replace("gp.hpp", "contracts.hpp")]
        with self.assertRaises(ValueError):
            self.check()


@unittest.skipUnless(os.getenv("P2_PRODUCT_LINUX"), "set P2_PRODUCT_LINUX to the frozen Linux output")
class Recorded(unittest.TestCase):
    def setUp(self):
        self.base = Path(os.environ["P2_PRODUCT_LINUX"])

        self.anchor = os.environ["P2_PRODUCT_SHA256"]

    def test_frozen_linux_build(self):
        result = audit.Review(self.base).verify(anchor=self.anchor)
        self.assertEqual((result["cases"], result["consumer"], result["dependency_units"],
                          result["values"], result["maximum_delta"]), (21, 1, 81, 3655, 0.0))
        for bad in (None, "", "0"*64):
            with self.assertRaises(ValueError):
                audit.Review(self.base).verify(anchor=bad)

    def test_linux_missing_windows_is_not_success(self):
        result = audit.review(self.base, anchor=self.anchor)
        self.assertEqual(result["linux"]["dependency_units"], 81)
        self.assertEqual(result["linux"]["values"], 3655)
        self.assertEqual(result["windows"], "缺证")

    def test_same_platform_and_cross_are_ineligible(self):
        for invalid in (self.base,):
            with self.subTest(target=invalid), self.assertRaisesRegex(ValueError, "wrong platform"):
                audit.review(self.base, invalid, anchor=self.anchor)

    def test_read_only_corruption_of_real_evidence(self):
        for name in ("result.json", "build/native.xml", "source/contracts/contracts.cpp",
                     "build-ctest.log", "consumer-ctest.log", "build-deps-lp.log", "commands.json",
                     "vector.log", "relocated/include/p2/map.hpp", "relocated/lib/libp2_gp.a",
                     "consumer/p2_consume"):
            review = audit.Review(self.base)
            reader = review.data
            def corrupt(key):
                return reader(key) + (b" " if key == name else b"")
            with self.subTest(name=name), patch.object(review, "data", corrupt), self.assertRaises(ValueError):
                review.verify(anchor=self.anchor)

    def test_partial_dependency_record_is_rejected(self):
        review = audit.Review(self.base)
        reader = review.data
        with patch.object(review, "data", lambda key: b"incomplete" if key.endswith(".o.d") else reader(key)):
            with self.assertRaisesRegex(ValueError, "invalid GCC dependencies"):
                review.verify(anchor=self.anchor)

    def test_probe_discrete_numeric_order_and_counts(self):
        original = (self.base/"vector.log").read_text()
        lines = original.splitlines()
        self.assertEqual(audit.compare(original, original), 0.)
        for tag, val in (("number","nan"),("number","inf"),("number","1e6"),("exact","wrong")):
            i = next(i for i,v in enumerate(lines) if v.startswith(tag+"\t"))
            changed = lines.copy()
            changed[i] = changed[i].rsplit("\t", 1)[0]+"\t"+val
            with self.assertRaises(ValueError):
                audit.compare("\n".join(changed), original)
        for changed in (lines[:-1], lines[::-1]):
            with self.assertRaises(ValueError):
                audit.compare("\n".join(changed), original)


if __name__ == "__main__":
    unittest.main()
