"""Resolve launch/worker paths without ROS imports, sockets or subprocesses."""

import importlib.util
from pathlib import Path
import runpy
import sys
from types import ModuleType, SimpleNamespace

import pytest

PACKAGE = Path(__file__).resolve().parents[1]


def install_module(monkeypatch, name, **members):
    module = ModuleType(name)
    module.__dict__.update(members)
    monkeypatch.setitem(sys.modules, name, module)


def launch_description(monkeypatch):
    class Action:
        def __init__(self, *args, **kwargs):
            self.__dict__.update(kwargs)

    class Argument:
        def __init__(self, name, default_value):
            self.name, self.default = name, default_value

    class Config:
        def __init__(self, name):
            self.name = name

    class Join:
        def __init__(self, parts):
            self.parts = parts

    install_module(monkeypatch, "launch", LaunchDescription=lambda entities: entities)
    install_module(monkeypatch, "launch.actions", DeclareLaunchArgument=Argument, EmitEvent=Action,
                   ExecuteProcess=Action, RegisterEventHandler=Action)
    install_module(monkeypatch, "launch.event_handlers", OnProcessExit=Action)
    install_module(monkeypatch, "launch.events", Shutdown=Action)
    install_module(monkeypatch, "launch.substitutions", LaunchConfiguration=Config,
                   PathJoinSubstitution=Join)
    install_module(monkeypatch, "launch_ros.actions", Node=Action)
    description = runpy.run_path(str(PACKAGE / "launch/real.launch.py"))["generate_launch_description"]()
    arguments = {entry.name: entry.default for entry in description if isinstance(entry, Argument)}

    def resolve(value, context):
        if isinstance(value, Config):
            return resolve(context.get(value.name, arguments.get(value.name)), context)
        if isinstance(value, Join):
            return str(Path(*(resolve(part, context) for part in value.parts)))
        if isinstance(value, list):
            return [resolve(part, context) for part in value]
        if isinstance(value, dict):
            return {k: resolve(v, context) for k, v in value.items()}
        return value

    host = next(entry for entry in description if hasattr(entry, "cmd"))
    bridge = next(entry for entry in description if getattr(entry, "executable", None) == "bridge")
    return host, bridge, arguments, resolve


@pytest.mark.parametrize("context,expected_root", [({}, "/home/xiao/Lekiwi"),
    ({"project_root": "/tmp/relocated project", "task_python": "/custom conda/python",
      "config": "/configs/selected runtime.json"}, "/tmp/relocated project")])
def test_real_launch_resolves_host_and_bridge_in_same_project(monkeypatch, context, expected_root):
    monkeypatch.delenv("LEKIWI_TASK_PYTHON", raising=False)
    host, bridge, _, resolve = launch_description(monkeypatch)
    cmd = resolve(host.cmd, context)
    parameters = resolve(bridge.parameters[0], context)
    assert cmd == [context.get("task_python", "/home/xiao/miniconda3/envs/lerobot/bin/python"),
                   expected_root + "/ros2_ws/runtime/start_host.py", "--config",
                   context.get("config", expected_root + "/ros2_ws/config/runtime.json")]
    assert parameters["project_root"] == expected_root
    assert parameters["task_python"] == cmd[0]
    assert parameters["task_config"] == cmd[-1]
    assert parameters["allow_tasks"] is True


def make_bridge(monkeypatch, **overrides):
    class Node:
        def __init__(self, *args, **kwargs):
            self.parameters = {}

        def declare_parameter(self, key, value):
            self.parameters[key] = overrides.get(key, value)
            return SimpleNamespace(value=self.parameters[key])

        def create_publisher(self, *args):
            return None

        create_subscription = create_publisher
        create_service = create_publisher
        create_timer = create_publisher

        def get_logger(self):
            return SimpleNamespace(info=lambda *_: None)

    install_module(monkeypatch, "rclpy")
    install_module(monkeypatch, "rclpy.node", Node=Node)
    install_module(monkeypatch, "rclpy.qos", qos_profile_sensor_data=object())
    for name, members in {"geometry_msgs.msg": ("Twist", "TwistStamped"),
                          "sensor_msgs.msg": ("Image", "JointState"),
                          "std_msgs.msg": ("Float64", "String"),
                          "std_srvs.srv": ("SetBool", "Trigger")}.items():
        install_module(monkeypatch, name, **{member: type(member, (), {}) for member in members})
    monkeypatch.syspath_prepend(str(PACKAGE))
    spec = importlib.util.spec_from_file_location("lekiwi_ros2_bridge._path_test_bridge",
                                               PACKAGE / "lekiwi_ros2_bridge/bridge_node.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # The production TaskManager is passive until start(); the transport must never open sockets.
    monkeypatch.setattr(module, "Transport", lambda **_: None)
    return module.BridgeNode()


@pytest.mark.parametrize("root", ["/home/xiao/Lekiwi", "/tmp/relocated project"])
def test_worker_defaults_follow_project_parameter(monkeypatch, root):
    monkeypatch.delenv("LEKIWI_TASK_PYTHON", raising=False)
    overrides = {} if root == "/home/xiao/Lekiwi" else {"project_root": root, "task_python": "/custom/python"}
    node = make_bridge(monkeypatch, **overrides)
    assert node.tasks.runner == root + "/ros2_ws/runtime/task_runner.py"
    assert node.tasks.config == root + "/ros2_ws/config/runtime.json"
    assert node.tasks.log_dir == Path(root) / "logs/tasks"
    assert node.tasks.python == overrides.get("task_python", "/home/xiao/miniconda3/envs/lerobot/bin/python")
    assert node.expected_cameras == {"front", "wrist"}


def test_explicit_worker_paths_remain_supported(monkeypatch):
    node = make_bridge(monkeypatch, project_root="/tmp/relocated project", task_runner="/custom/runner.py",
                       task_config="/custom/runtime.json", task_log_dir="/custom/logs")
    assert (node.tasks.runner, node.tasks.config, node.tasks.log_dir) == (
        "/custom/runner.py", "/custom/runtime.json", Path("/custom/logs"))
