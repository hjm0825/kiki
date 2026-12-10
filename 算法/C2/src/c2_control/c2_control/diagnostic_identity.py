"""Process identity used when publishing controller health."""
from pathlib import Path


PROCESS_MODULES = {'tracker': ('tracker',)}


def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def process_info(pid):
    """PID reuse safe identity. An exited/zombie process is not an authority."""
    if type(pid) is not int or pid <= 0:
        raise ValueError('invalid process ID')
    base = Path('/proc') / str(pid)
    stat = (base / 'stat').read_text()
    # comm may contain spaces or ')'; fields after its final ')' start at state.
    fields = stat[stat.rindex(')') + 2:].split()
    if fields[0] in ('Z', 'X'):
        raise ProcessLookupError('process has exited')
    return {'pid': pid, 'ppid': int(fields[1]), 'start_ticks': int(fields[19]),
            'executable': str((base / 'exe').resolve(strict=True)),
            'argv': (base / 'cmdline').read_bytes().decode(errors='replace').split('\0')[:-1]}
