#!/usr/bin/env bash
# 用法：从仓库中运行 bash docs/验证材料/run_gateway_baseline.sh。
# 依赖 Ubuntu、ROS 2 Humble、项目已编译的 ws/install 和 python3-pytest。
# 在临时目录重建随附原始环道，核对历史地图摘要并执行 17 项受控回调测试。
set -e
cd -- "$(dirname -- "$0")/../.."
source /opt/ros/humble/setup.bash
source ws/install/local_setup.bash
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/ws/src/carla_sim_adapter:$PWD/ws/src/carla_sim_adapter/test:$PYTHONPATH"
scratchdir=$(mktemp -d)
testdir=ws/src/carla_sim_adapter/test
python3 -m pytest -qs -p no:cacheprovider --basetemp="$scratchdir" \
    docs/验证材料/test_gateway_baseline.py \
    "$testdir/test_scene_pose_flow.py::test_cancel_paths_clear_only_after_fresh_continuous_stop" \
    "$testdir/test_scene_pose_flow.py::test_off_road_goal_and_native_action_submission_keep_pose" \
    "$testdir/test_motion_safety.py::test_start_waits_for_recorded_frame_and_record_loss_brakes_only_that_motion" \
    "$testdir/test_recording_preparation.py::test_bad_reply_never_dispatches_or_grants_control" \
    "$testdir/test_recording_preparation.py::test_wall_deadline_blocks_even_ready_reply" \
    "$testdir/test_recording_preparation.py::test_ready_dispatches_original_goal_only_once"
