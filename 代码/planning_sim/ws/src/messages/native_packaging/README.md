# Native release tool

This directory is a source delivery tool, not a ROS package or runtime dependency.
Keep one copy in workspace/src/messages/native_packaging (repository layout), or
workspace/src/native_packaging (release archive layout). Package make.sh resolves
the workspace from its own location and rejects missing or ambiguous copies.

Source Ubuntu 22.04 / ROS 2 Humble, then invoke route_planner/make.sh.
ENABLE_MODULE_DIAGNOSTICS defaults to OFF for make.sh; set ON explicitly for
a diagnostic build. Only ON and OFF are accepted. Bare colcon defaults to ON.
Build roots and Debian revisions distinguish these modes; never mix their SDKs.
LEADOR_BUILD_ROOT can select an independent build root, bound to one mode.

The GP invocation builds dependencies and produces one route-planner DEB owning
route_planner and planning_fault. The planning_fault entrypoint delegates to the
same GP package (a positional version therefore refers to route_planner).
Shared messages and geo_lib remain separate dependencies; call their make.sh
entrypoints for a complete release set. OFF needs eight ROS source packages and
produces seven DEBs; ON adds module_diagnostics, which requires ON to package.

Each package release exports its source archive and JSON identity. The GP archive
contains both ROS source directories. Exported native_packaging-*.tar.gz carries
this README and the exact common implementation. Extract all needed source and
tool archives into a fresh workspace/src; no original workspace path is needed.
The JSON records checksums of both tool files and the tool archive.

Packaging never installs system packages or overwrites existing release files.
Use a new output workspace for another trial; retain failed evidence for review.
GP Provides the embedded planning-fault version and Conflicts/Replaces its old
standalone DEB. Use an APT-reviewed upgrade plan; do not force file overwrite.
ARM native builds and deployment must be verified on the target architecture.
