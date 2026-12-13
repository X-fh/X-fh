#!/usr/bin/env bash
# Shared ROS environment. Source from a set -e caller; do not enable nounset:
# ROS/venv setup scripts may legitimately read variables that are not set.
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"

while [[ -n "${CONDA_PREFIX:-}" ]]; do
    previous_conda_prefix="$CONDA_PREFIX"
    # A child Bash inherits CONDA_PREFIX, but usually not the parent's conda function.
    if ! declare -F conda >/dev/null; then
        if [[ -n "${CONDA_SH:-}" ]]; then
            conda_init="$CONDA_SH"
        elif [[ -n "${CONDA_EXE:-}" ]]; then
            conda_init="$(dirname -- "$(dirname -- "$CONDA_EXE")")/etc/profile.d/conda.sh"
        else
            conda_init="$HOME/miniconda3/etc/profile.d/conda.sh"
        fi
        if [[ ! -r "$conda_init" ]]; then
            echo "Error: active Conda environment; set CONDA_SH to a readable conda.sh." >&2
            return 1
        fi
        source "$conda_init"
        if ! declare -F conda >/dev/null; then
            echo "Error: $conda_init did not initialize the conda shell function." >&2
            return 1
        fi
    fi
    conda deactivate || { echo "Error: could not deactivate Conda." >&2; return 1; }
    if [[ "${CONDA_PREFIX:-}" == "$previous_conda_prefix" ]]; then
        echo "Error: conda deactivate did not leave the active environment." >&2
        return 1
    fi
done
unset PYTHONPATH AMENT_PREFIX_PATH COLCON_PREFIX_PATH
source "${LEKIWI_ROS_SETUP:-/opt/ros/humble/setup.bash}"
source "${LEKIWI_ROS_VENV:-$PROJECT_ROOT/.venvs/ros2}/bin/activate"
