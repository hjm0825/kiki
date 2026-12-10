#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_XML="$SCRIPT_DIR/package.xml"
PACKAGE_NAME=$(grep "<name>" "$PACKAGE_XML" | head -1 | sed -n 's/.*<name>\([^<]*\)<\/name>.*/\1/p' | xargs)

# 通过向上查找 src 目录来定位工作空间
WORKSPACE_DIR="$SCRIPT_DIR"
while [ "$WORKSPACE_DIR" != "/" ]; do
    WORKSPACE_DIR="$(dirname "$WORKSPACE_DIR")"
    if [ -d "$WORKSPACE_DIR/src" ]; then
        WORKSPACE_DIR="$WORKSPACE_DIR"
        break
    fi
done


cd $WORKSPACE_DIR
colcon build --packages-select $PACKAGE_NAME --cmake-args -DBUILD_TESTING=ON
colcon test --packages-select $PACKAGE_NAME --event-handlers console_direct+