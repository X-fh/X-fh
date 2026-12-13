# X-fh：LeKiwi 双相机 ROS 2 Humble + ACT

[失联保持、启动反馈和推理停止修复](docs/remaining-runtime-fixes-2026-12-12.md)

[采集顺序与按键：先保存，再复位](docs/record-save-reset-2026-12-12.md)

[录制就绪、调速与配置选择修复](docs/record-readiness-fixes-2026-12-12.md)

[本轮六项审查修复](docs/audit-fixes-2026-12-12.md)

[统一修复、遥操频率及 v3 数据/ACT 说明](docs/unified-repair-2026-12-12.md)

本项目使用 SO101 主臂控制 LeKiwi 从臂与夹爪，键盘控制底盘，通过 **front + wrist 两台相机**采集演示数据，训练并部署 ACT 策略。

当前双摄参数保持为：

| 相机 | 设备 | 输出宽×高 | 旋转 | 格式 / 频率 |
|---|---|---|---|---|
| front | `/dev/video0` | 640×480 | 180° | MJPG / 30 FPS |
| wrist | `/dev/video2` | 480×640 | 90° | MJPG / 30 FPS |

主控、采集与部署共用 [相机配置](ros2_ws/runtime/lekiwi_runtime_config.py)，不会套用单 wrist 项目的设置。两路图像特征分别为 `observation.images.front` 与 `observation.images.wrist`。

## 1. 环境与配置

项目分为两个环境：ROS 2 Humble 使用基于系统 Python 3.10 的项目虚拟环境 `.venvs/ros2`，LeRobot 使用 Conda `lerobot`、Python 3.12 或以上。不要将 LeRobot 安装到 ROS 的 Python 3.10 环境。

ROS 环境需能导入 rclpy、pyzmq、pytest、catkin_pkg，并能运行 colcon；LeRobot 环境也需要 pytest 才能运行对应的回归测试。构建和运行 ROS 时使用独立终端，标定、训练使用 Conda 终端。

本项目沿用 [LeRobot 精简副本](lerobot-lekiwi-act/README.md) 的现有接口。这里只移植采集、回位和脚本修复，没有整体替换该副本。

以下命令以 Linux 项目目录 `/home/xiao/Lekiwi` 为例。脚本会从自身位置确定项目根目录；项目在其他位置时，替换命令中的项目路径即可。设备、数据等配置中的绝对路径仍需按实际电脑填写。

```bash
source /home/xiao/miniconda3/etc/profile.d/conda.sh
conda activate lerobot
cd /home/xiao/Lekiwi

python --version
python -c "import lerobot; print(lerobot.__file__)"
```

导入的源码应位于当前项目的 `lerobot-lekiwi-act/src/lerobot/`。

编辑 [runtime.json](ros2_ws/config/runtime.json)：

```bash
nano /home/xiao/Lekiwi/ros2_ws/config/runtime.json
```

确认 `robot_port=/dev/ttyACM0`、`leader_port=/dev/ttyACM1` 与实际控制板对应，两台相机设备有效。修改占位的 `task`，例如写清楚实际抓取、放置的任务；训练完成后再填写 `policy_path`。

## 2. 主从臂标定

标定前停止占用串口的主控、采集等进程。在上述 Conda 环境中执行。

### 仅首次配置或更换电机时设置 ID

已有正确 ID、波特率的整机直接跳过本节，不要在每次启动前重设 ID。全新或更换电机时，按程序提示逐个单独连接电机，完成后恢复串联；不能保持整条电机总线连接后一路按 Enter。

车体电机初始化：

```bash
python -m lerobot.scripts.lerobot_setup_motors \
  --robot.type=lekiwi --robot.port=/dev/ttyACM0 \
  --robot.id=lekiwi --robot.cameras='{}'
```

主臂初始化：

```bash
python -m lerobot.scripts.lerobot_setup_motors \
  --teleop.type=so101_leader --teleop.port=/dev/ttyACM1 \
  --teleop.id=so101_leader
```

