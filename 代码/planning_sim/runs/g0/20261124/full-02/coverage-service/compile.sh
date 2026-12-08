#!/bin/sh
# Project CMake appends -O2 unconditionally. GCC honors the last optimization flag.
exec "$@" -O0 --coverage -fprofile-abs-path -fprofile-update=atomic
