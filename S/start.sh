#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$root"
state="$root/runs/tad-sim"
profile="$state/native-profile"
app="$root/vendor/tadsim-1.0.0/opt/tadsim/resources/app"
service="$app/service"
python="$root/venv/bin/python"
if [[ ! -x "$service/txsim-local-service" || ! -f "$root/vendor/tad-python-sdk-1.0.0/location_pb2.py" ]]; then
    echo '请先运行 ./setup.sh。' >&2
    exit 1
fi
mkdir -p "$profile/log"
exec 9>"$profile/t100.lock"
if ! flock -n 9; then
    echo '本工程的 TAD Sim 已启动。' >&2
    exit 1
fi
if curl -fsS --max-time 1 http://127.0.0.1:8302/api/play/poll >/dev/null 2>&1 ||
   curl -fsS --max-time 1 'http://127.0.0.1:8786/api/config?roads=0' >/dev/null 2>&1; then
    echo '已有仿真服务占用本机 TAD Sim 端口，请先结束该实例。' >&2
    exit 1
fi
export TADSIM="$app" T100_STATE="$state"
export PYTHONPATH="$root/maps:$root:${PYTHONPATH:-}"
"$python" tools/tad_sim/profile.py "$app" "$profile"
# Pin the service to this isolated profile. Its port and module registry are
# process-wide Tencent resources and must be available before opening the UI.
native_pid=
api_pid=
desktop_pid=
ready=0
cleanup() {
    trap - EXIT INT TERM
    if [[ "$ready" == 1 ]] && kill -0 "$native_pid" 2>/dev/null; then
        curl -fsS --max-time 8 -X POST http://127.0.0.1:8302/api/play/stop >/dev/null 2>&1 || true
    fi
    for pid in "$desktop_pid" "$api_pid" "$native_pid"; do
        [[ -z "$pid" ]] || kill "$pid" 2>/dev/null || true
    done
}
trap cleanup EXIT
trap 'exit 130' INT TERM
env LD_LIBRARY_PATH="$service/simdeps" "$service/txsim-local-service" \
    "--root=$profile" --endpoint=127.0.0.1:8302 "--logdir=$profile/log" 9>&- &
native_pid=$!
"$python" tools/tad_sim/control.py --state "$state" --data "$profile/data/scenario" \
    >"$profile/log/t100-control.log" 2>&1 9>&- &
api_pid=$!
for attempt in {1..60}; do
    if ! kill -0 "$native_pid" 2>/dev/null || ! kill -0 "$api_pid" 2>/dev/null; then
        echo "TAD Sim 服务启动失败，请检查 $profile/log" >&2
        exit 1
    fi
    if curl -fsS --max-time 1 http://127.0.0.1:8302/api/play/poll >/dev/null 2>&1 &&
       curl -fsS --max-time 1 'http://127.0.0.1:8786/api/config?roads=0' >/dev/null 2>&1; then
        ready=1
        break
    fi
    sleep .25
done
if [[ "$ready" != 1 ]]; then
    echo "TAD Sim 服务启动超时，请检查 $profile/log" >&2
    exit 1
fi
"$python" tools/tad_sim/desktop/launch.py --profile "$profile" --api http://127.0.0.1:8786 "$@" 9>&- &
desktop_pid=$!
wait "$desktop_pid"
