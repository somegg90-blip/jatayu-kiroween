"""Tests for the host-level fallback sandbox."""

import pytest

from src.config import get_settings
from src.defibrillator.process_sandbox import ProcessSandbox
from src.defibrillator.sandbox import SandboxError


async def test_process_sandbox_runs_command(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    """The fallback executes real commands when explicitly enabled."""
    settings = get_settings()
    monkeypatch.setattr(settings, "host_sandbox_enabled", True)
    target = tmp_path / "input.txt"  # type: ignore[attr-defined]
    target.write_text("hello", encoding="utf-8")
    result = await ProcessSandbox().run(["python", "-c", "print(open('input.txt').read())"], workdir=target.parent)
    assert result.exit_code == 0
    assert "hello" in result.stdout


async def test_process_sandbox_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fallback refuses to run unless explicitly enabled."""
    monkeypatch.setattr(get_settings(), "host_sandbox_enabled", False)
    with pytest.raises(SandboxError, match="disabled"):
        await ProcessSandbox().run(["echo", "hi"])