### 从臂与主臂标定

车体从臂：

```bash
python -m lerobot.scripts.lerobot_calibrate \
  --robot.type=lekiwi --robot.port=/dev/ttyACM0 \
  --robot.id=lekiwi --robot.use_degrees=true --robot.cameras='{}'
```

SO101 主臂：

```bash
python -m lerobot.scripts.lerobot_calibrate \
  --teleop.type=so101_leader --teleop.port=/dev/ttyACM1 \
  --teleop.id=so101_leader --teleop.use_degrees=true
```

标定无需相机，所以车体命令临时传 `cameras={}`，后续运行仍启用双摄。已有标定时 Enter 表示复用，输入 `c` 再按 Enter 表示重标。按提示先将关节移至活动范围中间，再扫描肩、肘、腕俯仰与夹爪的可用范围，等待 `Calibration saved to ...`。腕旋转和底盘轮子由程序处理全编码器范围，无需强行转满一圈。

标定 ID 必须与运行配置的 `robot_id`、`leader_id` 一致，后续使用同一用户及缓存环境变量运行。

## 3. 构建与启动

代码更新后先构建；只修改 JSON 不需要重新构建：

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/build.sh
```

终端 A 启动真机，保持运行：

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/start.sh real
```

选择另一份配置时：

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/start.sh real /实际路径/runtime.json
```

终端 B 加载 ROS 和已构建的包：

```bash
source /opt/ros/humble/setup.bash
source /home/xiao/Lekiwi/ros2_ws/install/setup.bash
ros2 topic echo /lekiwi/status --once
```

确认 `host_connected=true`、`estop=false` 后启动任务。下面的 ROS 服务均在此终端执行。服务回复“启动成功”只表示子进程创建完成，设备连接或模型加载结果还要看状态与日志。

## 4. 主臂遥操作与数据采集

本项目的采集任务包含主臂＋键盘遥操作。不要同时运行直接连接主控默认端口的官方示例，避免争抢观测和绕过控制仲裁。本版没有独立的 `start_teleop` 服务。

### 参数

| 配置项 | 当前默认值 | 含义 |
|---|---|---|
| `episodes` | 2 | 本次会话最多保存的非空演示条数 |
| `episode_time_s` | 30.0 | 单条最长秒数 |
| `reset_time_s` | 10.0 | 条间人工复位秒数，不录数据 |
| `fps` | 30 | 相机和数据采样频率 |
| `follow_hz` | 60 | 主臂读取和目标发送频率，须不低于 `fps` |
| `control_hz` | 60 | host 串口控制频率 |
| `task` | 占位文字，须修改 | 与实际演示一致的任务描述 |
| `dataset_repo_id` | `local/lekiwi_demo` | 本地数据集逻辑名称 |
| `dataset_root` | `/home/xiao/Lekiwi/data/lekiwi_demo` | 本地数据目录 |

例如，采集 50 条、每条 45 秒、人工复位 15 秒，只修改原配置的 `episodes=50`、`episode_time_s=45.0`、`reset_time_s=15.0`，保留其他字段。

当前入口不支持追加已有数据目录。每次新会话选择一个尚不存在的目录，不要提前创建最终目录；再次采集可以同时改为 `local/lekiwi_demo_v2` 和 `/home/xiao/Lekiwi/data/lekiwi_demo_v2`。已有数据不会被移动或覆盖。

### 启动

```bash
ros2 service call /lekiwi/start_recording std_srvs/srv/Trigger '{}'
```

看到日志 `Recording ready` 后开始演示，第一条自动开始。机械臂和夹爪跟随主臂，底盘按键如下：

| 按键 | 作用 |
|---|---|
| 小写 `w/s` | 前进 / 后退 |
| 小写 `a/d` | 向左 / 向右平移 |
| 小写 `z/x` | 左旋 / 右旋 |
| `+/-` | 提高 / 降低速度档位，避免 R 与重录冲突 |
| `N` 或 `→` | 结束当前录制，先保存再复位；复位时再按可提前进入下一条 |
| `R` 或 `←` | 丢弃尚未保存的当前条，复位后重录；复位时忽略 R，已保存条目保留 |
| `Q` 或 `Esc` | 结束采集，保存未被丢弃的有效当前条并收尾 |

三档平移速度为 0.1/0.2/0.3 m/s，旋转速度为 30/60/90°/s。N/R/Q 大小写均接受；底盘建议英文小写，关闭 Caps Lock。

R 后会保留不录数据的复位窗口，可按 N 提前结束。复位需要人恢复场景和机械臂姿态，不是自动归位。最后一条正常录完后直接结束，不再等待条间复位。重录与空条目不计入保存条数。

连续底盘控制需要可用的桌面键盘后端，Linux 通常使用 X11；后台纯 SSH 不保证收到按键。无按键时仍按计时分段，也可用服务停止。

### 停止与保存

```bash
ros2 service call /lekiwi/stop_recording std_srvs/srv/Trigger '{}'
```

停止会收回采集控制权并发送零底盘速度，后台继续编码、保存和 finalize。等待 `Dataset finalized locally`，状态中 `task.pid=null` 后，再启动其他任务或训练。程序遇到一般录制异常时会尽量保存有效待保存帧并收尾，但存储或编码失败时不保证能挽救数据。

默认数据保存在 `/home/xiao/Lekiwi/data/lekiwi_demo/`，含 `meta/`、`data/`、`videos/`。双摄图像形状分别为 front `(3,480,640)`、wrist `(3,640,480)`。

`observation.state` 和 `action` 都是 6 维机械臂/夹爪位置；`x.vel`、`y.vel`、`theta.vel` 不写入数据。ACT 只预测机械臂，推理时底盘由键盘独立控制。旧 9 维数据和模型不自动转换，与本版 6 维部署入口不兼容；新采集请选择新 `dataset_root` 并重新训练。

## 5. ACT 训练与参数

训练不需要机器人或 ROS 保持运行。默认读取运行配置中的数据集名称和目录：

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/train_act.sh --trackio.enable=false
```

