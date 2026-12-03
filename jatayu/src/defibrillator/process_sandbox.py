"""Process-level fallback for hosts that cannot run Docker containers.

This runs the same validation commands as DockerSandbox but directly on the
host, inside a throwaway work directory. It provides real measurements, not a
simulation, but it does NOT provide container isolation. It must be explicitly
enabled with JATAYU_HOST_SANDBOX_ENABLED=true and should only be used with
trusted repositories on a disposable host.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Sequence

from src.config import get_settings
from src.defibrillator.sandbox import SandboxError, SandboxResult


class ProcessSandbox:
    """Run validation commands on the host with a timeout and a working directory."""

    async def run(
        self,
        command: Sequence[str],
        image: str | None = None,
        timeout: int | None = None,
        workdir: Path | None = None,
        network: bool = False,
    ) -> SandboxResult:
        """Execute a command synchronously in a worker thread.

        Args:
            command: Command and arguments to execute.
            image: Ignored; no container is used.
            timeout: Timeout override in seconds.
            workdir: Directory to run the command in.
            network: Ignored; the host's network is used.

        Returns:
            Captured result with exit code, output and duration.

        Raises:
            SandboxError: When the command cannot be started or times out.
        """
        settings = get_settings()
        if not settings.host_sandbox_enabled:
            raise SandboxError("host sandbox is disabled")
        limit = timeout or settings.sandbox_timeout_seconds
        env = os.environ.copy()
        env["CI"] = "true"
        started = time.monotonic()
        try:
            completed = subprocess.run(
                list(command),
                cwd=str(workdir) if workdir else None,
                capture_output=True,
                timeout=limit,
                check=False,
                env=env,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise SandboxError(f"host command could not run: {exc}") from exc
        return SandboxResult(
            command=tuple(command),
            exit_code=completed.returncode,
            stdout=completed.stdout.decode(errors="replace"),
            stderr=completed.stderr.decode(errors="replace"),
            duration=round(time.monotonic() - started, 3),
        )
