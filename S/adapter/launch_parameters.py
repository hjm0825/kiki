"""Append a node-scoped ROS parameter file after a release's own launch arguments."""
import os
from pathlib import Path
import shlex
import sys


def configure(command, directory, role, binding):
    if not binding or not binding[role]['overrides']:
        return command
    import yaml
    doc = {}
    for key, value in binding[role]['overrides'].items():
        node, name = key.split('/')
        doc.setdefault('/'+node, {'ros__parameters': {}})['ros__parameters'][name] = value
    path = directory/(role+'-overrides.yaml')
    path.write_text(yaml.safe_dump(doc))
    prefix = shlex.join([sys.executable, str(Path(__file__).resolve()), str(path)])
    return [*command[:2], '--launch-prefix', prefix, *command[2:]]


if __name__ == '__main__':
    file, exe, *args = sys.argv[1:]
    os.execv(exe, [exe, *args, '--ros-args', '--params-file', file])
