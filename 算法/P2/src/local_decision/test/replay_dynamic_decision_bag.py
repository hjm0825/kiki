#!/usr/bin/env python3
"""Small explicit rosbag replay helper installed with the candidate package."""

import argparse
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("bag")
    parser.add_argument("--rate", type=float, default=1.0)
    parser.add_argument("--clock", action="store_true", default=True)
    args, extra = parser.parse_known_args()

    command = ["ros2", "bag", "play", args.bag, "--rate", str(args.rate)]
    if args.clock:
        command.append("--clock")
    command.extend(extra)
    return subprocess.call(command)


if __name__ == "__main__":
    sys.exit(main())
