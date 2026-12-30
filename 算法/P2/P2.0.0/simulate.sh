#!/usr/bin/env bash
set -euo pipefail
source_root=$(cd -- "$(dirname -- "$0")" && pwd)
project=$(cd -- "$source_root/../../.." && pwd)
cd "$project"
export P2_PROJECT="$project" PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$source_root/adapters/simulation:$source_root/tools:$source_root:$project:$project/S/maps:$project/S:$project/S/tools/tad_sim"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
exec "$project/S/venv/bin/python" -B -u -m p2_product.runner "$@"