默认输出 `<项目根目录>/outputs/lekiwi_act`。已有输出目录不能作为新实验输出，需要换新目录或断点恢复。自定义示例：

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/train_act.sh \
  --steps=50000 --batch_size=8 \
  --policy.optimizer_lr=1e-5 --policy.optimizer_lr_backbone=1e-5 \
  --save_freq=5000 --log_freq=100 \
  --output_dir=/home/xiao/Lekiwi/outputs/lekiwi_act_v2 \
  --job_name=lekiwi_act_v2 --trackio.enable=false
```

| 参数 | 默认值 | 含义 |
|---|---:|---|
| `--steps` | 100000 | 小批次训练循环总次数 |
| `--batch_size` | 8 | 每步样本数；增大会增加显存需求 |
| `--policy.optimizer_lr` | 1e-5 | ACT 非视觉骨干学习率 |
| `--policy.optimizer_lr_backbone` | 1e-5 | 视觉骨干学习率 |
| `--policy.optimizer_weight_decay` | 1e-4 | AdamW 权重衰减 |
| `--policy.chunk_size` | 100 | 模型一次预测的动作步数；30 FPS 下约 3.33 秒 |
| `--policy.n_action_steps` | 100 | 每次预测后执行多少步再重新预测，不能大于 chunk_size |
| `--save_freq` | 20000 | checkpoint 保存间隔，最后一步也保存 |
| `--log_freq` | 200 | 指标输出间隔 |
| `--num_workers` | 4 | 数据加载子进程数 |
| `--dataset.eval_split` | 0 | 按 episode 留出的验证比例 |
| `--eval_steps` | 0 | 验证 loss 的计算间隔，0 表示关闭 |

新训练的命令末尾参数覆盖默认值。学习率使用 `--policy.optimizer_lr`，默认 ACT 预设可能覆盖直接指定的 `--optimizer.lr`。若需要离线验证，在训练命令中同时加入 `--dataset.eval_split=0.1 --eval_steps=1000`；验证 loss 不等于真机成功率。

单卡、默认梯度累积为 1 时，近似 `epoch = steps × batch_size ÷ 训练集帧数`。采集条数不是训练轮数；chunk_size 不乘进这个公式。训练读取数据集元数据的 FPS，修改 JSON 不会重采样旧数据，采集与推理应保持相同频率。

`--policy.push_to_hub=false` 关闭模型发布；若不使用 Trackio，按示例加 `--trackio.enable=false`。默认视觉骨干首次训练可能下载 ImageNet 权重。

选择另一份运行配置时，训练应读取同一文件：

```bash
LEKIWI_RUNTIME_CONFIG=/实际路径/runtime.json \
  bash /home/xiao/Lekiwi/ros2_ws/scripts/train_act.sh --trackio.enable=false
