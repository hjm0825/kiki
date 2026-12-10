#!/usr/bin/env bash
# Build each release in isolation and publish its sources and install tree together.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if (( $# == 0 )); then
    printf '用法：%s 算法包目录 [算法包目录 ...]\n' "$0" >&2
    exit 2
fi
for release in "$@"; do
    source_dir=$(realpath -- "$release")
    name=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["name"])' "$source_dir/release.json")
    if ! [[ "$name" =~ ^(P[1-9][0-9]*_Planning|C[1-9][0-9]*_Control)$ ]]; then
        echo "无效注册名：$name" >&2
        exit 2
    fi
    store="$root/runs/tad-sim/modules"
    if [[ -e "$store/$name" ]]; then
        PYTHONPATH="$root/tools/tad_sim" python3 -c '
import sys
from pathlib import Path
from release_store import fingerprint, verify
source, store, name = sys.argv[1:]
record = verify(Path(store), name)
if fingerprint(Path(source), source_tree=True) != record["source_sha256"]:
    raise SystemExit(name + " 已绑定其他源码，请使用新编号")
print(name + " 已导入，内容校验通过")
' "$source_dir" "$store" "$name"
        continue
    fi
    build_root="$root/.runtime/builds/$name"
    mkdir -p "$build_root"
    "$source_dir/build.sh" "$build_root"
    python3 "$root/tools/tad_sim/release_store.py" "$name" "$source_dir" "$build_root/install" --store "$store"
done
