"""将指定独立输出整理到新目录，不修改原始记录或已有同名目录。"""
import argparse
from pathlib import Path
import shutil

parser = argparse.ArgumentParser()
parser.add_argument('destination', type=Path)
parser.add_argument('roots', type=Path, nargs='+')
args = parser.parse_args()
args.destination.mkdir(parents=True,exist_ok=False)
for out in args.roots:
    root = out/'S'
    for run in (root/'runs/tad-sim/runs').glob('*'):
        folder = args.destination/'runs'/run.name
        shutil.copytree(run, folder, symlinks=True)
        for filename in ('observation.jsonl.gz','pause.json'):
            source = run.parents[1]/'sessions'/run.name/filename
            if source.exists():
                shutil.copyfile(source, folder/filename)
    for case in (root/'timing').glob('*'):
        shutil.copytree(case,args.destination/'timing'/case.name,symlinks=True)
