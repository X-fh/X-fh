"""Lifecycle regressions at the worker's hardware and dataset boundaries."""

from pathlib import Path
from queue import Queue
import runpy
import sys
import types

import pytest


@pytest.fixture
def recording(tmp_path, monkeypatch):
    worker = runpy.run_path(str(Path(__file__).parents[3] / "runtime/task_runner.py"))
    state = types.SimpleNamespace(
        worker=worker, handlers={}, lifecycle=[], devices=[], calls=[], saved=[], pending=[],
        phases=[], listener_hook=None, connect_hook=None, save_error=None, clear_error=None,
        cameras={"front": object(), "wrist": object()},
    )
    monkeypatch.setattr(worker["signal"], "signal", lambda sig, fn: state.handlers.update({sig: fn}))

    class Device:
        def __init__(self, config):
            self.config = config
            self.is_connected = False
            self.is_calibrated = True
            self.calibration = {"calibrated": True}
            self.action_features = {}
            self.observation_features = {}
            self.name = "lekiwi_client"
            self.event_queue = Queue()
            state.devices.append(self)

        def connect(self, **kwargs):
            self.is_connected = True
            if state.connect_hook:
                state.connect_hook(self)

        def disconnect(self):
            self.is_connected = False
            state.lifecycle.append("disconnect")

    class Keyboard(Device):
        def get_action(self):
            if not self.is_connected:
                raise RuntimeError("keyboard is not connected")
            return {"w": None}

        def _on_release(self, key):
            # Mirrors vendor behavior; local worker must prevent Esc's early disconnect.
            key = getattr(key, "char", key)
            self.event_queue.put((key, False))
            if key == "esc":
                self.disconnect()

    class Dataset:
        @classmethod
        def create(cls, **kwargs):
            state.dataset = cls()
            return state.dataset

        def has_pending_frames(self):
            return bool(state.pending)

        def save_episode(self):
            state.lifecycle.append("save")
            if state.save_error:
                raise state.save_error
            state.saved.append(state.pending.copy())
            state.pending.clear()

        def clear_episode_buffer(self):
            state.lifecycle.append("discard")
            if state.clear_error:
                raise state.clear_error
            state.pending.clear()

        def finalize(self):
            state.lifecycle.append("finalize")

    class Listener:
        def stop(self):
            state.lifecycle.append("listener_stop")

    def init_keyboard_listener():
        state.events = dict(stop_recording=False, exit_early=False, rerecord_episode=False)
        if state.listener_hook:
            state.listener_hook()
        return Listener(), state.events

    def record_loop(**kwargs):
        state.calls.append("record" if "dataset" in kwargs else "reset")
        state.common = kwargs
        assert isinstance(kwargs["teleop"], list) and len(kwargs["teleop"]) == 2
        # The real vendor loop consumes this flag on early exit.
        if kwargs["events"]["exit_early"]:
            kwargs["events"]["exit_early"] = False
            return
        assert state.phases, "Worker started an unexpected recording/reset phase"
        phase = state.phases.pop(0)
        phase(kwargs)
        kwargs["events"]["exit_early"] = False

    config = lambda **kw: types.SimpleNamespace(**kw)
    stubs = {
        "lerobot.configs.video": dict(RGBEncoderConfig=config),
        "lerobot.datasets": dict(LeRobotDataset=Dataset),
        "lerobot.processor": dict(make_default_processors=lambda: (None, None, None)),
        "lerobot.robots.lekiwi": dict(LeKiwiClient=Device, LeKiwiClientConfig=config),
        "lerobot.scripts.lerobot_record": dict(record_loop=record_loop),
        "lerobot.teleoperators.keyboard": dict(KeyboardTeleop=Keyboard, KeyboardTeleopConfig=config),
        "lerobot.teleoperators.so_leader": dict(SO101Leader=Device, SO101LeaderConfig=config),
        "lerobot.utils.constants": dict(ACTION="action", OBS_STR="observation"),
        "lerobot.utils.feature_utils": dict(hw_to_dataset_features=lambda *a: {}),
        "lerobot.utils.keyboard_input": dict(init_keyboard_listener=init_keyboard_listener),
        "lekiwi_runtime_config": dict(make_camera_configs=lambda cfg: state.cameras),
    }
    for full, attrs in stubs.items():
        parts = full.split(".")
        for i in range(1, len(parts)):
            name = ".".join(parts[:i])
            if name not in sys.modules:
                package = types.ModuleType(name)
                package.__path__ = []
                monkeypatch.setitem(sys.modules, name, package)
        stub = types.ModuleType(full)
        stub.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, full, stub)
    state.cfg = dict(
        dataset_root=str(tmp_path / "data"), task="Move an object", robot_id="lekiwi",
        leader_port="fake", leader_id="leader", dataset_repo_id="local/test", fps=30,
        episodes=1, episode_time_s=30.0, reset_time_s=2.0,
        front_camera="/dev/video0", wrist_camera="/dev/video2", front_rotation=180, wrist_rotation=90,
    )
    state.run = lambda: worker["record"](state.cfg, 5565, 5566)
    return state


