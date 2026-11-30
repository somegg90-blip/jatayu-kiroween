"""Tests for CI log parsing."""

from src.ingestion.ci import parse_ci_log, parse_ci_logs, to_health_snapshot
from src.types import BuildStatus


def test_parse_ci_log_extracts_metrics() -> None:
    """Test counts, duration, and CVEs are parsed from text."""
    log = "Tests: 412 total, 301 passed, 98 failed, 13 skipped. Duration: 184.2s. Found 6 vulnerabilities."
    result = parse_ci_log(log)
    assert result.total_tests == 412
    assert result.failed_tests == 98
    assert result.duration == 184.2
    assert result.cve_count == 6
    assert result.build_status == BuildStatus.FAIL


def test_parse_ci_logs_and_snapshot() -> None:
    """Aggregated logs convert to a health snapshot."""
    logs = ["Tests: 10 total, 8 passed, 2 failed, 0 skipped", "Tests: 10 total, 10 passed, 0 failed, 0 skipped"]
    aggregate = parse_ci_logs(logs)
    assert aggregate.total_tests == 20
    snapshot = to_health_snapshot(aggregate, dependency_age=30)
    assert snapshot.dependency_age == 30
    assert snapshot.build_status == BuildStatus.FAIL
