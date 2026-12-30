#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd)
project=$(dirname "$root")
cd "$project"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$project:$root/maps:$root:$root/tools/tad_sim:$root/vendor/tad-python-sdk-1.0.0"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
exec "$root/venv/bin/python" -B -u -m P2.tools.assess "$@"
