#!/usr/bin/env bash
set -e
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/ros_env.sh"
cd "$PROJECT_ROOT/ros2_ws"
python -m colcon build --symlink-install --packages-select lekiwi_ros2_bridge
