# LeKiwi ROS2 Humble 封装

[失联保持、启动反馈和推理停止修复](../docs/remaining-runtime-fixes-2026-12-12.md)

[采集顺序与按键：先保存，再复位](../docs/record-save-reset-2026-12-12.md)

[录制就绪、调速与配置选择修复](../docs/record-readiness-fixes-2026-12-12.md)

[本轮六项审查修复](../docs/audit-fixes-2026-12-12.md)

本版采集和 ACT 的 `observation.state`、`action` 均为 6 维机械臂/夹爪位置，另保存当前配置的相机图像。底盘由键盘独立控制，三轴速度不进入数据或模型输入输出。旧 9 维数据与模型不自动转换，新采集请选择新的 `dataset_root` 并训练 6 维模型。

完整操作流程见 [仓库根 README](../README.md)。本项目保持 front+wrist 双摄，主控、采集、部署共用 runtime/lekiwi_runtime_config.py。脚本从自身位置推导项目根目录，本文 /home/xiao/Lekiwi 是原 Linux 安装示例；换目录时替换命令路径并核对 JSON 中的数据目录。

位置：`/home/xiao/Lekiwi/ros2_ws`。原始源码保留在 `/home/xiao/Lekiwi/lerobot-lekiwi-act`，本工作空间新增 ROS2 接口、Python3.12 任务入口和启动脚本，不改 ACT 算法。

## 两个环境如何运行

| 环境 | 路径 | 用途 |
|---|---|---|
| ROS2 / Python3.10 | `/home/xiao/Lekiwi/.venvs/ros2` | ROS2 节点、消息、图像和控制仲裁 |
| LeRobot / Python3.12（Conda：`lerobot`） | `/home/xiao/miniconda3/envs/lerobot` | 官方主控、SO101 采集、ACT 训练和推理 |

ROS2 环境保留系统 numpy/OpenCV/rclpy 的二进制兼容性，只额外安装 pyzmq。LeRobot 使用名为 `lerobot` 的 Conda 环境及独立 PyTorch/CUDA 依赖，不替换系统 Python；原有 base、dora-rs 环境保持原样。

进入 LeRobot 环境：

```bash
conda activate lerobot
which python
```

解释器应为 `/home/xiao/miniconda3/envs/lerobot/bin/python`。退出使用 `conda deactivate`。如果当前非交互式 shell 没有加载 Conda，先执行 `source /home/xiao/miniconda3/etc/profile.d/conda.sh`。ROS2 的 Python3.10 环境独立保留，启动脚本会分别使用正确的解释器。

运行链路：ROS2 节点连接官方主控 `5555/5556`；录制客户端走 `5565/5566`；ACT 客户端走 `5575/5576`。桥接层复制观测，使 ROS2 与当前 LeRobot 任务同时获得图像；控制来源一次只选一个。使用这套封装时不要再直接运行连接 `5555/5556` 的旧 examples 脚本，否则会绕过仲裁并争抢主控观测。

## 先运行模拟模式

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/start.sh
```

不加参数默认 mock。它只启动合成图像/状态主控，使用独立的 `5655/5656` 端口，不导入舵机驱动。任务启动服务默认禁用。

另一个终端：

```bash
source /opt/ros/humble/setup.bash
source /home/xiao/Lekiwi/ros2_ws/install/setup.bash
ros2 topic list
ros2 topic echo /joint_states
ros2 topic echo /lekiwi/status
```

测试底盘指令（模拟模式下不会产生真实动作）：

```bash
ros2 topic pub --rate 10 /cmd_vel geometry_msgs/msg/Twist \
  '{linear: {x: 0.1, y: 0.0}, angular: {z: 0.0}}'
```

停止发布后约 0.3 秒底盘目标归零。节点启动/主控重连时不会自动恢复旧指令。

## 接真实硬件

编辑 `config/runtime.json`：实际车体/主臂串口、摄像头路径和旋转方向、与标定时相同的 ID、数据目录、任务描述、模型目录。当前这些设备路径只是占位配置。先通过官方 `lerobot-setup-motors` 和 `lerobot-calibrate` 完成电机 ID 设置与机械标定；环境是 `conda activate lerobot`。主臂用 `so101_leader`，车体用 `lekiwi`。

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/start.sh real
```

这条命令会连接真实硬件。主控运行时长默认一小时，host 看门狗上限默认 0.5 秒，本封装控制包的有效期最长 0.3 秒，以更早期限为准；到期停车并保持机械臂当前实测姿态。夹爪保持原始 0～100 标定值；机械臂旋转关节统一使用角度配置，ROS2 侧转换为弧度。`max_relative_target_degrees` 默认 180 度，限制每次机械臂目标与当前位置的差值，不代替按实际安装设置关节范围。

## ROS2 接口

