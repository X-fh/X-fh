#!/usr/bin/env bash
set -e
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
RUNTIME_CONFIG="${LEKIWI_RUNTIME_CONFIG:-$PROJECT_ROOT/ros2_ws/config/runtime.json}"
CONDA_SH="${CONDA_SH:-$HOME/miniconda3/etc/profile.d/conda.sh}"
if [ ! -f "$CONDA_SH" ]; then
  echo "错误：未找到 Conda 初始化脚本：$CONDA_SH；请设置 CONDA_SH。" >&2
  exit 1
fi
source "$CONDA_SH"
conda activate lerobot
DATASET_VALUES="$(python - "$RUNTIME_CONFIG" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as stream:
    config = json.load(stream)
values = [config[key] for key in ("dataset_repo_id", "dataset_root")]
for value in values:
    if not isinstance(value, str) or not value.strip() or any(c in value for c in "\n\r\0"):
        raise ValueError("dataset_repo_id and dataset_root must be nonempty single-line strings")
print("\n".join(values))
PY
)"
DATASET_REPO_ID="${DATASET_VALUES%%$'\n'*}"
DATASET_ROOT="${DATASET_VALUES#*$'\n'}"
cd "$PROJECT_ROOT"
exec lerobot-train "--dataset.repo_id=$DATASET_REPO_ID" \
  "--dataset.root=$DATASET_ROOT" --dataset.video_backend=pyav \
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
  "--output_dir=$PROJECT_ROOT/outputs/lekiwi_act" --job_name=lekiwi_act \
  --batch_size=8 --steps=100000 --env_eval_freq=0 "$@"
