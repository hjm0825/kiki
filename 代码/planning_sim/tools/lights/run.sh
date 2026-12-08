#!/usr/bin/env bash
# Launch the Linux port of Lights (floating status light for Claude Code).
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"

PYTHON="${PYTHON:-python3}"

if ! "$PYTHON" -c "import gi; gi.require_version('Gtk','3.0')" >/dev/null 2>&1; then
    echo "Lights needs PyGObject (GTK3). On Ubuntu:"
    echo "    sudo apt install python3-gi gir1.2-gtk-3.0"
    exit 1
fi

# Optional flags passed through (--setup, --size …)
exec "$PYTHON" -m lights "$@"
