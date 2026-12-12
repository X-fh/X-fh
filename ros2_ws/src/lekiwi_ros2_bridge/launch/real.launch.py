from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, ExecuteProcess, RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node


def generate_launch_description():
    project_root = LaunchConfiguration("project_root")
    task_python = LaunchConfiguration("task_python")
    config = LaunchConfiguration("config")
    host = ExecuteProcess(
        cmd=[
            task_python,
            PathJoinSubstitution([project_root, "ros2_ws", "runtime", "start_host.py"]),
            "--config",
            config,
        ],
        output="screen",
    )
    bridge = Node(
        package="lekiwi_ros2_bridge",
        executable="bridge",
        sigterm_timeout="40",
        sigkill_timeout="5",
        output="screen",
        parameters=[{
            "project_root": project_root, "task_python": task_python,
            "task_config": config, "allow_tasks": True,
        }],
    )
    return LaunchDescription(
        [
            DeclareLaunchArgument("project_root", default_value="/home/xiao/Lekiwi"),
            DeclareLaunchArgument("task_python", default_value="/home/xiao/miniconda3/envs/lerobot/bin/python"),
            DeclareLaunchArgument("config", default_value=PathJoinSubstitution([
                project_root, "ros2_ws", "config", "runtime.json",
            ])),
            host,
            bridge,
            RegisterEventHandler(OnProcessExit(target_action=host, on_exit=[EmitEvent(event=Shutdown())])),
            RegisterEventHandler(OnProcessExit(target_action=bridge, on_exit=[EmitEvent(event=Shutdown())])),
        ]
    )
