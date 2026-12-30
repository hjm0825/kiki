"""Pure evidence checks. No subprocess, build, ROS or filesystem writes."""

from io import BytesIO
from pathlib import Path
import importlib.util
import unittest

spec = importlib.util.spec_from_file_location("portable_driver", Path(__file__).with_name("test_portable.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class Evidence(unittest.TestCase):
    def setUp(self):
        self.hashes = dict(p.B_REFERENCE)
        self.base = dict(target="linux-native", executed=True, compiled_units=31, values=3634,
                         discrete_values=31, maximum_delta=0., absolute_tolerance=1e-8,
                         inputs=self.hashes["sources.json"], vector_sha256=self.hashes["vector.log"],
                         tests=sorted(p.CORE_IDS), external=["relocated_pipeline"])

    def reference(self):
        return p.check_reference(self.base, self.hashes, "current-driver", self.hashes["sources.json"])

    def test_legacy_linux_exception_is_byte_bound(self):
        self.assertEqual(self.reference(), "archived-linux-B")
        for key in p.B_REFERENCE:
            with self.subTest(key=key):
                self.hashes = dict(p.B_REFERENCE, **{key: "tampered"})
                with self.assertRaises(RuntimeError):
                    self.reference()

    def test_windows_cross_wine_or_same_platform_reference_cannot_qualify(self):
        for target in ("windows-cross", "windows-native", "wine", ""):
            self.base["target"] = target
            with self.assertRaises(RuntimeError):
                self.reference()
        self.base["target"] = "linux-native"
        for flag in (False, 1, "true"):
            self.base["executed"] = flag
            with self.assertRaises(RuntimeError):
                self.reference()

    def test_new_linux_reference_requires_dependency_and_execution_proofs(self):
        self.hashes["result.json"] = "current"
        self.base.update(driver_sha256="current-driver", isolation="linux-bwrap",
                         native_ctest=True, relocated=True, dependency_units=31, evidence_schema=2)
        self.assertEqual(self.reference(), "same-driver-linux")
        for field, val in (("relocated", False), ("dependency_units", 30), ("native_ctest", False),
                           ("driver_sha256", "other"), ("absolute_tolerance", .1), ("values", 3633),
                           ("maximum_delta", float("nan")), ("inputs", "other"), ("external", [])):
            old = self.base[field]
            self.base[field] = val
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                self.reference()
            self.base[field] = old

    def test_runtime_ids_and_junit(self):
        xml = '<testsuite><testcase name="a" status="run"/></testsuite>'
        p.junit_ids(xml, {"a"})
        for source in (xml.replace("run", "notrun"), xml.replace('name="a"', 'name="b"'),
                       xml.replace("/>", "><skipped/></testcase>"),
                       xml.replace("/>", "><failure/></testcase>")):
            with self.assertRaises(RuntimeError):
                p.junit_ids(source, {"a"})
        with self.assertRaises(RuntimeError):
            p.require_ids(["a", "a"], {"a"})

    def test_ros_path_environment_and_footprints(self):
        p.check_environment({"Path": r"C:\Windows\system32"}, [], [])
        for env, tools, installs in (({"PATH": r"C:\dev\ros2_humble\bin"}, [], []),
                                     ({"Include": r"D:\x\rclcpp\include"}, [], []),
                                     ({"ROS_VERSION": "2"}, [], []), ({"AMENT_PREFIX_PATH": "x"}, [], []),
                                     ({}, ["ros2"], []), ({}, [], [r"C:\opt\ros"])):
            with self.assertRaises(RuntimeError):
                p.check_environment(env, tools, installs)

    def test_x64_header_independent_of_shell(self):
        class Binary:
            def __init__(self, data):
                self.data = data

            def open(self, mode):
                return BytesIO(self.data)

        data = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\x00\x00"
        p.check_x64(Binary(data + b"\x64\x86"))
        for bad in (b"", b"MZ", data + b"\x4c\x01", data + b"\x64\xaa"):
            with self.assertRaises(RuntimeError):
                p.check_x64(Binary(bad))

    def test_vectors_are_typed_and_no_discrete_tolerance(self):
        good = "exact\tstate\tstop\nnumber\tspeed\t0.1\n"
        self.assertEqual(p.compare_numbers(good, good), 0.)
        for bad in (good.replace("stop", "run"), good.replace("0.1", "nan"),
                    good.replace("0.1", "0.101"), good.replace("speed", "state")):
            with self.assertRaises(RuntimeError):
                p.compare_numbers(bad, good)


if __name__ == "__main__":
    unittest.main()
