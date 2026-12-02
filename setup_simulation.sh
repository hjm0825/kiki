#!/usr/bin/env bash
# Restore from an exact local CARLA package, then run the simulator.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
case "${1-}" in
    "") "$root/restore_environment.sh"; exec "$root/start_simulation.sh" ;;
    --restore-only) exec "$root/restore_environment.sh" ;;
    *) echo "Usage: $0 [--restore-only]" >&2; exit 2 ;;
esac
