#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ $# -lt 1 || $# -gt 2 ]]; then
    echo '用法：S/pack.sh 算法/P1 [包输出目录]' >&2
    exit 2
fi
source_dir=$(realpath -- "$1")
output=${2:-"$root/packages/module-bundles"}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
"$source_dir/build.sh" "$work"
exec_pack="$root/tools/tad_sim/module_package.py"
/usr/bin/python3 "$exec_pack" pack "$source_dir" "$work/install" "$output"
