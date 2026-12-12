"""Python3.12 worker for ROS-owned LeRobot recording or ACT rollout; no ROS imports."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import signal


def record(cfg, command_port, observation_port):
    from lekiwi_runtime_config import make_camera_configs
    from lerobot.configs.video import RGBEncoderConfig
    from lerobot.datasets import LeRobotDataset
    from lerobot.processor import make_default_processors
    from lerobot.robots.lekiwi import LeKiwiClient, LeKiwiClientConfig
    from lekiwi_recording import arm_dataset_features, record_loop, validate_record_rates
    from lerobot.teleoperators.keyboard import KeyboardTeleop, KeyboardTeleopConfig
    from lerobot.teleoperators.so_leader import SO101Leader, SO101LeaderConfig
    from lerobot.utils.keyboard_input import init_keyboard_listener

    control_hz = cfg.get("follow_hz", cfg.get("control_hz", 60.0))
    validate_record_rates(cfg["fps"], control_hz)
    root = Path(cfg["dataset_root"]).expanduser()
    if not root.is_absolute():
        root = Path(__file__).resolve().parents[2] / root
    if root.exists():
        raise ValueError("Dataset already exists; choose a new dataset_root before starting another session")
    if cfg["task"].startswith("请修改"):
        raise ValueError("Set a meaningful task description in config/runtime.json before recording")

    class RecordingKeyboard(KeyboardTeleop):
        def get_action(self):
            # On headless/Wayland hosts vendor connect() may return without a
            # usable base listener. Keep arm recording and zero base motion.
            return super().get_action() if self.is_connected else {}

        def _on_release(self, key):
            # The recording listener owns Esc. The base listener must stay alive
            # until record_loop has consumed the graceful-stop event.
            self.event_queue.put((getattr(key, "char", key), False))

    events = dict(stop_recording=False, exit_early=False, rerecord_episode=False)
    stop_requested = False

    def stop(*_):
        nonlocal stop_requested
        stop_requested = True
        events["stop_recording"] = True
        events["exit_early"] = True

    with ExitStack() as stack:
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous = signal.getsignal(sig)
            signal.signal(sig, stop)
            stack.callback(signal.signal, sig, previous)

        robot = LeKiwiClient(
            LeKiwiClientConfig(
                remote_ip="127.0.0.1",
                id=cfg["robot_id"],
                port_zmq_cmd=command_port,
                port_zmq_observations=observation_port,
                cameras=make_camera_configs(cfg),
                polling_timeout_ms=0,
                observation_timeout_s=cfg.get("observation_timeout_s", 0.5),
                teleop_keys=dict(
                    forward="w", backward="s", left="a", right="d",
                    rotate_left="z", rotate_right="x", speed_up="+", speed_down="-", quit="q",
                ),
            )
        )
        stack.callback(lambda: robot.disconnect() if robot.is_connected else None)
        leader = SO101Leader(SO101LeaderConfig(port=cfg["leader_port"], id=cfg["leader_id"], use_degrees=True))
        stack.callback(lambda: leader.disconnect() if leader.is_connected else None)
        if not leader.calibration:
            raise ValueError("SO101 calibration is missing. Calibrate the leader interactively before recording.")
        keyboard = RecordingKeyboard(KeyboardTeleopConfig())
        stack.callback(lambda: keyboard.disconnect() if keyboard.is_connected else None)
        processors = make_default_processors()
        for device in (robot, leader, keyboard):
            if stop_requested:
                break
            if device is leader:
                device.connect(calibrate=False)
                if not device.is_calibrated:
                    raise ValueError("Leader hardware calibration does not match; calibrate before recording.")
            else:
                device.connect()

        listener, events = init_keyboard_listener()
        if listener is not None:
            stack.callback(listener.stop)
        # init_keyboard_listener creates its own dict; a signal during connect
        # or listener startup must survive switching to that shared key state.
        if stop_requested:
            stop()
        if events["stop_recording"]:
            return

        features = arm_dataset_features(robot, robot.config.cameras)
        dataset = LeRobotDataset.create(
            repo_id=cfg["dataset_repo_id"],
            root=root,
            fps=cfg["fps"],
            features=features,
            robot_type=robot.name,
            use_videos=True,
            image_writer_threads=4,
            video_backend="pyav",
            rgb_encoder=RGBEncoderConfig(vcodec="h264"),
        )

        def finalize():
            dataset.finalize()
            print("Dataset finalized locally:", root, flush=True)

        stack.callback(finalize)
        common = dict(
            robot=robot,
            events=events,
            fps=cfg["fps"],
            control_hz=control_hz,
            teleop=[leader, keyboard],
            teleop_action_processor=processors[0],
            robot_action_processor=processors[1],
            robot_observation_processor=processors[2],
            single_task=cfg["task"],
            display_data=False,
        )
        print("Recording ready: N/right=next, R/left=discard, Q/Esc=save and quit; +/-=base speed", flush=True)
        print("Local dataset:", root, flush=True)
        saved_episodes = 0
        while saved_episodes < cfg["episodes"] and not events["stop_recording"]:
            print(f"Recording episode {saved_episodes + 1}/{cfg['episodes']} ({saved_episodes} saved)", flush=True)
            try:
                started = record_loop(**common, dataset=dataset, control_time_s=cfg["episode_time_s"])
            except BaseException as error:
                # Preserve a healthy active prefix if control fails. Save,
                # discard and reset failures never enter this recovery path.
                if not events.get("invalid_timing", False):
                    try:
                        if events["rerecord_episode"]:
                            dataset.clear_episode_buffer()
                        elif dataset.has_pending_frames():
                            dataset.save_episode()
                    except Exception as cleanup_error:
                        error.add_note(f"Pending episode cleanup also failed: {cleanup_error}")
                raise

            if started is False:
                if events["rerecord_episode"]:
                    dataset.clear_episode_buffer()
                events.update(exit_early=False, rerecord_episode=False, next_requested=False)
                print("Take not started; no reset or episode save", flush=True)
                continue

            if events["rerecord_episode"]:
                dataset.clear_episode_buffer()
                events.update(exit_early=False, rerecord_episode=False, next_requested=False)
                print(f"Episode discarded; {saved_episodes}/{cfg['episodes']} saved", flush=True)
            elif dataset.has_pending_frames():
                dataset.save_episode()
                events.update(exit_early=False, rerecord_episode=False, next_requested=False)
                saved_episodes += 1
                print(f"Saved episode {saved_episodes}/{cfg['episodes']}", flush=True)
            else:
                events.update(exit_early=False, rerecord_episode=False, next_requested=False)
                continue

            if events["stop_recording"] or saved_episodes == cfg["episodes"]:
                break
            print("Reset scene; this interval is not recorded", flush=True)
            record_loop(**common, control_time_s=cfg["reset_time_s"], reset_phase=True)
            events.update(exit_early=False, rerecord_episode=False, next_requested=False)


def policy(cfg, command_port, observation_port):
    from lekiwi_runtime_config import make_camera_configs, validate_policy_cameras
    from policy_validation import validate_policy_state_action
    from arm_policy import run_policy_with_keyboard
    from lerobot.configs import PreTrainedConfig
    from lerobot.inference import SyncInferenceConfig
    from lerobot.robots.lekiwi import LeKiwiClientConfig
    from lerobot.rollout import BaseStrategyConfig, RolloutConfig, build_rollout_context
    from lerobot.rollout.strategies import BaseStrategy
    from lerobot.utils.process import ProcessSignalHandler

    path = Path(cfg["policy_path"])
    if not path.is_dir():
        raise ValueError("policy_path must be a local pretrained_model directory")
    policy_config = PreTrainedConfig.from_pretrained(path)
    if policy_config.type != "act":
        raise ValueError("This runtime supports ACT deployment only")
    cameras = make_camera_configs(cfg)
    validate_policy_cameras(policy_config, cameras)
    validate_policy_state_action(policy_config)
    policy_config.pretrained_path = path
    policy_config.device = cfg["policy_device"]
    robot = LeKiwiClientConfig(
        remote_ip="127.0.0.1",
        arm_only=True,
        keyboard_invert_strafe=cfg.get("keyboard_invert_strafe", False),
        id=cfg["robot_id"],
        port_zmq_cmd=command_port,
        port_zmq_observations=observation_port,
        cameras=cameras,
        polling_timeout_ms=0,
        observation_timeout_s=cfg.get("observation_timeout_s", 0.5),
    )
    config = RolloutConfig(
        robot=robot,
        policy=policy_config,
        strategy=BaseStrategyConfig(),
        inference=SyncInferenceConfig(),
        fps=cfg["fps"],
        task=cfg["task"],
        duration=cfg["policy_duration_s"],
    )
    signals = ProcessSignalHandler(use_threads=True)
    context = build_rollout_context(config, signals.shutdown_event)
    strategy = BaseStrategy(config.strategy)
    run_policy_with_keyboard(context, strategy, signals.shutdown_event)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["record", "policy"], required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--command-port", type=int, required=True)
    parser.add_argument("--observation-port", type=int, required=True)
    args = parser.parse_args()
    cfg = json.loads(Path(args.config).read_text())
    if args.mode == "record":
        record(cfg, args.command_port, args.observation_port)
    else:
        policy(cfg, args.command_port, args.observation_port)


if __name__ == "__main__":
    main()