```

### 断点恢复

进入 Conda 环境后：

```bash
lerobot-train \
  --config_path=/home/xiao/Lekiwi/outputs/lekiwi_act/checkpoints/last/pretrained_model/train_config.json \
  --resume=true --trackio.enable=false
```

将路径替换成实际训练输出。要把累计目标延长到 150000 步，在恢复命令末尾加 `--steps=150000`。恢复依赖完整 checkpoint，包括 `pretrained_model` 和同级 `training_state`，只复制权重文件不足以完整恢复。

## 6. ACT 推理与回位

在 `runtime.json` 中填写实际模型位置，例如：

```json
{
  "policy_path": "/home/xiao/Lekiwi/outputs/lekiwi_act/checkpoints/last/pretrained_model",
  "policy_device": "cuda",
  "policy_duration_s": 60
}
```

这里只展示需要修改的字段，不要用它覆盖整份配置。模型必须是 ACT，且包含与运行配置一致的两路图像名称和尺寸。程序会在连接设备前检查，不能将单摄模型直接用于双摄。

重新按第 3 节启动真机、确认旧任务已退出后：

```bash
ros2 service call /lekiwi/start_policy std_srvs/srv/Trigger '{}'
```

提前停止：

```bash
ros2 service call /lekiwi/stop_policy std_srvs/srv/Trigger '{}'
```

`policy_duration_s` 只控制运行循环时长，加载和回位另算。正常到时默认尝试让机械臂、夹爪回到本次部署开始时的姿态；回位期间底盘零速。ACT 只预测机械臂的 6 项目标，运行期间的底盘速度由键盘独立控制。

这不是底盘位置回原点功能。显式停止、切换控制来源或急停会立即收回策略控制权，不继续后台回位。

`start_recording` 和 `start_policy` 已包含控制来源切换，不要紧接着调用 `use_record` 或 `use_policy`，否则会停止刚启动的任务。切换任务应先 stop，等待 `task.pid=null`，再 start。

## 7. 模拟、日志、急停

不连接硬件的模拟模式：

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/start.sh mock
```

也可以在三个终端分别运行以下三个角色；每个代码块单独运行：

终端 A，启动模拟：

```bash
bash /home/xiao/Lekiwi/run_mock_ros.sh A
```

终端 B，查看状态和速度：

```bash
bash /home/xiao/Lekiwi/run_mock_ros.sh B
```

终端 C，发送约两秒模拟前进指令：

```bash
bash /home/xiao/Lekiwi/run_mock_ros.sh C
```

该 ABC 脚本统一使用 `ROS_DOMAIN_ID=92`、仅本机通信。与普通 start.sh 配合检查时，其他终端也必须使用相同通信域。模拟使用合成双摄图像，任务启动服务默认禁用；模拟通过不代表真机采集或训练已验证。

查看任务状态：

```bash
ros2 topic echo /lekiwi/status --once
```

