"""Docker-backed sandbox for executing resurrection commands safely.

Every container runs with no capabilities, a read-only root filesystem,
memory/CPU/pid limits, and no network unless the caller asks for it. Repository
commands always run as a non-root user. The Docker socket and host paths are
never mounted: the repository lives in a Docker-managed volume. A timeout kills
the container, not just the local docker CLI process.
"""

from __future__ import annotations

import asyncio
import io
import subprocess
import tarfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from src.config import Settings, get_settings

WORKSPACE = "/workspace"
SANDBOX_HOME = "/home/sandbox"


class SandboxError(RuntimeError):
    """Raised when the sandbox cannot execute a command."""


class SandboxUnavailableError(SandboxError):
    """Docker itself is missing, stopped, or cannot start the container.

    Never recorded as a build result: nothing ran, so there is nothing to report.
    """


@dataclass(frozen=True)
class SandboxResult:
    """Outcome of a command executed inside the sandbox."""

    command: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    duration: float


_DOCKER_FAILURE_MARKERS = (
    "failed to connect to the docker api",
    "cannot connect to the docker daemon",
    "is the docker daemon running",
    "error during connect",
    "docker daemon is not running",
    "unable to find image",
    "pull access denied",
)


def _is_docker_failure(returncode: int, stderr: str) -> bool:
    """True when docker itself failed, as opposed to the command inside the container.

    ``docker run`` exits 125 when it cannot start the container, and 1 with a connection
    message when the daemon is down.
    """
    lowered = stderr.lower()
    return returncode == 125 or any(marker in lowered for marker in _DOCKER_FAILURE_MARKERS)


