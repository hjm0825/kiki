#!/usr/bin/env bash
# Build GP against existing dependencies; never rebuild shared messages.
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$package_dir/tools/package_gp.py" "$@"
