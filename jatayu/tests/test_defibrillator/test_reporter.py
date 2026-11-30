"""Tests for proof-of-life reporting."""

from src.defibrillator.reporter import ProofReporter
from src.types import HealthSnapshot


def test_reporter_builds_proof() -> None:
    """A green after-snapshot yields a restored-pulse verdict."""
    before = HealthSnapshot(
        build_status="fail", total_tests=10, passed_tests=7, failed_tests=3,
        skipped_tests=0, duration=12.0, dependency_age=900, cve_count=4,
    )
    after = before.model_copy(update={"build_status": "pass", "failed_tests": 0, "passed_tests": 10})
    proof = ProofReporter().build("repo-1", before, after, {}, [], [], "https://example.com/pr/1")
    assert proof.resurrection_verdict == "PULSE RESTORED"
    assert proof.pr_link == "https://example.com/pr/1"


def _snapshot(status: str, total: int, failed: int, measured: bool = True) -> HealthSnapshot:
    return HealthSnapshot(
        build_status=status, total_tests=total, passed_tests=total - failed, failed_tests=failed,
        skipped_tests=0, duration=1.0, dependency_age=0, cve_count=0, measured=measured,
    )


def test_green_before_and_after_is_not_called_restored() -> None:
    """A repository that already passed (the kriskowal/q case: 243/243 before) is not 'restored'."""
    before = _snapshot("pass", 243, 0)
    proof = ProofReporter().build("q", before, before.model_copy(), {}, [], [])
    assert proof.resurrection_verdict == "ALREADY PASSING"
    assert "not a resurrection" in proof.executive_summary


def test_unmeasured_baseline_does_not_count_as_already_passing() -> None:
    """Without a measured baseline, a green after-state is still a restored pulse."""
    before = _snapshot("unknown", 0, 0, measured=False)
    proof = ProofReporter().build("r", before, _snapshot("pass", 5, 0), {}, [], [])
    assert proof.resurrection_verdict == "PULSE RESTORED"


def test_failing_after_is_not_restored() -> None:
    """Failures after the run mean the pulse was not restored, whatever the baseline."""
    proof = ProofReporter().build("r", _snapshot("pass", 5, 0), _snapshot("fail", 5, 2), {}, [], [])
    assert proof.resurrection_verdict == "PULSE NOT RESTORED"
