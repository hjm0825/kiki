#!/usr/bin/env python3
"""Repeatable GP outputs must not remove source, input DEBs or other packages."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('package_gp', Path(__file__).with_name('package_gp.py'))
packaging = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packaging)


class PackagingBoundaryTest(unittest.TestCase):
    tool = Path(__file__).with_name('package_gp.py')

    def invoke(self, *args, mode='OFF'):
        env = dict(os.environ, ENABLE_MODULE_DIAGNOSTICS=mode, ROS_DISTRO='humble')
        return subprocess.run([sys.executable, str(self.tool), *map(str, args)],
                              env=env, capture_output=True, text=True, timeout=10)

    def test_invalid_mode_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'release'
            result = self.invoke('--output-root', out, mode='INVALID')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('must be ON or OFF', result.stderr)
            self.assertFalse(out.exists())

    def test_version_mismatch_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'release'
            result = self.invoke('999.0.0', '--output-root', out)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('differs from GP package.xml', result.stderr)
            self.assertFalse(out.exists())

    def test_existing_output_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            sentinel = out / 'previous-release'
            sentinel.write_bytes(b'keep previous evidence\x00')
            result = self.invoke('--output-root', out)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(sentinel.read_bytes(), b'keep previous evidence\x00')
            self.assertEqual(list(out.iterdir()), [sentinel])

    def test_output_cannot_replace_source(self):
        source = self.tool.resolve().parents[1]
        result = self.invoke('--output-root', source)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('must not be inside GP source', result.stderr)
        self.assertTrue((source / 'package.xml').is_file())

    def test_legacy_filename_and_default_workspace_layout(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            source = workspace / 'src/planning/global_path_planner/route_planner'
            source.mkdir(parents=True)
            for mode in ('OFF', 'ON'):
                work, products, deb, archive = packaging.output_layout(
                    source, None, mode, '3.0.3', 'jammy', 'arm64')
                self.assertEqual(products, workspace / 'build_out')
                self.assertEqual(work, products / ('gp-r1.3-' + mode.lower()))
                self.assertEqual(deb, products / 'debs/ros-humble-leador-route-planner-3.0.3_jammy_arm64.deb')
                self.assertEqual(archive, products / 'pkg_release/route_planner_3.0.3.tar.gz')

    def test_repeat_rebuild_only_removes_owned_work(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp) / 'gp'
            lock = packaging.prepare_output(work, work, True, [])
            lock.close()
            for name in packaging.WORK_DIRECTORIES:
                (work / name).mkdir()
                (work / name / 'old').write_text('replace')
            (work / 'debs').mkdir()
            keep = work / 'debs/other-package.deb'
            keep.write_text('keep')
            lock = packaging.prepare_output(work, work, True, [])
            self.addCleanup(lock.close)
            self.assertTrue(all(not (work / name).exists() for name in packaging.WORK_DIRECTORIES))
            self.assertEqual(keep.read_text(), 'keep')

    def test_existing_default_legacy_output_can_be_rebuilt(self):
        with tempfile.TemporaryDirectory() as temp:
            products = Path(temp)
            work = products / 'gp-r1.3-off'
            (work / 'log').mkdir(parents=True)
            (work / 'log/old').write_text('replace')
            lock = packaging.prepare_output(work, products, False, [])
            self.addCleanup(lock.close)
            self.assertFalse((work / 'log').exists())

    def test_cleanup_cannot_remove_dependency_input(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work / 'dependencies').mkdir()
            deb = work / 'dependencies/input.deb'
            deb.write_text('keep')
            with self.assertRaisesRegex(ValueError, 'cleanup directory'):
                packaging.prepare_output(work, work, False, [deb])
            self.assertEqual(deb.read_text(), 'keep')

    def test_symlink_cleanup_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            work = root / 'gp'
            work.mkdir()
            asset = root / 'other'
            asset.mkdir()
            (asset / 'keep').write_text('keep')
            (work / 'log').symlink_to(asset, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'symlinks'):
                packaging.prepare_output(work, work, False, [])
            self.assertEqual((asset / 'keep').read_text(), 'keep')

    def test_source_ancestor_and_symlink_release_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'ws/src/gp/route_planner'
            source.mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, 'contain GP source'):
                packaging.output_layout(source, root / 'ws', 'OFF', '3.0.3', 'jammy', 'amd64')
            (root / 'ws/build_out').mkdir()
            (root / 'ws/build_out/debs').symlink_to(root, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'symlinks'):
                packaging.output_layout(source, None, 'OFF', '3.0.3', 'jammy', 'amd64')

    def test_concurrent_build_rejected_before_cleanup(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp) / 'gp'
            lock = packaging.prepare_output(work, work, True, [])
            self.addCleanup(lock.close)
            (work / 'build').mkdir()
            keep = work / 'build/active'
            keep.write_text('keep')
            with self.assertRaisesRegex(ValueError, 'Another GP build'):
                packaging.prepare_output(work, work, True, [])
            self.assertEqual(keep.read_text(), 'keep')

    def test_default_and_explicit_same_work_directory_share_lock(self):
        with tempfile.TemporaryDirectory() as temp:
            products = Path(temp)
            work = products / 'gp-r1.3-off'
            lock = packaging.prepare_output(work, products, False, [])
            self.addCleanup(lock.close)
            with self.assertRaisesRegex(ValueError, 'Another GP build'):
                packaging.prepare_output(work, work, True, [])


if __name__ == '__main__':
    unittest.main()
