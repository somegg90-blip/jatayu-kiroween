"""Parsing of CI logs into structured health snapshots."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from src.types import BuildStatus, HealthSnapshot

_TESTS_RE = re.compile(
    r"(?P<total>\d+)\s+total.*?(?P<passed>\d+)\s+passed.*?(?P<failed>\d+)\s+failed.*?(?P<skipped>\d+)\s+skipped",
    re.IGNORECASE | re.DOTALL,
)
_DURATION_RE = re.compile(r"[Dd]uration:?\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>s|ms)?")
_CVE_RE = re.compile(r"(?P<count>\d+)\s+(?:known\s+)?(?:vulnerabilit(?:y|ies)|CVEs?)", re.IGNORECASE)


@dataclass(frozen=True)
class CILogResult:
    """Aggregated result extracted from CI log text."""

    build_status: BuildStatus
    total_tests: int
    passed_tests: int
    failed_tests: int
    skipped_tests: int
    duration: float
    cve_count: int


_JEST_RE = re.compile(r"^\s*Tests:\s+(?P<body>.+?)\s+total\b", re.IGNORECASE | re.MULTILINE)
_MOCHA_RE = re.compile(r"^\s*(?P<n>\d+)\s+(?P<kind>passing|failing|pending)\b", re.IGNORECASE | re.MULTILINE)
_PYTEST_RE = re.compile(r"^=*\s*(?P<body>(?:\d+\s+\w+(?:,\s*)?)+)\s+in\s+[\d.]+s", re.IGNORECASE | re.MULTILINE)
_COUNT_RE = re.compile(r"(\d+)\s+(\w+)")


def _runner_counts(text: str) -> tuple[int, int, int, int]:
    """Read test counts from jest, mocha or pytest summaries.

    Returns:
        ``(total, passed, failed, skipped)``; zeros when no summary is found.
    """
    jest = _JEST_RE.search(text)
    if jest:
        counts = {name.lower(): int(n) for n, name in _COUNT_RE.findall(jest.group("body"))}
        total_match = re.search(r"(\d+)\s+total", jest.group(0), re.IGNORECASE)
        total = int(total_match.group(1)) if total_match else 0
        return total, counts.get("passed", 0), counts.get("failed", 0), counts.get("skipped", 0) + counts.get("todo", 0)
    mocha = {m.group("kind").lower(): int(m.group("n")) for m in _MOCHA_RE.finditer(text)}
    if mocha:
        passed, failed, skipped = mocha.get("passing", 0), mocha.get("failing", 0), mocha.get("pending", 0)
        return passed + failed + skipped, passed, failed, skipped
    pytest = _PYTEST_RE.search(text)
    if pytest:
        counts = {name.lower(): int(n) for n, name in _COUNT_RE.findall(pytest.group("body"))}
        passed = counts.get("passed", 0)
        failed = counts.get("failed", 0) + counts.get("error", 0) + counts.get("errors", 0)
        skipped = counts.get("skipped", 0) + counts.get("xfailed", 0)
        return passed + failed + skipped, passed, failed, skipped
    return 0, 0, 0, 0


def parse_ci_log(text: str) -> CILogResult:
    """Extract build and test metrics from a single CI log.

    Args:
        text: Raw CI log text.

    Returns:
        Parsed metrics with sensible defaults for missing fields.
    """
    tests = _TESTS_RE.search(text)
    duration = _DURATION_RE.search(text)
    cves = _CVE_RE.search(text)

    if tests:
        total = int(tests.group("total"))
        passed = int(tests.group("passed"))
        failed = int(tests.group("failed"))
        skipped = int(tests.group("skipped"))
    else:
        total, passed, failed, skipped = _runner_counts(text)
    seconds = float(duration.group("value")) if duration else 0.0
    if duration and duration.group("unit") == "ms":
        seconds /= 1000.0

    status = BuildStatus.FAIL if failed > 0 or re.search(r"build failed|fatal error", text, re.I) else BuildStatus.PASS
    return CILogResult(status, total, passed, failed, skipped, seconds, int(cves.group("count")) if cves else 0)


def parse_ci_logs(texts: Iterable[str]) -> CILogResult:
    """Combine multiple CI logs into one aggregate result.

    Args:
        texts: Iterable of raw CI log strings.

    Returns:
        Aggregated metrics across all supplied logs.
    """
    results = [parse_ci_log(text) for text in texts]
    if not results:
        return CILogResult(BuildStatus.FAIL, 0, 0, 0, 0, 0.0, 0)
    return CILogResult(
        build_status=BuildStatus.PASS if all(r.build_status == BuildStatus.PASS for r in results) else BuildStatus.FAIL,
        total_tests=sum(r.total_tests for r in results),
        passed_tests=sum(r.passed_tests for r in results),
        failed_tests=sum(r.failed_tests for r in results),
        skipped_tests=sum(r.skipped_tests for r in results),
        duration=sum(r.duration for r in results),
        cve_count=max(r.cve_count for r in results),
    )


def to_health_snapshot(result: CILogResult, dependency_age: int = 0) -> HealthSnapshot:
    """Convert a parsed CI result into a Pydantic health snapshot.

    Args:
        result: Parsed CI metrics.
        dependency_age: Age of the newest dependency in days.

    Returns:
        HealthSnapshot suitable for reports.
    """
    return HealthSnapshot(
        build_status=result.build_status,
        total_tests=result.total_tests,
        passed_tests=result.passed_tests,
        failed_tests=result.failed_tests,
        skipped_tests=result.skipped_tests,
        duration=result.duration,
        dependency_age=dependency_age,
        cve_count=result.cve_count,
    )
