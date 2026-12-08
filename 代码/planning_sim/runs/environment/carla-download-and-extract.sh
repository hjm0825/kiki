#!/usr/bin/env bash
set -euo pipefail

sim_root=/home/leador/planning_sim
sim_vendor="$sim_root/vendor"
sim_records="$sim_root/runs/environment"
sim_part="$sim_vendor/CARLA_0.9.16.tar.gz.part"
sim_archive="$sim_vendor/CARLA_0.9.16.tar.gz"
sim_stage="$sim_vendor/carla-0.9.16.extracting"
sim_target="$sim_vendor/carla-0.9.16"
sim_status="$sim_records/carla-install-status.txt"
sim_url=https://downloads.carlasim.com/Linux/CARLA_0.9.16.tar.gz

exec 9>"$sim_records/carla-install.lock"
flock -n 9 || exit 1
trap 'printf "FAILED at line %s; see carla-install.log\n" "$LINENO" > "$sim_status"' ERR

if [ -e "$sim_target" ] || [ -e "$sim_stage" ]; then
  printf 'FAILED: target or staging directory already exists; inspect before retry\n' > "$sim_status"
  exit 1
fi

printf '%s\n' "$sim_url" > "$sim_records/carla-download-source.txt"
printf 'DOWNLOADING; expected bytes: 8346095504\n' > "$sim_status"
date --iso-8601=seconds
sim_download_ok=false
for sim_attempt in {1..12}; do
  printf 'DOWNLOADING; HTTP/1.1; attempt %s/12; expected bytes: 8346095504\n' "$sim_attempt" > "$sim_status"
  printf 'Download attempt %s/12; resuming from %s bytes\n' "$sim_attempt" "$(stat -c %s "$sim_part" 2>/dev/null || printf 0)"
  if curl --http1.1 --fail --location --silent --show-error --continue-at - \
    --connect-timeout 20 --speed-limit 1024 --speed-time 60 \
    --dump-header "$sim_records/carla-download-headers.txt" \
    --output "$sim_part" "$sim_url"; then
    sim_download_ok=true
    break
  else
    sim_download_rc=$?
    printf 'Download interrupted, curl exit %s; partial file preserved\n' "$sim_download_rc"
  fi
  if [ "$sim_attempt" -lt 12 ]; then sleep 10; fi
done
test "$sim_download_ok" = true
test "$(stat -c %s "$sim_part")" = 8346095504

printf 'VERIFYING archive and calculating local SHA256\n' > "$sim_status"
sha256sum "$sim_part" | sed 's/\.part$//' > "$sim_records/carla-0.9.16-download.sha256"
tar -tzf "$sim_part" > "$sim_records/carla-0.9.16-archive-files.txt"
test ! -e "$sim_archive"
mv "$sim_part" "$sim_archive"

printf 'EXTRACTING\n' > "$sim_status"
mkdir "$sim_stage"
tar --extract --gzip --file "$sim_archive" --directory "$sim_stage" --no-same-owner
test -f "$sim_stage/CarlaUE4.sh"
mv "$sim_stage" "$sim_target"
printf 'EXTRACTED; CARLA window and server/API smoke test still pending\n' > "$sim_status"
date --iso-8601=seconds