| 接口 | 类型 / 单位 |
|---|---|
| `/cmd_vel` | `geometry_msgs/Twist`，x/y 为 m/s，z 为 rad/s |
| `/arm/joint_commands` | `sensor_msgs/JointState`，指定 name/position，五个旋转关节使用 rad；不是轨迹执行 action |
| `/joint_states` | 五个旋转关节状态，rad；不把归一化夹爪伪装为旋转关节 |
| `/lekiwi/gripper/command`、`/lekiwi/gripper/state` | `std_msgs/Float64`，范围 0～100，与官方标定一致 |
| `/camera/front/image_raw`、`/camera/wrist/image_raw` | `sensor_msgs/Image`，rgb8，传感器 QoS |
| `/lekiwi/base_velocity` | `geometry_msgs/TwistStamped`，轮速换算的底盘速度，不是定位或里程计 |
| `/lekiwi/status` | JSON 字符串，连接状态、控制模式、急停、任务 PID/退出码和日志路径 |
| `/lekiwi/use_ros`、`use_record`、`use_policy` | `std_srvs/Trigger`，切换控制来源并清空旧指令；后两者仅切换来源，不自动启动任务 |
| `/lekiwi/start_recording`、`stop_recording` | `std_srvs/Trigger`，启动/停止受管理的采集进程 |
| `/lekiwi/start_policy`、`stop_policy` | `std_srvs/Trigger`，启动/停止受管理的 ACT 部署进程 |
| `/lekiwi/estop` | `std_srvs/SetBool`，true 锁定停止，false 释放并回到 ROS 模式，等待新指令 |

关节名称依次为 `shoulder_pan`、`shoulder_lift`、`elbow_flex`、`wrist_flex`、`wrist_roll`。名字和目标数量必须对应，可只更新其中几个。默认底盘合成平移速度上限 0.3m/s，旋转速度上限 90°/s。

急停：

```bash
ros2 service call /lekiwi/estop std_srvs/srv/SetBool '{data: true}'
```

急停锁定后会拒绝控制指令并请求停止受管理任务。释放急停不会自动恢复运动。服务只在桥接层生效；桥接控制指令失联而硬件 host 仍在运行时，看门狗会停车并撤销旧机械臂目标，使其保持新鲜实测姿态；目标写入/回读失败会报告并阻止继续运动。没有发布虚构的 `/odom`、地图、TF 或相机内参；这份封装不包含导航或 MoveIt。

## 采集与 ACT

配置好主臂、标定、有效任务描述和一个未使用的数据目录后：

```bash
ros2 service call /lekiwi/start_recording std_srvs/srv/Trigger '{}'
ros2 service call /lekiwi/stop_recording std_srvs/srv/Trigger '{}'
```

每条按“录制 → 保存成功 → 人工复位 → 下一条”执行。N/右方向键结束录制并先保存，复位时按 N 提前结束间隔；R/左方向键只丢弃尚未保存的当前条，复位后重录，复位期间忽略 R；Q/Esc 保存有效当前片段后退出。底盘 +/- 调速，避免与 R 冲突；有效非空保存条目才计入 episodes。

采集进程使用 SO101 主臂控制机械臂、键盘控制底盘；需要本机可用的桌面键盘会话。通过纯 SSH 启动时，可能还需要按实际桌面会话配置 DISPLAY/XAUTHORITY。数据只保存到本地，不自动上传。中途停止会保存当前时序有效的部分 episode；漏采样造成时序无效的当前条会丢弃。停止请求立即切回 ROS/零速，后台进程可能还需时间编码和 finalize；等待状态显示任务退出，再开始新任务。

训练无需占用机器人或 ROS2：

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/train_act.sh
```

训练脚本自动从 `runtime.json` 读取 `dataset_root` 与 `dataset_repo_id`；选择另一份配置时设置 `LEKIWI_RUNTIME_CONFIG`。模型默认输出到实际项目根目录下的 `outputs/lekiwi_act`。默认 ACT 视觉骨干首次训练可能下载 ImageNet 权重。恢复示例：

```bash
conda activate lerobot
lerobot-train --config_path=/home/xiao/Lekiwi/outputs/lekiwi_act/checkpoints/last/pretrained_model/train_config.json --resume=true
```

把 `runtime.json` 中的 `policy_path` 填为实际 `pretrained_model` 目录，确认数据关节/图像与实机一致后：

```bash
ros2 service call /lekiwi/start_policy std_srvs/srv/Trigger '{}'
ros2 service call /lekiwi/stop_policy std_srvs/srv/Trigger '{}'
```

策略正常到时默认尝试机械臂/夹爪回到本次开始姿态，ACT 只预测 6 项机械臂目标，执行时与独立键盘底盘指令合成；回位期间底盘零速。显式 stop_policy、切源、急停会收回控制权，不继续后台回位。模型部署前校验双摄名称和 CHW 尺寸。

任务服务返回“启动”表示子进程已创建；加载模型、设备连接和后续退出情况以 `/lekiwi/status` 及 `/home/xiao/Lekiwi/logs/tasks/` 的日志为准。不会同时启动采集和 ACT；待旧任务退出后再启动新任务。

## 构建与验证

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/build.sh
bash /home/xiao/Lekiwi/ros2_ws/scripts/test.sh
```

测试使用独立 ROS_DOMAIN_ID=91 和临时端口，不连接真实设备。脚本分别用 ROS Python 3.10 与 LEKIWI_TASK_PYTHON 指向的 LeRobot Python 3.12+ 执行对应测试；两套环境均需 pytest。消息时效检查使用 host 记录的源头采样时间，ROS 消息时间戳使用节点的 ROS 时钟；目前没有相机标定和传感器硬件时间同步，也不提供相机硬件曝光时间。

本次跨项目统一修复的行为、数据格式和配置兼容要求见 [统一修复说明](../docs/unified-repair-2026-12-12.md)。
