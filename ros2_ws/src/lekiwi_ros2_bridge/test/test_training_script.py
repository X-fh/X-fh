"""Exercise the shell entrypoint with a harmless training executable."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


class PrivateEnv(dict):
    def __repr__(self):
        return "<subprocess environment>"


@pytest.fixture
def training(tmp_path):
    root = tmp_path / "project with spaces"
    scripts = root / "ros2_ws/scripts"
    scripts.mkdir(parents=True)
    source = Path(__file__).parents[3] / "scripts/train_act.sh"
    script = scripts / "train_act.sh"
    shutil.copy2(source, script)
    config = root / "ros2_ws/config/runtime.json"
    config.parent.mkdir()
    values = {"dataset_repo_id": "local/dual_capture", "dataset_root": str(root / "data/dual capture")}
    config.write_text(json.dumps(values))
    conda = tmp_path / "conda.sh"
    conda.write_text("conda() { test \"$1\" = activate; }\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    capture = tmp_path / "train-argv.json"
    runner = bindir / "lerobot-train"
    runner.write_text(
        f"#!{sys.executable}\nimport json,os,sys\nfrom pathlib import Path\n"
        "Path(os.environ['TRAIN_ARGV']).write_text(json.dumps({'args':sys.argv[1:],'cwd':os.getcwd()}))\n"
    )
    runner.chmod(0o755)
    env = PrivateEnv(os.environ, CONDA_SH=str(conda), TRAIN_ARGV=str(capture))
    env["PATH"] = str(bindir) + os.pathsep + str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
    return root, script, config, values, capture, env


def run(training, *args):
    root, script, config, values, capture, env = training
    result = subprocess.run(["bash", str(script), *args], cwd=root.parent, env=env, capture_output=True, text=True)
    return result, json.loads(capture.read_text()) if capture.exists() else None


def test_reads_recording_dataset_config_from_its_own_project(training):
    result, captured = run(training)
    root, script, config, values, capture, env = training
    assert result.returncode == 0, result.stderr
    assert captured["cwd"] == str(root)
    assert "--dataset.repo_id=" + values["dataset_repo_id"] in captured["args"]
    assert "--dataset.root=" + values["dataset_root"] in captured["args"]
    assert "--output_dir=" + str(root / "outputs/lekiwi_act") in captured["args"]
    assert "--steps=100000" in captured["args"]


def test_selected_config_and_literal_values_and_cli_overrides(training):
    root, script, config, values, capture, env = training
    selected = root.parent / "selected config.json"
    literal = str(root / "data/$(touch SHOULD_NOT_EXIST)`ignored`")
    selected.write_text(json.dumps({"dataset_repo_id": "local/selected", "dataset_root": literal}))
    env["LEKIWI_RUNTIME_CONFIG"] = str(selected)
    result, captured = run(training, "--steps=123", "--batch_size=4")
    assert result.returncode == 0, result.stderr
    assert "--dataset.repo_id=local/selected" in captured["args"]
    assert "--dataset.root=" + literal in captured["args"]
    assert captured["args"][-2:] == ["--steps=123", "--batch_size=4"]
    assert not (root / "SHOULD_NOT_EXIST").exists()


@pytest.mark.parametrize("invalid", ["", "bad\npath", None])
def test_invalid_data_config_stops_before_training(training, invalid):
    root, script, config, values, capture, env = training
    values["dataset_root"] = invalid
    config.write_text(json.dumps(values))
    result, captured = run(training)
    assert result.returncode != 0
    assert captured is None
    assert "dataset_repo_id and dataset_root" in result.stderr


def test_invalid_json_stops_before_training(training):
    root, script, config, values, capture, env = training
    config.write_text("{invalid")
    result, captured = run(training)
    assert result.returncode != 0
    assert captured is None
    assert "JSONDecodeError" in result.stderr
