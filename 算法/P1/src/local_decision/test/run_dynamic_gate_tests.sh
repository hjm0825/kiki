#!/usr/bin/env bash
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
build_dir="$(mktemp -d /tmp/dynamic-gate-tests.XXXXXX)"
trap 'rm -rf -- "$build_dir"' EXIT
cd "$package_dir"
"${CXX:-g++}" -std=c++17 -O0 -g -Wall -Wextra -Iinclude \
  src/dynamic_decision.cpp src/dynamic_decision_interface.cpp \
  src/route_matcher.cpp src/scene_recognizer.cpp src/behavior_selector.cpp \
  src/obstacle_analyzer.cpp src/obstacle_decider.cpp src/narrow_passage_detector.cpp \
  src/lane_change_scene_recognizer.cpp src/scene_fusion_policy.cpp \
  src/constraint_builder.cpp src/failure_monitor.cpp src/local_decision_engine.cpp \
  test/test_local_decision_engine.cpp test/test_dynamic_decision_gate.cpp \
  -lglog -lgtest -lgtest_main -pthread -o "$build_dir/tests"
"$build_dir/tests"
