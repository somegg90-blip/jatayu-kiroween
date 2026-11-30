"""Tests for the Docker sandbox runner."""

import subprocess

import pytest

from src.defibrillator.sandbox import DockerSandbox, SandboxError, default_validation_commands


def test_default_validation_commands() -> None:
    """Default commands include an install and a test step."""
    commands = default_validation_commands()
    assert len(commands) == 2
    assert commands[0][1] == "ci"


async def test_sandbox_reports_missing_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing docker CLI raises a sandbox error."""

    def missing(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError("docker")

    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(SandboxError, match="docker CLI"):
        await DockerSandbox().run(["echo", "hi"])


async def test_stopped_docker_daemon_is_not_a_failing_build(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    """A stopped daemon raises SandboxUnavailableError instead of producing a 'fail' snapshot."""
    from pathlib import Path

    from src.defibrillator.health import BuildPlan, HealthChecker
    from src.defibrillator.sandbox import SandboxUnavailableError

    class Completed:
        returncode = 1
        stdout = b""
        stderr = b"failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine"

    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: Completed())
    plan = BuildPlan("node", [["npm", "install"]], [["npm", "test"]])
    with pytest.raises(SandboxUnavailableError):
        await HealthChecker(DockerSandbox()).measure_plan(plan, Path(str(tmp_path)))


async def test_failing_command_inside_container_is_a_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """A non-zero exit from the command itself is returned, not raised."""

    class Completed:
        returncode = 1
        stdout = b"1 failing"
        stderr = b"AssertionError: expected 1 to equal 2"

    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: Completed())
    result = await DockerSandbox().run(["npm", "test"])
    assert result.exit_code == 1


class _RecordingRun:
    """Fake subprocess.run that records docker invocations and succeeds."""

    def __init__(self, stage_returncode: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.stage_returncode = stage_returncode

    def __call__(self, argv, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003 - mirrors subprocess.run
        self.calls.append(list(argv))

        class Completed:
            returncode = 0
            stdout = b""
            stderr = b""

        if "sh" in argv and any("tar --no-same-owner" in part for part in argv):
            Completed.returncode = self.stage_returncode
            Completed.stderr = b"tar: boom" if self.stage_returncode else b""
        return Completed()


async def test_workdir_is_staged_once_into_a_volume_and_reused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    """Every command for one workdir mounts the same named volume; no host path is mounted."""
    from pathlib import Path

    work = Path(str(tmp_path)) / "work"
    work.mkdir()
    (work / "package.json").write_text("{}")
    fake = _RecordingRun()
    monkeypatch.setattr(subprocess, "run", fake)
    sandbox = DockerSandbox()
    await sandbox.run(["npm", "install"], workdir=work, network=True)
    await sandbox.run(["npm", "test"], workdir=work)

    creates = [c for c in fake.calls if c[:3] == ["docker", "volume", "create"]]
    assert len(creates) == 1, "the workdir must be staged exactly once"
    volume = creates[0][-1]
    runs = [c for c in fake.calls if c[:2] == ["docker", "run"]]
    assert len(runs) == 3  # stage + install + test
    for call in runs:
        assert f"type=volume,src={volume},dst=/workspace" in call
        assert "-v" not in call and not any(str(work) in part for part in call)
    # Repository commands never run as root; only the fixed staging command does.
    install, test = runs[1], runs[2]
    assert install[install.index("--user") + 1] == "1000:1000"
    assert test[test.index("--network") + 1] == "none"

    await sandbox.cleanup()
    assert any(c[:4] == ["docker", "volume", "rm", "-f"] and c[-1] == volume for c in fake.calls)


async def test_failed_staging_is_unavailable_not_a_build_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    """If the repository cannot be copied in, nothing ran, so no result is returned."""
    from pathlib import Path

    from src.defibrillator.sandbox import SandboxUnavailableError

    monkeypatch.setattr(subprocess, "run", _RecordingRun(stage_returncode=2))
    with pytest.raises(SandboxUnavailableError):
        await DockerSandbox().run(["npm", "test"], workdir=Path(str(tmp_path)))


def test_sandbox_failure_message_never_contains_host_paths() -> None:
    """Client-visible sandbox messages are fixed sentences, whatever Docker printed."""
    from src.api.routes import _sandbox_failure_message
    from src.defibrillator.sandbox import SandboxError, SandboxUnavailableError

    raw = (
        "docker could not run the container: docker: Error response from daemon: CreateFile "
        r"C:\Users\HP Victus\AppData\Local\Temp\jatayu-resurrect-abc\work: Access is denied."
    )
    for exc in (SandboxUnavailableError(raw), SandboxError("command exceeded 300s timeout"), SandboxError("weird")):
        message = _sandbox_failure_message(exc)
        assert "C:\\" not in message and "Users" not in message and "jatayu-resurrect" not in message
    assert "denied access" in _sandbox_failure_message(SandboxUnavailableError(raw))
    assert "timed out" in _sandbox_failure_message(SandboxError("command exceeded 300s timeout"))
