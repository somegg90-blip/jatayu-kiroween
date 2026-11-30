"""Dry-run the Defibrillator on one GitHub repository and print before/after health.

Uses the real sandbox, build detection, task executor and health parser, so the result is
what JATAYU itself would report. Nothing is pushed; the clone is a throwaway copy.

Usage (from jatayu/, Docker must be running):
    python scripts/try_resurrection.py owner/name [owner/name ...]

Exit code 0 when every repository went from failing to passing.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import get_settings  # noqa: E402
from src.defibrillator.executor import prepare_workdir, run_tasks  # noqa: E402
from src.defibrillator.health import (  # noqa: E402
    BuildPlan,
    HealthChecker,
    dependency_age_days,
    detect_build_system,
)
from src.defibrillator.sandbox import DockerSandbox, SandboxError  # noqa: E402
from src.ingestion.git import clone_repo  # noqa: E402
from src.types import HealthSnapshot, Task, TaskRisk  # noqa: E402
from src.validation import clone_url, parse_github_repo  # noqa: E402

# The same automatable task the generated spec contains.
PATCH_TASK = Task(
    id="T-003",
    description="Patch vulnerable dependencies identified during the inquest.",
    files_affected=["package.json", "package-lock.json"],
    risk=TaskRisk.MEDIUM,
    rollback_command="git checkout -- package.json package-lock.json",
    dependencies=[],
    acceptance_criteria="npm audit reports fewer vulnerabilities and tests still pass.",
)


def _line(label: str, snap: HealthSnapshot) -> str:
    return (
        f"  {label:7s} build={snap.build_status.value:7s} tests={snap.passed_tests}/{snap.total_tests} "
        f"failed={snap.failed_tests} skipped={snap.skipped_tests}"
    )


async def try_one(reference: str) -> bool:
    """Clone, measure, patch, re-measure. Returns True for a red-to-green result."""
    owner, name = parse_github_repo(reference)
    settings = get_settings()
    print(f"\n== {owner}/{name}")
    with tempfile.TemporaryDirectory(prefix="jatayu-try-") as tmp:
        source = Path(tmp) / "repo"
        clone_repo(clone_url(owner, name), source, timeout=settings.clone_timeout_seconds)
        plan = detect_build_system(source)
        if plan is None:
            print("  UNSUPPORTED: no package.json test script and no Python project files.")
            return False
        print(f"  build system: {plan.system}; install={plan.install}; test={plan.test}")
        workdir = prepare_workdir(source, Path(tmp) / "work")
        sandbox = DockerSandbox()
        try:
            return await _measure_patch_measure(plan, workdir, source, sandbox)
        finally:
            await sandbox.cleanup()


async def _measure_patch_measure(plan: BuildPlan, workdir: Path, source: Path, sandbox: DockerSandbox) -> bool:
    """Baseline, run the automatable task, re-measure, and print the result."""
    settings = get_settings()
    checker = HealthChecker(sandbox)
    age = dependency_age_days(source)
    before, phases = await checker.measure_plan(plan, workdir, age)
    print(_line("before", before))
    for item in phases:
        print(f"    {item.phase:7s} exit={item.result.exit_code} {' '.join(item.command)}")
        if item.result.exit_code != 0:
            lines = (item.result.stderr + "\n" + item.result.stdout).strip().splitlines()
            cause = next((line.strip() for line in lines if "Error" in line and " at " not in line), None)
            if cause:
                print(f"      cause: {cause[:200]}")
            tail = (item.result.stderr or item.result.stdout).strip().splitlines()[-6:]
            print("      " + "\n      ".join(tail))
    image = settings.sandbox_image or (
        settings.sandbox_image_node if plan.system == "node" else settings.sandbox_image_python
    )
    executed, _ = await run_tasks([PATCH_TASK], plan, sandbox, workdir, image)
    for task in executed:
        print(f"  task {task.task_id}: {task.status} ({task.detail})")
    after, _ = await checker.measure_plan(plan, workdir, age)
    print(_line("after", after))
    red_to_green = (
        before.build_status.value == "fail"
        and after.build_status.value == "pass"
        and after.total_tests > 0
        and after.failed_tests == 0
    )
    verdict = (
        "RED -> GREEN"
        if red_to_green
        else "ALREADY GREEN (not a resurrection)"
        if before.build_status.value == "pass"
        else "STILL FAILING"
    )
    print(f"  RESULT: {verdict}")
    return red_to_green


async def main(references: list[str]) -> int:
    results = []
    for reference in references:
        try:
            results.append(await try_one(reference))
        except SandboxError as exc:
            print(f"  SANDBOX ERROR: {exc}. Is Docker Desktop running?")
            results.append(False)
        except Exception as exc:  # noqa: BLE001 - report and continue with the next repository
            print(f"  ERROR: {exc}")
            results.append(False)
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
