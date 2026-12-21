#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
source /etc/os-release
if [[ $ID != ubuntu || $VERSION_ID != 22.04 || $(dpkg --print-architecture) != amd64 || $EUID == 0 ]]; then
    echo '请在 Ubuntu 22.04 amd64 图形桌面，以普通用户运行本脚本。' >&2
    exit 1
fi
mkdir -p packages vendor
exec 8>packages/.setup.lock
flock 8
installed() {
    dpkg-query -W -f='${binary:Package} ${Status}\n' "$1" 2>/dev/null | grep -Ex "$1(:amd64)? install ok installed" >/dev/null
}
dependencies=(ca-certificates curl libzstd1 python3-venv python3-yaml python3-numpy ros-humble-desktop
    ros-humble-nav2-core ros-humble-nav2-planner ros-humble-pcl-ros ros-humble-cv-bridge
    ros-humble-image-transport ros-humble-rosbag2 libgoogle-glog0v5 libjsoncpp25 libflann1.9
    libnotify4 libxtst6 libnss3 libgtk-3-0 libgbm1 libasound2 libxss1 libgl1-mesa-dri
    python3-gi gir1.2-wnck-3.0 xdg-user-dirs zenity)
missing=()
for pkg in "${dependencies[@]}"; do
    installed "$pkg" || missing+=("$pkg")
done
if (( ${#missing[@]} )); then
    apt=(sudo apt-get -o Acquire::Retries=3)
    "${apt[@]}" update
    if ! apt-cache show ros-humble-desktop >/dev/null 2>&1; then
        echo '4a91c49af0d6f0016108b93698782b596c27ccd836937e18e0e36c3347dc602f  tools/tad_sim/ros-archive-keyring.gpg' | sha256sum --check
        "${apt[@]}" install -y software-properties-common ca-certificates
        sudo add-apt-repository -y universe
        sudo install -m 644 tools/tad_sim/ros-archive-keyring.gpg /usr/share/keyrings/tadsim-ros.gpg
        echo 'deb [arch=amd64 signed-by=/usr/share/keyrings/tadsim-ros.gpg] http://packages.ros.org/ros2/ubuntu jammy main' | sudo tee /etc/apt/sources.list.d/tadsim-ros2.list >/dev/null
        "${apt[@]}" update
    fi
    "${apt[@]}" install -y "${missing[@]}"
fi
/usr/bin/python3 tools/tad_sim/distribution.py
runtime=vendor/tadsim-1.0.0
service=opt/tadsim/resources/app/service/txsim-local-service
if [[ ! -f "$runtime/.installed" || ! -x "$runtime/$service" ]]; then
    staging=$(mktemp -d vendor/.unpack.XXXXXXXX)
    trap 'rm -rf -- "$staging"' EXIT
    dpkg-deb -x packages/tadsim_1.0.0_amd64.deb "$staging"
    test -x "$staging/$service"
    touch "$staging/.installed"
    if [[ -e "$runtime" ]]; then
        mv -- "$runtime" "$staging.previous"
    fi
    mv -- "$staging" "$runtime" || { mv -- "$staging.previous" "$runtime"; exit 1; }
    rm -rf -- "$staging.previous"
fi
if [[ ! -x venv/bin/python ]] || ! venv/bin/python -m pip --version >/dev/null 2>&1; then
    /usr/bin/python3 -m venv --system-site-packages venv
fi
if ! venv/bin/python -c 'from importlib.metadata import version; import pyproj, yaml, websocket; assert version("websocket-client")=="1.8.0" and version("pyproj")=="3.6.1" and version("protobuf").startswith("4.25.")' 2>/dev/null; then
    venv/bin/python -m pip install --only-binary=:all: 'pyproj==3.6.1' 'protobuf==4.25.8' 'websocket-client==1.8.0'
fi
PYTHONPATH=vendor/tad-python-sdk-1.0.0 venv/bin/python -c 'import txsim_module, location_pb2, trajectory_pb2, traffic_pb2'
./import.sh packages/module-bundles/{P1_Planning,P2_Planning,C1_Control,C2_Control}.tadmod
./install-desktop.sh
echo '安装完成，请双击桌面上的 TAD SIM。'
