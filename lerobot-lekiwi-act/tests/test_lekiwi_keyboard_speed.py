"""The real client maps a held speed key once, independent of the control-loop rate."""

import pytest

from lerobot.robots.lekiwi import LeKiwiClient, LeKiwiClientConfig


@pytest.fixture(params=[None, ("+", "-")], ids=["vendor-r-f", "recording-plus-minus"])
def client(request, tmp_path):
    config = LeKiwiClientConfig(remote_ip="127.0.0.1", cameras={}, calibration_dir=tmp_path)
    if request.param:
        config.teleop_keys = config.teleop_keys | dict(zip(("speed_up", "speed_down"), request.param))
    return LeKiwiClient(config)


def test_holding_speed_up_or_down_changes_one_level_until_release(client):
    up, down = (client.teleop_keys[key] for key in ("speed_up", "speed_down"))
    for _ in range(120):
        assert client._from_keyboard_to_base_action({"w": None, up: None}) == {
            "x.vel": 0.2, "y.vel": 0.0, "theta.vel": 0.0}
    client._from_keyboard_to_base_action({"w": None})
    assert client._from_keyboard_to_base_action({"w": None, up: None})["x.vel"] == 0.3
    client._from_keyboard_to_base_action({"w": None})
    for _ in range(120):
        assert client._from_keyboard_to_base_action({"w": None, down: None})["x.vel"] == 0.2
    client._from_keyboard_to_base_action({"w": None})
    assert client._from_keyboard_to_base_action({"w": None, down: None})["x.vel"] == 0.1


def test_up_and_down_press_edges_are_independent(client):
    up, down = (client.teleop_keys[key] for key in ("speed_up", "speed_down"))
    assert client._from_keyboard_to_base_action({up, "w"})["x.vel"] == 0.2
    assert client._from_keyboard_to_base_action({up, down, "w"})["x.vel"] == 0.1
    for _ in range(60):
        assert client._from_keyboard_to_base_action({up, "w"})["x.vel"] == 0.1
    client._from_keyboard_to_base_action(set())
    assert client._from_keyboard_to_base_action({up, "w"})["x.vel"] == 0.2


def test_speed_edges_preserve_axes_opposite_key_cancellation_and_no_motion_on_speed_alone(client):
    up = client.teleop_keys["speed_up"]
    assert client._from_keyboard_to_base_action({up}) == {"x.vel": 0.0, "y.vel": 0.0, "theta.vel": 0.0}
    assert client._from_keyboard_to_base_action({up, "s", "a", "z"}) == {
        "x.vel": -0.2, "y.vel": 0.2, "theta.vel": 60.0}
    pressed = {up: None, "w": None, "s": None, "a": None, "d": None, "z": None, "x": None}
    original = pressed.copy()
    assert client._from_keyboard_to_base_action(pressed) == {"x.vel": 0.0, "y.vel": 0.0, "theta.vel": 0.0}
    assert pressed == original


def test_speed_change_at_a_bound_does_not_retrigger_when_other_key_is_released(client):
    up, down = (client.teleop_keys[key] for key in ("speed_up", "speed_down"))
    client._from_keyboard_to_base_action({up})
    client._from_keyboard_to_base_action(set())
    assert client._from_keyboard_to_base_action({up, "w"})["x.vel"] == 0.3
    assert client._from_keyboard_to_base_action({up, down, "w"})["x.vel"] == 0.2
    assert client._from_keyboard_to_base_action({up, "w"})["x.vel"] == 0.2


def test_equals_is_the_same_press_as_plus_only_when_plus_is_configured(client):
    if client.teleop_keys["speed_up"] == "+":
        assert client._from_keyboard_to_base_action({"=", "w"})["x.vel"] == 0.2
        assert client._from_keyboard_to_base_action({"+", "w"})["x.vel"] == 0.2
        assert client._from_keyboard_to_base_action({"=", "w"})["x.vel"] == 0.2
        client._from_keyboard_to_base_action({"w"})
        assert client._from_keyboard_to_base_action({"+", "w"})["x.vel"] == 0.3
    else:
        assert client._from_keyboard_to_base_action({"=", "+", "w"})["x.vel"] == 0.1
