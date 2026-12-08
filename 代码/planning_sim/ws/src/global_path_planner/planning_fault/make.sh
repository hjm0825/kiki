#!/usr/bin/env bash
# planning_fault remains part of the single GP deliverable.
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec bash "$package_dir/../route_planner/make.sh" "$@"
