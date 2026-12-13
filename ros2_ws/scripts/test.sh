#!/usr/bin/env bash
set -e
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/ros_env.sh"
cd "$PROJECT_ROOT/ros2_ws"
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-91}"
export PYTHONPATH="$PWD/src/lekiwi_ros2_bridge:${PYTHONPATH:-}"

# ROS tests use the ROS Python ABI; LeRobot/worker tests use the separate Conda Python.
worker_tests=(
    src/lekiwi_ros2_bridge/test/test_record_worker.py
    src/lekiwi_ros2_bridge/test/test_record_controls.py
    src/lekiwi_ros2_bridge/test/test_runtime_cameras.py
)
ros_ignores=()
for test_file in "${worker_tests[@]}"; do
    ros_ignores+=("--ignore=$test_file")
done
python -m pytest src/lekiwi_ros2_bridge/test -q "${ros_ignores[@]}"
PYTHONPATH="$PROJECT_ROOT/lerobot-lekiwi-act/src:$PROJECT_ROOT/ros2_ws/src/lekiwi_ros2_bridge" \
    "${LEKIWI_TASK_PYTHON:-/home/xiao/miniconda3/envs/lerobot/bin/python}" \
    -m pytest "${worker_tests[@]}" -q
