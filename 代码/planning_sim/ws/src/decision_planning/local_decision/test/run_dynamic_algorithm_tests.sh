#!/usr/bin/env bash
set -euo pipefail
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
build_dir="$(mktemp -d /tmp/dynamic-algorithm-tests.XXXXXX)"
trap 'rm -rf -- "$build_dir"' EXIT
cd "$package_dir"
"${CXX:-g++}" -std=c++17 -O0 -g -Wall -Wextra -Iinclude \
  src/dynamic_decision.cpp src/dynamic_decision_interface.cpp \
  test/test_dynamic_decision_algorithm.cpp \
  -lgtest -lgtest_main -pthread -o "$build_dir/tests"
"$build_dir/tests" "$@"
