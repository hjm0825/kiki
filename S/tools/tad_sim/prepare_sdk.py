"""Install the Python interface matching Tencent's Linux v1.0.0 binary."""

import hashlib
from pathlib import Path
import subprocess
import sys
import urllib.request


REVISION = '76de26f70b588406935743aaf3b6f542a0fbc59c'
SOURCES = {
    'simcore/framework/src/api/python/txsim_module.py': '522e372b4a23029738b1c3c852f152c29033701d',
    'common/message/basic.proto': '3f44e7cb5779b464cde477aafd82642f0532a556',
    'common/message/location.proto': '87892f5f9f56d5f31a95a006fe9f34b0fbe54ff9',
    'common/message/trajectory.proto': '607f7244d7c3c3d99e1682a3b5bc024372a1f935',
    'common/message/traffic.proto': '9bc08f5150cc67a60b21b9a2f04f18df3ecbfba0',
}


def blob(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()


def install(output):
    output.mkdir(parents=True, exist_ok=True)
    for name, expected in SOURCES.items():
        target = output / Path(name).name
        if target.is_file() and blob(target.read_bytes()) == expected:
            continue
        url = f'https://raw.githubusercontent.com/Tencent/TAD_Sim/{REVISION}/{name}'
        with urllib.request.urlopen(url, timeout=40) as response:
            data = response.read()
        if blob(data) != expected:
            raise ValueError(f'SDK 内容与固定版本不符: {name}')
        target.write_bytes(data)
    subprocess.run([sys.executable, '-m', 'grpc_tools.protoc', '-I', str(output),
                    '--python_out=' + str(output),
                    *(str(output / Path(p).name) for p in SOURCES if p.endswith('.proto'))],
                   check=True)


if __name__ == '__main__':
    install(Path(__file__).resolve().parents[2] / 'vendor/tad-python-sdk-1.0.0')
