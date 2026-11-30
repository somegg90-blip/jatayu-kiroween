"""Execution of resurrection tasks inside the sandbox.

Only tasks with a defined, automatable action are run. Every other task is
reported as ``skipped`` with the reason. Nothing here claims a task succeeded
unless its command exited 0.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

from src.config import get_settings
from src.defibrillator.health import BuildPlan, PhaseResult
from src.defibrillator.sandbox import DockerSandbox, SandboxError, SandboxUnavailableError
from src.hooks.pipeline import topological_levels
from src.types import ExecutedTask, Task


def prepare_workdir(source: Path, destination: Path) -> Path:
    """Copy a clone (without ``.git``) into a throwaway directory the container may write to."""
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns(".git"), symlinks=True)
    for root, dirs, files in os.walk(destination):
        for name in [*dirs, *files]:
            path = Path(root) / name
            if path.is_symlink():
                continue
            try:
                path.chmod(path.stat().st_mode | stat.S_IRWXU | stat.S_IRWXG | stat.S_IRWXO)
            except OSError:
                continue
    destination.chmod(0o777)
    return destination


def actions_for(task: Task, plan: BuildPlan) -> tuple[list[list[str]], str]:
    """Return the sandbox commands for a task and a note explaining the choice.

    An empty command list means the task is not automatable. The note says why.
    """
    description = task.description.lower()
    if description.startswith("snapshot"):
        return [], "satisfied by the baseline measurement"
    if description.startswith("patch vulnerable") and plan.system == "node":
        return [["npm", "audit", "fix", "--ignore-scripts", "--no-fund"]], "npm audit fix (no --force)"
    return [], "no automated action is defined for this task; apply it manually"


async def run_tasks(
    tasks: list[Task],
    plan: BuildPlan,
    sandbox: DockerSandbox,
    workdir: Path,
    image: str,
) -> tuple[list[ExecutedTask], list[PhaseResult]]:
    """Run each task in dependency order and report what actually happened."""
    settings = get_settings()
    by_id = {task.id: task for task in tasks}
    order = [task_id for level in topological_levels(tasks) for task_id in level]
    outcomes: dict[str, ExecutedTask] = {}
    phases: list[PhaseResult] = []
    for task_id in order:
        task = by_id[task_id]
        blocked = [dep for dep in task.dependencies if outcomes.get(dep) and outcomes[dep].status == "failed"]
        if blocked:
            outcomes[task_id] = ExecutedTask(
                task_id=task_id, status="skipped", duration=0.0, detail=f"dependency failed: {', '.join(blocked)}"
            )
            continue
        commands, note = actions_for(task, plan)
        if not commands:
            status = "success" if note.startswith("satisfied") else "skipped"
            outcomes[task_id] = ExecutedTask(task_id=task_id, status=status, duration=0.0, detail=note)
            continue
        total = 0.0
        status, detail = "success", note
        for command in commands:
            try:
                result = await sandbox.run(
                    command, image=image, workdir=workdir, network=settings.sandbox_install_network
                )
            except SandboxUnavailableError:
                raise
            except SandboxError as exc:
                status, detail = "failed", str(exc)
                break
            phases.append(PhaseResult("task", result, tuple(command)))
            total += result.duration
            if result.exit_code != 0:
                status, detail = "failed", f"{note}: exit code {result.exit_code}"
                break
        outcomes[task_id] = ExecutedTask(task_id=task_id, status=status, duration=round(total, 3), detail=detail)
    return [outcomes[task.id] for task in tasks], phases
