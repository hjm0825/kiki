#!/usr/bin/env bash
# Keep the package-local CLI; use the common native builder from the release sources.
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 - "$package_dir" "$@" <<'PY_ENTRY'
from pathlib import Path
import os
import sys
def within(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False

source = Path(sys.argv[1]).resolve()
roots = [p for p in source.parents if (p / 'src').is_dir() and within(source, p / 'src')]
if not roots:
    raise SystemExit('Package must be under workspace/src')
workspace = roots[0]
candidates = [workspace / 'src/messages/native_packaging/native_package.py',
              workspace / 'src/native_packaging/native_package.py']
helpers = [p for p in candidates if p.is_file()]
if len(helpers) != 1:
    raise SystemExit('Provide exactly one matching native_packaging tool source in this workspace')
os.execv(sys.executable, [sys.executable, str(helpers[0]), '--package-root', str(source), *sys.argv[2:]])
PY_ENTRY