def capture(state, label, **events):
    def phase(kwargs):
        state.pending.append(label)
        kwargs["events"].update(events)
    return phase


def test_r_during_reset_discards_pending_episode_and_retries(recording):
    s = recording
    s.cfg["episodes"] = 2
    s.phases = [
        capture(s, "rejected"), lambda kw: kw["events"].update(rerecord_episode=True),
        capture(s, "accepted-1"), lambda kw: None, capture(s, "accepted-2"),
    ]
    s.run()
    assert s.saved == [["accepted-1"], ["accepted-2"]]
    assert s.lifecycle.count("discard") == 1
    assert s.lifecycle.count("finalize") == 1
    assert all(not device.is_connected for device in s.devices)
    assert s.lifecycle.count("listener_stop") == 1


def test_r_during_record_discards_and_does_not_consume_episode_count(recording):
    s = recording
    s.phases = [capture(s, "rejected", rerecord_episode=True), lambda kw: None, capture(s, "accepted")]
    s.run()
    assert s.saved == [["accepted"]]
    assert s.calls == ["record", "reset", "record"]


def test_empty_episode_does_not_consume_requested_episode_count(recording):
    s = recording
    s.phases = [lambda kw: None, capture(s, "accepted")]
    s.run()
    assert s.saved == [["accepted"]]


def test_quit_during_reset_saves_pending_and_stops(recording):
    s = recording
    s.cfg["episodes"] = 2
    s.phases = [capture(s, "accepted"), lambda kw: kw["events"].update(stop_recording=True, exit_early=True)]
    s.run()
    assert s.saved == [["accepted"]]
    assert s.calls == ["record", "reset"]


@pytest.mark.parametrize("when", ["connect", "listener"])
def test_signal_before_listener_returns_remains_latched(recording, when):
    s = recording
    interrupt = lambda *_: s.handlers[s.worker["signal"].SIGTERM](None, None)
    if when == "connect":
        s.connect_hook = interrupt
    else:
        s.listener_hook = interrupt
    s.run()
    assert s.calls == []
    assert s.saved == []
    assert s.lifecycle.count("listener_stop") == 1
    assert all(not device.is_connected for device in s.devices)


def test_recording_error_salvages_valid_pending_and_finalizes(recording):
    s = recording
    def fail(kwargs):
        s.pending.append("valid frame")
        raise RuntimeError("observation failed")
    s.phases = [fail]
    with pytest.raises(RuntimeError, match="observation failed"):
        s.run()
    assert s.saved == [["valid frame"]]
    assert s.lifecycle.count("finalize") == 1
    assert s.lifecycle.count("listener_stop") == 1
    assert all(not device.is_connected for device in s.devices)


def test_failed_save_is_not_retried_on_error(recording):
    s = recording
    s.phases = [capture(s, "valid frame")]
    s.save_error = RuntimeError("encoder failed")
    with pytest.raises(RuntimeError, match="encoder failed"):
        s.run()
    assert s.lifecycle.count("save") == 1
    assert s.lifecycle.count("finalize") == 1
    assert s.lifecycle.count("listener_stop") == 1


