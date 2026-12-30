"""The engineering start operation must reject a previous single-interface prefix."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from ..candidate import ROOT
from . import compile_case
from .wall_proof import preflight


class WallInterfaces(TestCase):
    def test_bound_message_source_and_coverage(self):
        with TemporaryDirectory() as name:
            root=Path(name).resolve()
            case=compile_case(1759)
            for slot in (1,1762):
                preflight(compile_case(slot),root)
            with self.assertRaises(ValueError):
                preflight(case,root)
            folder=root/'share/perception_fuse_msgs/msg'
            folder.mkdir(parents=True)
            for original in (ROOT/'adapters/perception_fuse_msgs/msg').glob('*.msg'):
                (folder/original.name).write_bytes(original.read_bytes())
            preflight(case,root)
            (folder/'WayPoint.msg').write_text('wrong')
            with self.assertRaises(ValueError):
                preflight(case,root)
