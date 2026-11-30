"""Tests for build/test health checking."""

from src.defibrillator.health import HealthChecker
from src.defibrillator.sandbox import SandboxResult


class StubSandbox:
    """Sandbox stub returning a canned test log."""

    async def run(self, command: list[str], image: str | None = None, timeout: int | None = None) -> SandboxResult:
        """Return a successful test summary regardless of command."""
        return SandboxResult(tuple(command), 0, "Tests: 20 total, 20 passed, 0 failed, 0 skipped\nDuration: 8s", "", 8.0)


async def test_measure_builds_snapshot() -> None:
    """Sandbox stdout is parsed into a health snapshot."""
    checker = HealthChecker(sandbox=StubSandbox())  # type: ignore[arg-type]
    snapshot = await checker.measure([["npm", "test"]], dependency_age=10)
    assert snapshot.passed_tests == 20
    assert snapshot.build_status.value == "pass"


def test_compare_reports_deltas(sample_certificate: object) -> None:
    """Before and after snapshots produce readable deltas."""
    before = sample_certificate.proof_of_life.before  # type: ignore[attr-defined]
    after = sample_certificate.proof_of_life.after  # type: ignore[attr-defined]
    deltas = HealthChecker().compare(before, after)
    assert "Build status" in deltas
    assert deltas["Build status"] == "fail → pass"
