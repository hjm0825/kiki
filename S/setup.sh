#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
package=packages/tadsim_1.0.0_amd64.deb
sha=91a66c815af59052379b1d8927e36bb6f469ff279fd00ec0e99f7ec3de42db4e
mkdir -p packages vendor
if [[ ! -f "$package" ]]; then
    curl -fL --retry 2 --continue-at - -o "$package.part" \
        https://github.com/Tencent/TAD_Sim/releases/download/v1.0.0/tadsim_1.0.0_amd64.deb
    echo "$sha  $package.part" | sha256sum --check
    mv "$package.part" "$package"
fi
echo "$sha  $package" | sha256sum --check
if [[ ! -f vendor/tadsim-1.0.0/.installed ]]; then
    dpkg-deb -x "$package" vendor/tadsim-1.0.0
    touch vendor/tadsim-1.0.0/.installed
fi
if [[ ! -x venv/bin/python ]]; then
    /usr/bin/python3 -m venv --system-site-packages venv
fi
if ! venv/bin/python -c "import grpc_tools, pyproj, yaml"; then
    venv/bin/python -m pip install 'pyproj==3.6.1' 'grpcio-tools==1.62.3'
fi
venv/bin/python tools/tad_sim/prepare_sdk.py
for source_dir in ../算法/{P,C}[0-9]*; do
    if [[ -f "$source_dir/release.json" ]]; then
        ./import.sh "$source_dir"
    fi
done
