#!/usr/bin/env bash
# LeKiwi 第 3 节 ROS mock 联调 —— 一键脚本
# 用法（在三个独立的 Bash 终端里分别执行）：
#   终端 A:  bash "$HOME/Projects/lekiwi-ros2-humble/run_mock_ros.sh" A
#   终端 B:  bash "$HOME/Projects/lekiwi-ros2-humble/run_mock_ros.sh" B
#   终端 C:  bash "$HOME/Projects/lekiwi-ros2-humble/run_mock_ros.sh" C

# 先退出可能存在的 Conda 环境，回到系统 Python 3.10
while [ -n "$CONDA_PREFIX" ]; do
    conda deactivate 2>/dev/null || break
done

# 清理旧项目的搜索路径
unset PYTHONPATH AMENT_PREFIX_PATH COLCON_PREFIX_PATH

# 加载 ROS 2 Humble、项目 venv、已构建的桥接包
source /opt/ros/humble/setup.bash
source "$HOME/Projects/lekiwi-ros2-humble/.venvs/ros2/bin/activate"
source "$HOME/Projects/lekiwi-ros2-humble/ros2_ws/install/local_setup.bash"

# 进入同一个 ROS 通信组，且只与本机通信
export ROS_DOMAIN_ID=92 ROS_LOCALHOST_ONLY=1

# 校验环境是否统一
printf 'domain=%s localhost=%s\n' "$ROS_DOMAIN_ID" "$ROS_LOCALHOST_ONLY"

ROLE="${1:-}"

case "$ROLE" in
  A)
    echo ">> 终端 A：启动 mock（保持运行，看日志）"
    ros2 launch lekiwi_ros2_bridge mock.launch.py
    ;;
  B)
    echo ">> 终端 B：查看状态与速度"
    echo "--- 1. 等一条 /lekiwi/status（应含 host_connected=true）---"
    ros2 topic echo /lekiwi/status std_msgs/msg/String --once --no-daemon
    echo "--- 2. 当前话题列表 ---"
    ros2 topic list --no-daemon
    echo "--- 3. 持续听 /lekiwi/base_velocity 的前后速度（Ctrl+C 结束）---"
    ros2 topic echo /lekiwi/base_velocity geometry_msgs/msg/TwistStamped \
      --field twist.linear.x --no-daemon
    ;;
  C)
    echo ">> 终端 C：发送 2 秒模拟前进指令（速率 5，共 10 次）"
    ros2 topic pub /cmd_vel geometry_msgs/msg/Twist \
      '{linear: {x: 0.1}}' --rate 5 --times 10
    ;;
  *)
    echo "用法：bash run_mock_ros.sh A|B|C"
    echo "  A = 启动 mock（保持运行）"
    echo "  B = 查看状态和速度"
    echo "  C = 发送前进指令"
    ;;
esac
