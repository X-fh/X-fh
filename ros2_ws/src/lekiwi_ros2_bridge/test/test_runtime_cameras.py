"""Real config objects, without opening cameras or loading model weights."""

import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def runtime(monkeypatch):
    root = Path(__file__).parents[3]
    monkeypatch.syspath_prepend(str(root / "runtime"))
    return importlib.import_module("lekiwi_runtime_config")


@pytest.fixture
def config():
    return json.loads((Path(__file__).parents[3] / "config/runtime.json").read_text())


def test_existing_dual_camera_geometry_and_rotation_are_preserved(runtime, config):
    cameras = runtime.make_camera_configs(config)
    assert set(cameras) == {"front", "wrist"}
    assert (cameras["front"].width, cameras["front"].height) == (640, 480)
    assert (cameras["wrist"].width, cameras["wrist"].height) == (480, 640)
    assert cameras["front"].rotation.value == 180
    assert cameras["wrist"].rotation.value == 90
    assert all(camera.fps == 30 and camera.fourcc == "MJPG" for camera in cameras.values())
    assert str(cameras["front"].index_or_path) == config["front_camera"]
    assert str(cameras["wrist"].index_or_path) == config["wrist_camera"]


def test_zero_camera_index_is_an_enabled_camera(runtime, config):
    config["front_camera"] = 0
    cameras = runtime.make_camera_configs(config)
    assert cameras["front"].index_or_path == 0
    assert set(cameras) == {"front", "wrist"}


@pytest.mark.parametrize("bad", [None, "", " ", -1, True, []])
def test_dual_runtime_rejects_missing_or_invalid_camera(runtime, config, bad):
    config["wrist_camera"] = bad
    with pytest.raises(ValueError, match="wrist_camera"):
        runtime.make_camera_configs(config)


def test_policy_requires_the_same_two_image_features_and_shapes(runtime, config):
    cameras = runtime.make_camera_configs(config)
    features = {
        "observation.images.front": SimpleNamespace(shape=(3, 480, 640)),
        "observation.images.wrist": SimpleNamespace(shape=(3, 640, 480)),
    }
    runtime.validate_policy_cameras(SimpleNamespace(image_features=features), cameras)
    only_wrist = {"observation.images.wrist": features["observation.images.wrist"]}
    with pytest.raises(ValueError, match="camera names"):
        runtime.validate_policy_cameras(SimpleNamespace(image_features=only_wrist), cameras)
    features["observation.images.wrist"] = SimpleNamespace(shape=(3, 480, 640))
    with pytest.raises(ValueError, match="shape mismatch"):
        runtime.validate_policy_cameras(SimpleNamespace(image_features=features), cameras)