`task.log` 给出准确日志路径，`task.pid=null` 表示后台已退出，`task.last_exit` 是退出码。`mode=ros` 时后台仍可能在收尾，不能只看控制模式。

查看最新采集日志：

```bash
task_log=$(ls -t /home/xiao/Lekiwi/logs/tasks/record-*.log | head -n 1)
tail -n 100 -f "$task_log"
```

日志目录跟随实际项目根目录。推理日志名称为 `policy-*.log`。Ctrl+C 只退出 tail，不会停止任务。

软件急停：

```bash
ros2 service call /lekiwi/estop std_srvs/srv/SetBool '{data: true}'
```

确认可恢复后释放急停，释放后不会自动恢复旧任务：

```bash
ros2 service call /lekiwi/estop std_srvs/srv/SetBool '{data: false}'
```

退出整套系统时，先停止当前任务并等待保存，再在终端 A 按 Ctrl+C。

## 8. 配置生效方式与脚本环境

- 采集条数、时长、复位时间、任务和数据目录：停止旧任务，下一次 start_recording 读取。
- 模型路径、推理设备和时长：停止旧推理，下一次 start_policy 读取。
- 相机、机器人串口与 ID、FPS、主控时长：停止任务并重启真机启动链路。
- 当前任务不会实时重读 JSON；仅改 JSON 无需重新构建。
- 训练默认数据来自当前 JSON，模型输出跟随项目根目录。默认 `host_duration_s=3600`，应覆盖预计采集或推理时长。

常用脚本覆盖变量：

| 变量 | 用途 |
|---|---|
| `LEKIWI_ROS_SETUP` | ROS 环境脚本，默认 `/opt/ros/humble/setup.bash` |
| `LEKIWI_ROS_VENV` | ROS 虚拟环境位置，默认项目内 `.venvs/ros2` |
| `LEKIWI_TASK_PYTHON` | 主控/任务解释器，默认原 `/home/xiao/miniconda3/envs/lerobot/bin/python` |
| `CONDA_SH` | 训练的 Conda 初始化脚本，默认 `$HOME/miniconda3/etc/profile.d/conda.sh` |
| `LEKIWI_RUNTIME_CONFIG` | 训练读取的运行配置路径 |

## 9. 提交脚本

需要提交时，在任意工作目录调用本项目自己的脚本：

```bash
bash /home/xiao/Lekiwi/push_github.sh "提交说明"
```

脚本会验证自身所在仓库、当前分支及 origin 的实际 fetch/push 地址是否对应 `Xiao-Wcheng/X-fh`。默认使用当前分支；显式指定其他分支、存在未完成合并/rebase 或预先暂存的改动时会拒绝。

这是提交当前仓库全部未忽略改动的辅助脚本。它先保存本地提交，再拉取并 rebase，最后普通推送。同步失败或冲突会停止，不忽略错误、不强制覆盖远程；根据 `git status` 处理后再继续。执行前检查 `git status`，确认需要上传的文件范围。

## 10. 验证与更多说明

在配置好的 ROS 电脑执行项目测试：

```bash
bash /home/xiao/Lekiwi/ros2_ws/scripts/test.sh
```

测试脚本分两组执行：ROS Python 3.10 运行桥接/ROS/脚本测试，`LEKIWI_TASK_PYTHON` 运行 Python 3.12+ 的采集与相机测试。第二组显式使用当前项目的 LeRobot 源码；两组失败都会使脚本返回失败。

本次修改的本地检查包含采集生命周期、双摄声明、回位、安全控制、目录含空格和隔离 Git 远程测试。真实 ROS、串口相机、GPU 训练和实际策略运行仍需在目标电脑验证。仓库已有的 `result-summary.json` 和 Conda 验证记录是历史环境报告，不代表本次修改已通过真机验收。

- [ROS 接口说明](ros2_ws/README.md)
- [运行配置](ros2_ws/config/runtime.json)
- [LeRobot 精简副本安装与原始说明](lerobot-lekiwi-act/README.md)
