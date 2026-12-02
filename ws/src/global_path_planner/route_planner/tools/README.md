# GP native packaging with existing dependencies

`route_planner/make.sh` builds only `route_planner` and `planning_fault` into one DEB. It does not invoke the messages repository packaging tool or rebuild shared messages. The original `ld_logger_msgs` 2.0.0 package and message definition are supported; the installed package must provide the required ROS headers, libraries and CMake metadata.

With dependencies already installed under `/opt/ros/humble` using dpkg/APT:

```bash
bash /path/to/workspace/src/global_path_planner/route_planner/make.sh
```

Default diagnostics is OFF. OFF excludes both module health and the `/diagnostics/global_planner` fault snapshots: it needs only the original heartbeat interface from `communication_msgs`, not `GlobalPlannerFault` or its helper header. Planning fault handling, heartbeat publication and `/system/logger` MqttLogger events remain enabled. For ON set `ENABLE_MODULE_DIAGNOSTICS=ON` and provide `module_diagnostics` plus a `communication_msgs` installation containing `GlobalPlannerFault` and its helper header. Plain colcon retains the simulation default ON. Rebuild and deploy the matching installed headers and library together; ON/OFF SDK layouts must not be mixed. The original logger package remains supported without message changes.

For isolated builds without system installation, pass `--dependency-deb /path/to/existing.deb` for each existing custom dependency, including their custom transitive dependencies. These files are extracted locally. Only generated installation metadata is relocated; no message, header or library is changed. Repeated package providers and architecture mismatches fail. Installed system dependencies remain required. The builder records actual DEB versions and SHA256, as build evidence only. The GP DEB intentionally has no Depends or Pre-Depends field: installation does not check or install dependencies or enforce their versions. The deployment owner must prepare the actual runtime dependencies; installation success does not prove runtime readiness. CMake dependency lookup and build/runtime-library resolution remain in place.

Default release paths match the original make.sh:

- `<workspace>/build_out/debs/ros-humble-leador-route-planner-<package.xml version>_<lsb_release -cs>_<dpkg architecture>.deb`
- `<workspace>/build_out/pkg_release/route_planner_<package.xml version>.tar.gz`
- The JSON receipt is beside the DEB and records the actual mode, internal Debian version and source hashes.

For example, version 3.0.31 on Ubuntu 22.04 ARM64 produces `build_out/debs/ros-humble-leador-route-planner-3.0.31_jammy_arm64.deb`. The internal Debian version remains `3.0.31-r1.3.off` or `.on`; the filename uses the original convention.

Run `./make.sh` again directly. Each invocation replaces its own `build/install/log/dependencies/payload/release` work directories under `<workspace>/build_out/gp-r1.3-off` (or `on`), including old build logs. Other packages and unrelated files are retained. Successful builds replace the same DEB, receipt and source archive; failed builds retain the last successful release and leave the new failure log. OFF/ON share the legacy release filename, so the last successful mode wins. Concurrent builds to the same release root are rejected.

`--output-root /path/to/gp-output` remains available for isolated verification: it places work directories directly there and releases under its `debs/` and `pkg_release/`. A new or empty custom directory is accepted; later invocations recognize its `.gp-native-output` marker and rebuild it directly. Unknown nonempty custom directories, source directories/ancestors, output symlinks and dependency DEBs inside cleanup directories are refused. Default legacy `gp-r1.3-*` work directories are accepted without a marker so existing users can rerun make.sh immediately. No system installation is performed.

Recover by unpacking the two-package source archive under a new workspace's `src/`, then run its `route_planner/make.sh` with existing dependency DEBs or installed dependencies. No messages/native_packaging source is needed.

GP ROS version is 3.0.31; Debian revision is r1.3.off/on. Version 3.0.31 sorts after the earlier 3.0.3 and 3.0.21 releases. ARM/system installation needs platform verification. The legacy logger `from` field still prevents Humble Python consumption; GP uses C++.

### Standalone C++ planner

From a checkout of the GP repository, configure the core directly. The standalone build uses the sibling `planning_fault` sources, a C++14 compiler, OpenMP, glog, and the native geo_lib headers and library. Point `CMAKE_PREFIX_PATH` at the prefix that contains `include/geo_lib/geo_ulti.h` and `lib/libgeo_lib.so`. ROS and ament are only required by the existing ROS packages.

```sh
cmake -S route_planner/core -B core-build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH="$GEO_PREFIX" -DCMAKE_INSTALL_PREFIX="$CORE_PREFIX"
cmake --build core-build
cmake --install core-build
cmake -S route_planner/core/test/consumer -B consumer-build \
  -DCMAKE_PREFIX_PATH="$CORE_PREFIX;$GEO_PREFIX"
cmake --build consumer-build
ctest --test-dir consumer-build --output-on-failure
```

External callers use `find_package(route_planner_core CONFIG REQUIRED)`, link `route_planner_core::route_planner_core` and include `<route_planner_core/planner.hpp>`. The test consumer also requires GoogleTest. Use the same `gp_core::Planner` for consecutive calls of one task and provide obstacle points already expressed in the map frame for a replan. The existing ROS node continues to provide the clock, transform point clouds, and preserve the original process-wide history.