def _kill_container(name: str) -> None:
    """Best-effort ``docker kill`` for a container that outlived its timeout."""
    try:
        subprocess.run(["docker", "kill", name], capture_output=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def _archive_workdir(workdir: Path) -> bytes:
    """Build an in-memory tar of a work directory for streaming into a container.

    Symlinks are stored as links, never followed, so a link in the repository cannot pull
    a host file into the archive.
    """
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        archive.add(workdir, arcname=".", recursive=True)
    return buffer.getvalue()


def _remove_volume(name: str) -> None:
    """Best-effort ``docker volume rm``."""
    try:
        subprocess.run(["docker", "volume", "rm", "-f", name], capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def _execute(
    argv: Sequence[str],
    limit: int,
    container: str | None = None,
    stdin_data: bytes | None = None,
) -> SandboxResult:
    """Run a command synchronously with a timeout.

    Runs in a worker thread via ``asyncio.to_thread`` so it works on event
    loops that do not implement asyncio subprocess transports (notably some
    Windows loop implementations).

    Args:
        argv: Full command and arguments.
        limit: Timeout in seconds.
        container: Container name to kill when the timeout expires.

    Raises:
        SandboxError: If docker is unavailable or the command times out.
    """
    started = time.monotonic()
    try:
        completed = subprocess.run(
            list(argv),
            input=stdin_data,
            capture_output=True,
            timeout=limit,
            check=False,
        )
    except FileNotFoundError as exc:
        raise SandboxUnavailableError("docker CLI is not available") from exc
    except subprocess.TimeoutExpired as exc:
        if container:
            _kill_container(container)
        raise SandboxError(f"command exceeded {limit}s timeout") from exc
    stderr = completed.stderr.decode(errors="replace")
    if completed.returncode != 0 and _is_docker_failure(completed.returncode, stderr):
        # The container never ran. Reporting this as a failing build would invent a result.
        raise SandboxUnavailableError(f"docker could not run the container: {stderr.strip()[:300]}")
    return SandboxResult(
        command=tuple(argv),
        exit_code=completed.returncode,
        stdout=completed.stdout.decode(errors="replace"),
        stderr=stderr,
        duration=round(time.monotonic() - started, 3),
    )


SANDBOX_USER = "1000:1000"
# Staging runs only fixed tar and chmod commands, never repository code. It runs as root
# (still with every capability dropped) because a fresh Docker volume is owned by root.
_STAGING_USER = "0:0"
_STAGE_COMMAND = (
    f"tar --no-same-owner --no-same-permissions -xf - -C {WORKSPACE} "
    f"&& chmod -R a+rwX {WORKSPACE}"
)
VOLUME_LABEL = "jatayu.sandbox=workspace"


class DockerSandbox:
    """Runs commands in short-lived, locked-down Docker containers.

    A work directory is copied once into a Docker-managed named volume, and every
    container for that work directory mounts the same volume at ``/workspace``. Files
    written by one command (for example ``node_modules`` from an install) are therefore
    visible to the next one (the tests). No host path is ever mounted: Docker Desktop
    can refuse host paths depending on folder permissions and on which process asks.
    Call ``cleanup()`` when the job is done to remove the volumes.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        """Initialize the sandbox runner.

        Args:
            settings: Application settings; defaults to cached settings.
        """
        self._settings = settings or get_settings()
        self._volumes: dict[Path, str] = {}

    def build_argv(
        self,
        command: Sequence[str],
        image: str,
        container: str,
        volume: str | None = None,
        network: bool = False,
        *,
        stdin: bool = False,
        user: str = SANDBOX_USER,
    ) -> list[str]:
        """Build the ``docker run`` argument vector. No shell is involved on the host.

        Args:
            command: Command to run inside the container.
            image: Image to run.
            container: Container name, used to kill it on timeout.
            volume: Docker named volume to mount at ``/workspace``. Never a host path.
            network: Give the container a network (bridge) instead of none.
            stdin: Keep stdin open, to stream an archive in.
            user: ``uid:gid`` inside the container.
        """
        s = self._settings
        argv = [
            "docker", "run", "--rm",
            "--name", container,
            "--network", "bridge" if network else "none",
            "--memory", s.sandbox_memory,
            "--memory-swap", s.sandbox_memory,
            "--cpus", s.sandbox_cpus,
            "--pids-limit", str(s.sandbox_pids_limit),
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=256m",
            "--tmpfs", f"{SANDBOX_HOME}:rw,nosuid,size=512m,uid=1000,gid=1000",
            "--user", user,
            "-e", f"HOME={SANDBOX_HOME}",
            "-e", "CI=true",
        ]
        if stdin:
            argv.append("-i")
        if volume is not None:
            argv += ["--mount", f"type=volume,src={volume},dst={WORKSPACE}", "-w", WORKSPACE]
        return [*argv, image, *command]

    async def _volume_for(self, workdir: Path, image: str) -> str:
        """Return the volume holding ``workdir``, creating and filling it on first use.

        Raises:
            SandboxUnavailableError: If Docker cannot create or fill the volume. Nothing
                was measured in that case, so it is never reported as a build result.
        """
        key = workdir.resolve()
        if key in self._volumes:
            return self._volumes[key]
        name = f"jatayu-ws-{uuid.uuid4().hex[:12]}"
        created = await asyncio.to_thread(
            _execute, ["docker", "volume", "create", "--label", VOLUME_LABEL, name], 60
        )
        if created.exit_code != 0:
            raise SandboxUnavailableError(f"docker could not create a volume: {created.stderr.strip()[:200]}")
        self._volumes[key] = name
        payload = await asyncio.to_thread(_archive_workdir, workdir)
        stager = f"jatayu-stage-{uuid.uuid4().hex[:12]}"
        argv = self.build_argv(
            ["sh", "-c", _STAGE_COMMAND], image, stager, volume=name, stdin=True, user=_STAGING_USER
        )
        staged = await asyncio.to_thread(
            _execute, argv, self._settings.sandbox_timeout_seconds, stager, payload
        )
        if staged.exit_code != 0:
            raise SandboxUnavailableError(
                f"could not copy the repository into the sandbox: {staged.stderr.strip()[:200]}"
            )
        return name

    async def cleanup(self) -> None:
        """Remove every volume this sandbox created. Safe to call more than once."""
        names, self._volumes = list(self._volumes.values()), {}
        for name in names:
            await asyncio.to_thread(_remove_volume, name)

    async def run(
        self,
        command: Sequence[str],
        image: str | None = None,
        timeout: int | None = None,
        workdir: Path | None = None,
        network: bool = False,
    ) -> SandboxResult:
        """Execute a command in a container.

        Args:
            command: Command and arguments to execute.
            image: Optional image override.
            timeout: Optional timeout override in seconds.
            workdir: Throwaway copy of a repository. It is copied into a Docker volume once
                and mounted at /workspace; later calls with the same workdir see earlier
                changes. The host copy itself is not modified.
            network: Allow network access (bridge) for this command.

        Returns:
            SandboxResult with captured output and duration.

        Raises:
            SandboxError: If the command times out.
            SandboxUnavailableError: If docker is unavailable or cannot stage the workdir.
        """
        if not self._settings.sandbox_enabled:
            raise SandboxUnavailableError("sandbox is disabled on this deployment")
        container = f"jatayu-{uuid.uuid4().hex[:12]}"
        resolved = image or self._settings.sandbox_image or self._settings.sandbox_image_node
        volume = await self._volume_for(workdir, resolved) if workdir is not None else None
        argv = self.build_argv(list(command), resolved, container, volume=volume, network=network)
        limit = timeout or self._settings.sandbox_timeout_seconds
        return await asyncio.to_thread(_execute, argv, limit, container)


def default_validation_commands() -> list[list[str]]:
    """Return the default Node install-and-test command sequence."""
    return [["npm", "ci", "--ignore-scripts"], ["npm", "test", "--", "--reporters=default"]]
