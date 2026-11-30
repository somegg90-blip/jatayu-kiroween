"""Build and test health measurement through the sandbox."""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from src.config import get_settings
from src.defibrillator.sandbox import (
    DockerSandbox,
    SandboxError,
    SandboxResult,
    SandboxUnavailableError,
)
from src.ingestion.ci import parse_ci_logs, to_health_snapshot
from src.types import BuildStatus, HealthSnapshot

_MANIFESTS = (
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "package.json",
    "poetry.lock",
    "Pipfile.lock",
    "requirements.txt",
    "pyproject.toml",
    "setup.py",
)


@dataclass(frozen=True)
class BuildPlan:
    """How to install and test one repository inside the sandbox."""

    system: str
    install: list[list[str]] = field(default_factory=list)
    test: list[list[str]] = field(default_factory=list)


@dataclass(frozen=True)
class PhaseResult:
    """A sandbox command outcome tagged with its phase."""

    phase: str
    result: SandboxResult
    command: tuple[str, ...] = ()


def detect_build_system(repo_path: Path) -> BuildPlan | None:
    """Pick install and test commands from the files in a repository.

    Returns:
        A plan for Node.js or Python projects, or None when the build system is
        unknown or the project defines no test command.
    """
    package_json = repo_path / "package.json"
    if package_json.is_file():
        try:
            scripts = json.loads(package_json.read_text(encoding="utf-8", errors="replace")).get("scripts", {})
        except (ValueError, OSError):
            scripts = {}
        if not isinstance(scripts, dict) or "test" not in scripts:
            return None
        locked = (repo_path / "package-lock.json").is_file() or (repo_path / "npm-shrinkwrap.json").is_file()
        install = (
            ["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"]
            if locked
            else ["npm", "install", "--ignore-scripts", "--no-audit", "--no-fund"]
        )
        return BuildPlan("node", [install], [["npm", "test"]])

    has_py = any((repo_path / name).is_file() for name in ("requirements.txt", "pyproject.toml", "setup.py"))
    if has_py:
        venv_pip = ".venv/bin/pip"
        install: list[list[str]] = [["python", "-m", "venv", ".venv"], [venv_pip, "install", "--quiet", "pytest"]]
        if (repo_path / "requirements.txt").is_file():
            install.append([venv_pip, "install", "--quiet", "-r", "requirements.txt"])
        if (repo_path / "pyproject.toml").is_file() or (repo_path / "setup.py").is_file():
            install.append([venv_pip, "install", "--quiet", "."])
        return BuildPlan("python", install, [[".venv/bin/python", "-m", "pytest", "-q"]])
    return None


def dependency_age_days(repo_path: Path) -> int:
    """Days since a dependency manifest or lockfile last changed in git history.

    This is a measurable proxy for dependency staleness. Returns 0 when no
    manifest has history.
    """
    newest = 0
    for name in _MANIFESTS:
        try:
            completed = subprocess.run(
                ["git", "log", "-1", "--format=%ct", "--", name],
                cwd=str(repo_path),
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        text = completed.stdout.strip()
        if text.isdigit():
            newest = max(newest, int(text))
    return max(0, int((time.time() - newest) // 86400)) if newest else 0


class HealthChecker:
    """Measures health before and after a resurrection attempt."""

    def __init__(self, sandbox: DockerSandbox | None = None, image: str | None = None) -> None:
        """Initialize the checker.

        Args:
            sandbox: Sandbox runner; defaults to a new DockerSandbox.
            image: Optional Docker image override.
        """
        self.sandbox = sandbox or DockerSandbox()
        self.image = image

    async def measure(
        self,
        commands: Sequence[Sequence[str]],
        dependency_age: int = 0,
    ) -> HealthSnapshot:
        """Run validation commands and convert their output to a snapshot.

        Args:
            commands: Command sequences to execute.
            dependency_age: Age of the newest dependency in days.

        Returns:
            Aggregated HealthSnapshot.
        """
        logs: list[str] = []
        for command in commands:
            try:
                result = await self.sandbox.run(list(command), image=self.image)
                logs.append(self._log_for(result))
            except SandboxError as exc:
                logs.append(f"build failed: {exc}")
        return to_health_snapshot(parse_ci_logs(logs), dependency_age=dependency_age)

    async def measure_plan(
        self,
        plan: BuildPlan,
        workdir: Path,
        dependency_age: int = 0,
    ) -> tuple[HealthSnapshot, list[PhaseResult]]:
        """Install and test a repository copy, returning the snapshot and raw phases.

        Installs may use the network when ``sandbox_install_network`` is set (scripts
        disabled for npm). Tests always run with no network.
        """
        settings = get_settings()
        image = (
            self.image
            or settings.sandbox_image
            or (settings.sandbox_image_node if plan.system == "node" else settings.sandbox_image_python)
        )
        phases: list[PhaseResult] = []
        logs: list[str] = []
        install_ok = True
        for command in plan.install:
            try:
                result = await self.sandbox.run(
                    command, image=image, workdir=workdir, network=settings.sandbox_install_network
                )
            except SandboxUnavailableError:
                raise
            except SandboxError as exc:
                logs.append(f"build failed: {exc}")
                install_ok = False
                break
            phases.append(PhaseResult("install", result, tuple(command)))
            if result.exit_code != 0:
                logs.append(self._log_for(result))
                install_ok = False
                break
        if install_ok:
            for command in plan.test:
                try:
                    result = await self.sandbox.run(command, image=image, workdir=workdir, network=False)
                except SandboxUnavailableError:
                    raise
                except SandboxError as exc:
                    logs.append(f"build failed: {exc}")
                    break
                phases.append(PhaseResult("test", result, tuple(command)))
                logs.append(self._log_for(result))
        snapshot = to_health_snapshot(parse_ci_logs(logs), dependency_age=dependency_age)
        return snapshot, phases

    @staticmethod
    def _log_for(result: SandboxResult) -> str:
        """Turn a command result into CI-log text, keeping test counts on failure."""
        if result.exit_code == 0 and result.stdout.strip():
            return result.stdout
        reason = result.stderr.strip() or "no test output produced"
        return f"build failed (exit {result.exit_code}): {reason}\n{result.stdout}"

    def compare(self, before: HealthSnapshot, after: HealthSnapshot) -> dict[str, str]:
        """Describe metric deltas between two snapshots.

        Args:
            before: Baseline snapshot.
            after: Post-resurrection snapshot.

        Returns:
            Human-readable deltas keyed by metric name.
        """
        if not before.measured or not after.measured:
            return {"Status": "not measured: no sandbox run has been executed"}
        return {
            "Build status": f"{before.build_status.value} \u2192 {after.build_status.value}",
            "Passing tests": f"{before.passed_tests} \u2192 {after.passed_tests}",
            "Failing tests": f"{before.failed_tests} \u2192 {after.failed_tests}",
            "Known CVEs": f"{before.cve_count} \u2192 {after.cve_count}",
            "Duration": f"{before.duration}s \u2192 {after.duration}s",
        }


def unmeasured_snapshot(dependency_age: int = 0) -> HealthSnapshot:
    """A placeholder snapshot that says plainly that nothing was run."""
    return HealthSnapshot(
        build_status=BuildStatus.UNKNOWN,
        total_tests=0,
        passed_tests=0,
        failed_tests=0,
        skipped_tests=0,
        duration=0.0,
        dependency_age=dependency_age,
        cve_count=0,
        measured=False,
    )
