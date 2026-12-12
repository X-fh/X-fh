"""Shared dual-camera contract for the hardware host and LeRobot clients."""

from pathlib import Path


def make_camera_configs(cfg):
    """Keep the existing front/wrist output sizes and MJPG capture settings."""
    specs = {}
    for name in ("front", "wrist"):
        device = cfg.get(name + "_camera")
        if isinstance(device, bool) or not isinstance(device, (str, int, Path)):
            raise ValueError(f"{name}_camera must be configured for this dual-camera runtime")
        if isinstance(device, str):
            if not device.strip():
                raise ValueError(f"{name}_camera must be a nonempty device path")
            device = Path(device)
        if isinstance(device, int) and device < 0:
            raise ValueError(f"{name}_camera index must be non-negative")
        rotation = cfg[name + "_rotation"]
        if rotation not in (0, 90, 180, 270):
            raise ValueError(f"{name}_rotation must be 0, 90, 180 or 270 degrees")
        specs[name] = (device, rotation)

    from lerobot.cameras import Cv2Rotation
    from lerobot.cameras.opencv import OpenCVCameraConfig

    rotations = {
        0: Cv2Rotation.NO_ROTATION,
        90: Cv2Rotation.ROTATE_90,
        180: Cv2Rotation.ROTATE_180,
        270: Cv2Rotation.ROTATE_270,
    }
    extra = {"warmup_s": cfg["camera_warmup_s"]} if "camera_warmup_s" in cfg else {}
    return {
        name: OpenCVCameraConfig(
            index_or_path=device,
            fps=cfg["fps"],
            width=640 if name == "front" else 480,
            height=480 if name == "front" else 640,
            fourcc="MJPG",
            rotation=rotations[rotation],
            **extra,
        )
        for name, (device, rotation) in specs.items()
    }


def validate_policy_cameras(policy_config, cameras):
    """Reject incompatible image names/shapes before weights or hardware are loaded."""
    prefix = "observation.images."
    expected = {}
    for key, feature in (policy_config.image_features or {}).items():
        if not key.startswith(prefix):
            raise ValueError(f"Unsupported policy camera feature name: {key}")
        expected[key[len(prefix):]] = tuple(feature.shape)
    actual = {name: (3, camera.height, camera.width) for name, camera in cameras.items()}
    if set(expected) != set(actual):
        raise ValueError(
            f"Policy camera names {sorted(expected)} do not match runtime cameras {sorted(actual)}. "
            "Use an ACT checkpoint trained with front and wrist cameras."
        )
    for name, shape in expected.items():
        if shape != actual[name]:
            raise ValueError(
                f"Policy camera shape mismatch for {name}: checkpoint expects {shape}, "
                f"runtime provides {actual[name]} (C,H,W)."
            )
