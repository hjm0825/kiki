"""Capture the release executables, loaded libraries and ROS launch parameters."""
import hashlib
from pathlib import Path


def processes(root_pid):
    pending = [root_pid]
    visited = set()
    while pending:
        pid = pending.pop()
        if pid in visited:
            continue
        visited.add(pid)
        proc = Path('/proc') / str(pid)
        try:
            for task in (proc / 'task').iterdir():
                pending.extend(int(p) for p in (task / 'children').read_text().split())
            argv = (proc / 'cmdline').read_bytes().decode().strip('\0').split('\0')
            executable = str((proc / 'exe').readlink())
            libraries = set()
            for line in (proc / 'maps').read_text().splitlines():
                parts = line.split(maxsplit=5)
                if len(parts) == 6 and parts[-1].startswith('/') and '.so' in parts[-1]:
                    libraries.add(parts[-1])
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        yield pid, argv, executable, libraries


def evidence(pid, prefix):
    prefix = Path(prefix).resolve()
    records = []
    for child, argv, executable, libraries in processes(pid):
        owned = [p for p in [executable, *argv] if p.startswith(str(prefix) + '/lib/')]
        if not owned:
            continue
        params = []
        for i, arg in enumerate(argv[:-1]):
            if arg == '--params-file':
                path = Path(argv[i + 1])
                raw = path.read_bytes()
                params.append(dict(path=str(path), sha256=hashlib.sha256(raw).hexdigest(),
                                   contents=raw.decode()))
        records.append(dict(pid=child, executable=executable, entry=owned[0], argv=argv,
                            libraries=sorted(libraries), parameters=params))
    return records
