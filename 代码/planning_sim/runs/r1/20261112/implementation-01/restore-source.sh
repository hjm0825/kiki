#!/usr/bin/env bash
set -euo pipefail
base="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python3 - "$base" <<'PY'
import hashlib,json,pathlib,tarfile,sys
base=pathlib.Path(sys.argv[1]);release=base/'off-release-03/ws/build_out'
dest=base/'restored-03/ws/src';dest.mkdir(parents=True,exist_ok=False)
archives={}
for p in (release/'debs').glob('*.json'):
 r=json.loads(p.read_text());source=next((release/'srcs').glob(r['package']+'-*_src.tar.gz'))
 assert hashlib.sha256(source.read_bytes()).hexdigest()==r['source_sha256']
 archives[source]=r['source_sha256']
 helper=release/'srcs'/r['common_tool_archive']
 assert hashlib.sha256(helper.read_bytes()).hexdigest()==r['common_tool_archive_sha256']
 archives[helper]=r['common_tool_archive_sha256']
for p in archives:
 with tarfile.open(p) as t:
  for member in t.getmembers():
   assert not pathlib.PurePosixPath(member.name).is_absolute() and '..' not in pathlib.PurePosixPath(member.name).parts
   assert not member.issym() and not member.islnk()
  t.extractall(dest)
(base/'restored-03/inputs.json').write_text(json.dumps({str(p.relative_to(base)):h for p,h in archives.items()},indent=2))
PY
exec env -u AMENT_PREFIX_PATH -u COLCON_PREFIX_PATH -u CMAKE_PREFIX_PATH -u LD_LIBRARY_PATH -u PYTHONPATH -u ROS_PACKAGE_PATH -u AMENT_CURRENT_PREFIX -u COLCON_CURRENT_PREFIX -u ENABLE_MODULE_DIAGNOSTICS -u LEADOR_BUILD_ROOT PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin bash --noprofile --norc -c 'set -e; source /opt/ros/humble/setup.bash; bash "$1/src/route_planner/make.sh"' _ "$base/restored-03/ws"
