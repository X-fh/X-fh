"""Exercise shipped shell entry points with local tools and local Git only."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[4]


class PrivateEnv(dict):
    def __repr__(self):
        return "<subprocess environment>"


def run(args, *, cwd, env):
    return subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True, timeout=20)


def write(path, text, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if executable:
        path.chmod(0o755)


@pytest.fixture
def shell_project(tmp_path):
    root = tmp_path / "project with spaces"
    for relative in ("run_mock_ros.sh", "ros2_ws/scripts"):
        src, dest = ROOT / relative, root / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)
    tools = tmp_path / "tools"
    log = tmp_path / "commands.jsonl"
    # A real process boundary records argv/environment, never starts ROS/Python workloads.
    tool = "#!/usr/bin/env python3\n" + '''import json, os, sys
with open(os.environ["COMMAND_LOG"], "a") as f:
    f.write(json.dumps(dict(tool=os.path.basename(sys.argv[0]), args=sys.argv[1:], cwd=os.getcwd(),
        domain=os.environ.get("ROS_DOMAIN_ID"), localhost=os.environ.get("ROS_LOCALHOST_ONLY"),
        pythonpath=os.environ.get("PYTHONPATH"), sources=os.environ.get("SOURCES"))) + "\\n")
if os.environ.get("FAIL_TOOL") == os.path.basename(sys.argv[0]):
    sys.exit(7)
'''
    for name in ("python", "ros2", "task-python"):
        write(tools / name, tool, executable=True)
    setup = tmp_path / "ros setup.bash"
    write(setup, 'export SOURCES="${SOURCES:-}ros;"\n')
    write(root / ".venvs/ros2/bin/activate", 'export SOURCES="${SOURCES:-}venv;"\n')
    for name in ("setup.bash", "local_setup.bash"):
        write(root / "ros2_ws/install" / name, 'export SOURCES="${SOURCES:-}overlay;"\n')
    elsewhere = tmp_path / "unrelated cwd"
    elsewhere.mkdir()
    env = PrivateEnv(os.environ, PATH=f"{tools}:{os.environ['PATH']}", COMMAND_LOG=str(log),
               LEKIWI_ROS_SETUP=str(setup))
    for key in ("CONDA_PREFIX", "CONDA_SHLVL", "SOURCES", "LEKIWI_ROS_VENV", "LEKIWI_TASK_PYTHON"):
        env.pop(key, None)
    env["LEKIWI_TASK_PYTHON"] = str(tools / "task-python")
    return root, elsewhere, env, log, setup


@pytest.mark.parametrize("script,args,tool,tail,overlay", [
    ("ros2_ws/scripts/build.sh", [], "python", ["-m", "colcon", "build", "--symlink-install", "--packages-select", "lekiwi_ros2_bridge"], False),
    ("ros2_ws/scripts/start.sh", ["mock"], "ros2", ["launch", "lekiwi_ros2_bridge", "mock.launch.py"], True),
    ("run_mock_ros.sh", ["A"], "ros2", ["launch", "lekiwi_ros2_bridge", "mock.launch.py"], True),
    ("run_mock_ros.sh", ["B"], "ros2", ["topic", "echo", "/lekiwi/base_velocity", "geometry_msgs/msg/TwistStamped", "--field", "twist.linear.x", "--no-daemon"], True),
    ("run_mock_ros.sh", ["C"], "ros2", ["topic", "pub", "/cmd_vel", "geometry_msgs/msg/Twist", "{linear: {x: 0.1}}", "--rate", "5", "--times", "10"], True),
])
def test_entrypoints_work_outside_project_with_spaces(shell_project, script, args, tool, tail, overlay):
    root, elsewhere, env, log, _ = shell_project
    result = run(["bash", str(root / script), *args], cwd=elsewhere, env=env)
    assert result.returncode == 0, result.stderr
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert calls[-1]["tool"] == tool
    assert calls[-1]["args"] == tail
    assert calls[-1]["sources"] == "ros;venv;" + ("overlay;" if overlay else "")
    if script == "run_mock_ros.sh":
        assert all(call["domain"] == "92" and call["localhost"] == "1" for call in calls)
    if script.endswith(("build.sh", "test.sh")):
        assert calls[-1]["cwd"] == str(root / "ros2_ws")
    if script.endswith("test.sh"):
        assert calls[-1]["pythonpath"].split(os.pathsep)[0] == str(root / "ros2_ws/src/lekiwi_ros2_bridge")


def test_start_real_passes_root_config_and_task_python(shell_project):
    root, elsewhere, env, log, _ = shell_project
    env["LEKIWI_TASK_PYTHON"] = str(root / "custom conda/bin/python")
    result = run(["bash", str(root / "ros2_ws/scripts/start.sh"), "real"], cwd=elsewhere, env=env)
    assert result.returncode == 0, result.stderr
    call = json.loads(log.read_text())
    assert call["args"] == ["launch", "lekiwi_ros2_bridge", "real.launch.py",
                            f"config:={root}/ros2_ws/config/runtime.json",
                            f"project_root:={root}", f"task_python:={env['LEKIWI_TASK_PYTHON']}"]


@pytest.mark.parametrize("script,args", [
    ("ros2_ws/scripts/build.sh", []), ("ros2_ws/scripts/start.sh", ["real"]),
    ("ros2_ws/scripts/test.sh", []), ("run_mock_ros.sh", ["A"]),
])
@pytest.mark.parametrize("failed_source", ["ros", "venv"])
def test_environment_failure_stops_before_any_tool(shell_project, script, args, failed_source):
    root, elsewhere, env, log, setup = shell_project
    path = setup if failed_source == "ros" else root / ".venvs/ros2/bin/activate"
    write(path, 'echo "intentional environment failure" >&2\nreturn 7\n')
    result = run(["bash", str(root / script), *args], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert "intentional environment failure" in result.stderr
    assert not log.exists()


def test_venv_override_and_failed_overlay(shell_project):
    root, elsewhere, env, log, _ = shell_project
    env["LEKIWI_ROS_VENV"] = str(root / "other venv")
    write(Path(env["LEKIWI_ROS_VENV"]) / "bin/activate", 'export SOURCES="${SOURCES:-}custom-venv;"\n')
    result = run(["bash", str(root / "ros2_ws/scripts/build.sh")], cwd=elsewhere, env=env)
    assert result.returncode == 0, result.stderr
    assert json.loads(log.read_text())["sources"] == "ros;custom-venv;"
    log.unlink()
    write(root / "ros2_ws/install/setup.bash", "return 6\n")
    result = run(["bash", str(root / "ros2_ws/scripts/start.sh")], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert not log.exists()


@pytest.fixture
def git_project(tmp_path):
    root, bare, peer = (tmp_path / name for name in ("own repository spaces", "remote.git", "peer"))
    env = PrivateEnv(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(tmp_path / "empty-gitconfig"),
               GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid",
               GIT_TERMINAL_PROMPT="0")
    # Ignore ambient Git overrides so this test can only touch the fixture repositories.
    for key in tuple(env):
        if key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR") or key.startswith("GIT_CONFIG_KEY_") or key.startswith("GIT_CONFIG_VALUE_") or key == "GIT_CONFIG_COUNT":
            env.pop(key, None)
    git_binary = shutil.which("git")

    def git(*args, cwd=root):
        result = run([git_binary, *args], cwd=cwd, env=env)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    root.mkdir()
    git("init", "--bare", str(bare))
    git("init", "-b", "work")
    shutil.copy2(ROOT / "push_github.sh", root / "push_github.sh")
    write(root / "data.txt", "initial\n")
    git("add", ".")
    git("commit", "-m", "initial")
    git("remote", "add", "origin", str(bare))
    git("push", "-u", "origin", "work")
    git("clone", "-b", "work", str(bare), str(peer))
    git("remote", "set-url", "origin", "https://github.com/Xiao-Wcheng/X-fh.git")
    tools, trace = tmp_path / "git-tools", tmp_path / "git-trace"
    trace.touch()
    # Only identity reads see GitHub URLs. Every other Git operation uses an explicit local bare URL.
    # No call from this wrapper can use a network transport, even if the helper is broken.
    write(tools / "git", f'''#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$GIT_TEST_TRACE"
if [[ "$1" == remote && "${{2:-}}" == get-url ]]; then
  exec "$REAL_GIT" "$@"
fi
args=("$@")
if [[ "$1" == pull || "$1" == push ]]; then
  for i in "${{!args[@]}}"; do
    if [[ "${{args[$i]}}" == origin ]]; then args[$i]="$GIT_TEST_BARE"; fi
  done
fi
exec "$REAL_GIT" -c protocol.allow=never -c protocol.file.allow=always "${{args[@]}}"
''', executable=True)
    helper_env = PrivateEnv(env, PATH=f"{tools}:{env['PATH']}", REAL_GIT=git_binary,
                      GIT_TEST_TRACE=str(trace), GIT_TEST_BARE=str(bare))
    elsewhere = tmp_path / "unrelated"
    elsewhere.mkdir()
    write(elsewhere / "leave.txt", "untouched\n")
    return root, bare, peer, elsewhere, helper_env, trace, git


def test_push_commits_dirty_current_branch_then_rebases_and_pushes_own_repo(git_project):
    root, bare, peer, elsewhere, env, trace, git = git_project
    write(peer / "remote.txt", "upstream change\n")
    git("add", ".", cwd=peer)
    git("commit", "-m", "upstream", cwd=peer)
    git("push", "origin", "work", cwd=peer)
    write(root / "local.txt", "local change\n")
    result = run(["bash", str(root / "push_github.sh"), "local update"], cwd=elsewhere, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert git("log", "-1", "--format=%s") == "local update"
    assert (root / "remote.txt").read_text() == "upstream change\n"
    assert git("rev-parse", "HEAD") == git("rev-parse", "refs/heads/work", cwd=bare)
    assert git("status", "--porcelain") == ""
    assert (elsewhere / "leave.txt").read_text() == "untouched\n"
    assert "push" in trace.read_text()
    assert "--force" not in trace.read_text()


@pytest.mark.parametrize("url", ["https://github.com/Other/X-fh.git", "git@github.com:X-fh/X-fh.git"])
def test_push_rejects_wrong_remote_before_commit_or_network(git_project, url):
    root, _, _, elsewhere, env, trace, git = git_project
    git("remote", "set-url", "origin", url)
    before = git("rev-parse", "HEAD")
    write(root / "local.txt", "uncommitted\n")
    result = run(["bash", str(root / "push_github.sh")], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert "Xiao-Wcheng/X-fh" in result.stdout + result.stderr
    assert git("rev-parse", "HEAD") == before
    assert not any(line.startswith(("pull ", "push ", "commit ")) for line in trace.read_text().splitlines())


def test_push_rejects_wrong_pushurl(git_project):
    root, _, _, elsewhere, env, trace, git = git_project
    git("remote", "set-url", "--push", "origin", "git@github.com:Other/X-fh.git")
    result = run(["bash", str(root / "push_github.sh")], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert not any(line.startswith(("pull ", "push ")) for line in trace.read_text().splitlines())


@pytest.mark.parametrize("url", ["git@github.com:Xiao-Wcheng/X-fh.git", "ssh://git@github.com/Xiao-Wcheng/X-fh.git"])
def test_push_accepts_ssh_and_syncs_committed_changes(git_project, url):
    root, bare, _, elsewhere, env, _, git = git_project
    git("remote", "set-url", "origin", url)
    write(root / "committed.txt", "committed previously\n")
    git("add", ".")
    git("commit", "-m", "existing commit")
    result = run(["bash", str(root / "push_github.sh")], cwd=elsewhere, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert git("rev-parse", "HEAD") == git("rev-parse", "refs/heads/work", cwd=bare)


def test_pull_conflict_stops_without_push(git_project):
    root, bare, peer, elsewhere, env, trace, git = git_project
    write(peer / "data.txt", "upstream\n")
    git("add", ".", cwd=peer)
    git("commit", "-m", "upstream conflict", cwd=peer)
    git("push", "origin", "work", cwd=peer)
    remote_tip = git("rev-parse", "refs/heads/work", cwd=bare)
    write(root / "data.txt", "local\n")
    result = run(["bash", str(root / "push_github.sh"), "local conflict"], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert "rebase" in result.stdout + result.stderr
    assert "data.txt" in git("diff", "--name-only", "--diff-filter=U")
    assert git("rev-parse", "refs/heads/work", cwd=bare) == remote_tip
    assert not any(line.startswith("push ") for line in trace.read_text().splitlines())


def test_push_refuses_existing_staging_or_a_different_branch(git_project):
    root, _, _, elsewhere, env, trace, git = git_project
    write(root / "staged.txt", "already selected\n")
    git("add", ".")
    before = git("rev-parse", "HEAD")
    result = run(["bash", str(root / "push_github.sh")], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert git("rev-parse", "HEAD") == before
    assert "staged.txt" in git("diff", "--cached", "--name-only")
    git("reset", "--mixed", "HEAD")
    result = run(["bash", str(root / "push_github.sh"), "message", "main"], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert git("rev-parse", "HEAD") == before
    assert not any(line.startswith(("pull ", "push ")) for line in trace.read_text().splitlines())


@pytest.mark.parametrize("deactivate", ["unset CONDA_PREFIX", "return 9", ":"])
def test_active_conda_is_removed_or_stops_loading(shell_project, deactivate):
    root, elsewhere, env, log, setup = shell_project
    env["CONDA_PREFIX"] = str(root / "active conda")
    bash_env = setup.parent / "conda function.bash"
    write(bash_env, 'conda() {\n' + deactivate + '\n}\n')
    env["BASH_ENV"] = str(bash_env)
    result = run(["bash", str(root / "ros2_ws/scripts/build.sh")], cwd=elsewhere, env=env)
    if deactivate == "unset CONDA_PREFIX":
        assert result.returncode == 0, result.stderr
        assert json.loads(log.read_text())["sources"] == "ros;venv;"
    else:
        assert result.returncode != 0
        assert "Conda" in result.stderr or "conda" in result.stderr
        assert not log.exists()


def test_push_checks_every_push_destination(git_project):
    root, _, _, elsewhere, env, trace, git = git_project
    git("remote", "set-url", "--add", "--push", "origin", "git@github.com:Xiao-Wcheng/X-fh.git")
    git("remote", "set-url", "--add", "--push", "origin", "git@github.com:Other/X-fh.git")
    result = run(["bash", str(root / "push_github.sh")], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert "Other/X-fh" in result.stderr
    assert not any(line.startswith(("pull ", "push ", "commit ")) for line in trace.read_text().splitlines())


def test_push_refuses_environment_that_redirects_git_to_another_repo(git_project):
    root, bare, peer, elsewhere, env, trace, git = git_project
    git("remote", "set-url", "origin", "https://github.com/Xiao-Wcheng/X-fh.git", cwd=peer)
    own_tip, peer_tip = git("rev-parse", "HEAD"), git("rev-parse", "HEAD", cwd=peer)
    write(root / "local.txt", "own uncommitted file\n")
    env.update(GIT_DIR=str(peer / ".git"), GIT_WORK_TREE=str(root))
    result = run(["bash", str(root / "push_github.sh")], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert git("rev-parse", "HEAD") == own_tip
    assert git("rev-parse", "HEAD", cwd=peer) == peer_tip
    assert git("rev-parse", "refs/heads/work", cwd=bare) == own_tip
    assert not any(line.startswith(("pull ", "push ", "commit ")) for line in trace.read_text().splitlines())


@pytest.mark.parametrize("init_source", ["CONDA_SH", "CONDA_EXE"])
def test_inherited_conda_loads_shell_function_before_deactivation(shell_project, init_source):
    root, elsewhere, env, log, _ = shell_project
    conda_root = root / "miniconda with spaces"
    conda_exe = conda_root / "bin/conda"
    write(conda_exe, '#!/usr/bin/env bash\necho "external conda cannot deactivate" >&2\nexit 8\n', executable=True)
    init = conda_root / "etc/profile.d/conda.sh"
    write(init, 'conda() { unset CONDA_PREFIX; }\n')
    env["PATH"] = str(conda_exe.parent) + os.pathsep + env["PATH"]
    env["CONDA_PREFIX"] = str(conda_root / "envs/lerobot")
    env.pop("CONDA_SH", None)
    env.pop("CONDA_EXE", None)
    env[init_source] = str(init if init_source == "CONDA_SH" else conda_exe)
    result = run(["bash", str(root / "ros2_ws/scripts/build.sh")], cwd=elsewhere, env=env)
    assert result.returncode == 0, result.stderr
    assert json.loads(log.read_text())["sources"] == "ros;venv;"


def test_test_script_separates_ros_and_worker_interpreters(shell_project):
    root, elsewhere, env, log, _ = shell_project
    env["PYTHONPATH"] = "/foreign/ros/python3.10/site-packages"
    result = run(["bash", str(root / "ros2_ws/scripts/test.sh")], cwd=elsewhere, env=env)
    assert result.returncode == 0, result.stderr
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert [call["tool"] for call in calls] == ["python", "task-python"]
    assert all(call["args"][:2] == ["-m", "pytest"] for call in calls)
    for name in ("test_ros_integration.py", "test_launch_files.py", "test_transport.py"):
        path = str(root / "ros2_ws/src/lekiwi_ros2_bridge/test" / name)
        assert path in calls[0]["args"]
        assert "--ignore=" + path in calls[1]["args"]
    assert str(root / "ros2_ws/src/lekiwi_ros2_bridge/test") in calls[1]["args"]
    assert calls[1]["pythonpath"].split(os.pathsep) == [
        str(root / "lerobot-lekiwi-act/src"), str(root / "ros2_ws/src/lekiwi_ros2_bridge")]
    assert all(call["cwd"] == str(root / "ros2_ws") for call in calls)
    assert calls[0]["pythonpath"].split(os.pathsep)[0] == str(root / "ros2_ws/src/lekiwi_ros2_bridge")


@pytest.mark.parametrize("failed_tool,expected_calls", [("python", ["python"]),
                                                        ("task-python", ["python", "task-python"])])
def test_test_script_propagates_either_interpreter_failure(shell_project, failed_tool, expected_calls):
    root, elsewhere, env, log, _ = shell_project
    env["FAIL_TOOL"] = failed_tool
    result = run(["bash", str(root / "ros2_ws/scripts/test.sh")], cwd=elsewhere, env=env)
    assert result.returncode != 0
    assert [json.loads(line)["tool"] for line in log.read_text().splitlines()] == expected_calls


def test_start_real_resolves_relative_config_in_callers_directory(shell_project):
    root, elsewhere, env, log, _ = shell_project
    config = "configs with spaces/runtime.json"
    write(elsewhere / config, "{}\n")
    result = run(["bash", str(root / "ros2_ws/scripts/start.sh"), "real", config], cwd=elsewhere, env=env)
    assert result.returncode == 0, result.stderr
    assert json.loads(log.read_text())["args"][3] == "config:=" + str(elsewhere / config)
