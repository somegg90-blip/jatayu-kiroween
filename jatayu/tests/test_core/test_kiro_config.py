"""The .kiro directory stays valid: specs, steering and hooks (see scripts/kiro_check.py)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_specs_are_complete_and_cross_referenced() -> None:
    """Every spec has three files and every cited requirement exists."""
    assert _load("kiro_check").check_specs() == []


def test_steering_front_matter_and_references() -> None:
    """Steering files declare a valid inclusion mode and the backend's files exist."""
    assert _load("kiro_check").check_steering() == []


def test_hooks_are_valid() -> None:
    """Hook JSON uses known triggers and every script a hook runs exists."""
    assert _load("kiro_check").check_hooks() == []


def _guard(command: str) -> str:
    payload = json.dumps({"toolInput": {"command": command}})
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "guard_shell.py")],
        input=payload, capture_output=True, text=True, timeout=30, check=True,
    )
    return result.stdout


def test_guard_asks_before_destructive_commands() -> None:
    """The PreToolUse guard asks for confirmation on destructive or sandbox-weakening commands."""
    for command in (
        "git push --force origin main",
        "git reset --hard HEAD~3",
        "rm -rf build",
        "Remove-Item -Recurse -Force dist",
        "docker run --privileged node:20 npm test",
        "docker run -v /var/run/docker.sock:/var/run/docker.sock x",
        "npm audit fix --force",
    ):
        output = _guard(command)
        assert '"permissionDecision": "ask"' in output, command


def test_guard_stays_silent_for_normal_commands() -> None:
    """Routine commands pass without a prompt."""
    for command in ("python -m pytest -q", "npm run build", "git status", "git push origin feature"):
        assert _guard(command) == "", command
