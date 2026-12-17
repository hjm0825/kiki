"""Append a node-scoped ROS parameter file after a release's own launch arguments."""
import os
from pathlib import Path
import shlex
import sys

WEATHER_TOPIC = '/sim/environment/context'
WEATHER_REMAP = '/environment/context:='+WEATHER_TOPIC


def configure(command, directory, role, binding):
    isolate = role=='planning' and binding and binding.get('weather',{}).get('effects',{}).get('algorithm')
    if not binding or not (binding[role]['overrides'] or isolate):
        return command
    import yaml
    doc = {}
    for key, value in binding[role]['overrides'].items():
        node, name = key.split('/')
        doc.setdefault('/'+node, {'ros__parameters': {}})['ros__parameters'][name] = value
    path = directory/(role+'-overrides.yaml')
    if doc:
        path.write_text(yaml.safe_dump(doc))
    prefix = shlex.join([sys.executable, str(Path(__file__).resolve()), str(path) if doc else '-',
                         'weather' if isolate else '-'])
    return [*command[:2], '--launch-prefix', prefix, *command[2:]]


if __name__ == '__main__':
    file, mode, exe, *args = sys.argv[1:]
    if file!='-':
        args.extend(['--ros-args','--params-file',file])
    if mode=='weather' and Path(exe).name=='local_decision_node':
        args.extend(['--ros-args','-r',WEATHER_REMAP])
    os.execv(exe, [exe, *args])