def test_discarded_episode_is_not_salvaged_if_clearing_fails(recording):
    s = recording
    s.phases = [capture(s, "rejected", rerecord_episode=True), lambda kw: None]
    s.clear_error = RuntimeError("discard failed")
    with pytest.raises(RuntimeError, match="discard failed"):
        s.run()
    assert s.saved == []
    assert "save" not in s.lifecycle
    assert s.lifecycle.count("finalize") == 1


def test_record_client_uses_configured_cameras_and_nonconflicting_speed_keys(recording):
    s = recording
    def check(kwargs):
        config = kwargs["robot"].config
        assert config.cameras is s.cameras
        assert config.teleop_keys["speed_up"] == "+"
        assert config.teleop_keys["speed_down"] == "-"
        assert config.teleop_keys["forward"] == "w"
        assert config.teleop_keys["rotate_left"] == "z"
        s.pending.append("frame")
    s.phases = [check]
    s.run()


def test_esc_release_keeps_base_keyboard_connected_until_graceful_cleanup(recording):
    s = recording
    def press_esc(kwargs):
        keyboard = kwargs["teleop"][1]
        keyboard._on_release("esc")
        assert keyboard.is_connected, "Esc must not disconnect the keyboard before record_loop exits"
        assert keyboard.event_queue.get_nowait() == ("esc", False)
        s.pending.append("valid frame")
        kwargs["events"].update(stop_recording=True, exit_early=True)
    s.phases = [press_esc]
    s.run()
    assert s.saved == [["valid frame"]]


def test_reset_error_does_not_salvage_r_rejected_frames(recording):
    s = recording
    def fail(kwargs):
        raise RuntimeError("reset failed")
    s.phases = [capture(s, "rejected", rerecord_episode=True), fail]
    with pytest.raises(RuntimeError, match="reset failed"):
        s.run()
    assert s.saved == []
    assert "save" not in s.lifecycle
    assert s.lifecycle.count("finalize") == 1


def test_policy_rejects_camera_mismatch_before_building_context(recording, tmp_path, monkeypatch):
    s = recording
    s.cfg.update(policy_path=str(tmp_path), policy_device="cpu", policy_duration_s=10)
    model = types.SimpleNamespace(type="act")
    def validate(policy, cameras):
        assert policy is model and cameras is s.cameras
        raise ValueError("policy camera mismatch")
    monkeypatch.setattr(sys.modules["lekiwi_runtime_config"], "validate_policy_cameras", validate, raising=False)
    attrs = {
        "lerobot.configs": dict(PreTrainedConfig=types.SimpleNamespace(from_pretrained=lambda path: model)),
        "lerobot.inference": dict(SyncInferenceConfig=lambda: None),
        "lerobot.rollout": dict(BaseStrategyConfig=lambda: None, RolloutConfig=lambda **kw: kw,
                                build_rollout_context=lambda *a: pytest.fail("context built before camera validation")),
        "lerobot.rollout.strategies": dict(BaseStrategy=object),
        "lerobot.utils.process": dict(ProcessSignalHandler=lambda **kw: types.SimpleNamespace(shutdown_event=None)),
    }
    for name, values in attrs.items():
        module = types.ModuleType(name)
        module.__dict__.update(values)
        monkeypatch.setitem(sys.modules, name, module)
    with pytest.raises(ValueError, match="policy camera mismatch"):
        s.worker["policy"](s.cfg, 5565, 5566)


def test_unavailable_base_keyboard_allows_arm_recording_with_zero_base_keys(recording):
    s = recording
    def no_desktop(kwargs):
        keyboard = kwargs["teleop"][1]
        keyboard.is_connected = False
        assert keyboard.get_action() == {}
        s.pending.append("arm-only frame")
    s.phases = [no_desktop]
    s.run()
    assert s.saved == [["arm-only frame"]]
    assert s.lifecycle.count("finalize") == 1


def test_available_base_keyboard_keeps_forward_keys(recording):
    s = recording
    def with_desktop(kwargs):
        assert kwargs["teleop"][1].get_action() == {"w": None}
        s.pending.append("frame")
    s.phases = [with_desktop]
    s.run()
    assert s.saved == [["frame"]]
