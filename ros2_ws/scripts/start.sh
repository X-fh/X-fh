#!/usr/bin/env bash
set -e
CALLER_DIR="$PWD"
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/ros_env.sh"
source "$PROJECT_ROOT/ros2_ws/install/setup.bash"
case "${1:-mock}" in
  mock) exec ros2 launch lekiwi_ros2_bridge mock.launch.py ;;
  real)
    config_path="${2:-$PROJECT_ROOT/ros2_ws/config/runtime.json}"
    case "$config_path" in /*) ;; *) config_path="$CALLER_DIR/$config_path" ;; esac
    exec ros2 launch lekiwi_ros2_bridge real.launch.py \
      "config:=$config_path" \
      "project_root:=$PROJECT_ROOT" \
      "task_python:=${LEKIWI_TASK_PYTHON:-/home/xiao/miniconda3/envs/lerobot/bin/python}" ;;
  *) echo "Usage: bash scripts/start.sh [mock|real [config.json]]" >&2; exit 2 ;;
esac
