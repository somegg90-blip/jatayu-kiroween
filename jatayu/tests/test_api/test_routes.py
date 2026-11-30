"""Tests for the REST endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import AsyncClient

from src.defibrillator.sandbox import SandboxResult
from src.types import Severity, TimelineEvent, TimelineEventType


class StubGitHubClient:
    """Offline GitHub client returning a minimal repository metadata set."""

    def __init__(self, settings: object = None) -> None:
        """Accept the settings argument used by the real client."""

    async def __aenter__(self) -> StubGitHubClient:
        """Return the stub as an async context manager."""
        return self

    async def __aexit__(self, *_exc: object) -> None:
        """Close the stub context."""

    async def get_repository(self, full_name: str) -> dict[str, object]:
        """Return repository metadata."""
        return {
            "language": "Python",
            "stargazers_count": 10,
            "open_issues_count": 2,
            "default_branch": "main",
        }

    async def list_issues(self, full_name: str) -> list[dict[str, object]]:
        """Return no issues."""
        return []

    async def list_pull_requests(self, full_name: str) -> list[dict[str, object]]:
        """Return no pull requests."""
        return []

    async def list_workflow_runs(self, full_name: str) -> list[dict[str, object]]:
        """Return no CI runs."""
        return []


@pytest.fixture
def mock_pipeline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Replace cloning, git ingestion, and GitHub access with offline stubs."""
    import src.api.routes as routes
    from src.config import get_settings

    # The stub repository has one event; relax the pre-inquest gate and keep reports in tmp.
    monkeypatch.setattr(get_settings(), "inquest_min_events", 1)
    monkeypatch.setattr(get_settings(), "artifacts_path", tmp_path / "artifacts")

    def fake_clone(url: str, dest: Path, **_kwargs: object) -> Path:
        dest.mkdir(parents=True, exist_ok=True)
        (dest / 'package.json').write_text('{"scripts": {"test": "jest"}}', encoding='utf-8')
        (dest / 'package-lock.json').write_text('{}', encoding='utf-8')
        return dest

    def fake_ingest(path: Path, **_kwargs: object) -> list[TimelineEvent]:
        return [
            TimelineEvent(
                id="tl-0001",
                type=TimelineEventType.COMMIT_FREQUENCY_DROP,
                timestamp=datetime(2024, 4, 7, tzinfo=UTC),
                severity=Severity.CRITICAL,
                actor="inquest-agent",
                description="Commit activity stopped",
                source_ref="commit:abc123",
            )
        ]

    monkeypatch.setattr(routes, "clone_repo", fake_clone)
    monkeypatch.setattr(routes, "ingest_git_history", fake_ingest)
    monkeypatch.setattr(routes, "GitHubClient", StubGitHubClient)


async def test_health_endpoint(client: AsyncClient) -> None:
    """The health endpoint reports ok."""
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


async def test_full_inquest_flow(client: AsyncClient, mock_pipeline: None) -> None:
    """An inquest can be run, stored, and read back."""
    created = await client.post("/api/v1/inquest", json={"repo": "acme/legacy-widget"})
    assert created.status_code == 201
    case_id = created.json()["id"]

    certificate = await client.get(f"/api/v1/certificates/{case_id}")
    assert certificate.status_code == 200
    assert certificate.json()["repoId"] == "acme-legacy-widget"

    log = await client.get(f"/api/v1/certificates/{case_id}/inquest-log")
    assert log.status_code == 200
    assert len(log.json()["entries"]) > 0

    timeline = await client.get(f"/api/v1/certificates/{case_id}/timeline")
    assert timeline.status_code == 200
    assert len(timeline.json()) > 0

    graph = await client.get(f"/api/v1/evidence/{case_id}")
    assert graph.status_code == 200
    assert "nodes" in graph.json()


async def test_missing_case_returns_404(client: AsyncClient) -> None:
    """Unknown case identifiers return a 404."""
    response = await client.get("/api/v1/certificates/does-not-exist")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_root_banner(client: AsyncClient) -> None:
    """The root endpoint advertises the API prefix."""
    response = await client.get("/")
    assert response.json()["api"] == "/api/v1"


async def test_autopsy_job_lifecycle(client: AsyncClient, mock_pipeline: None) -> None:
    """An autopsy accepts a job, runs it, and exposes progress and detail."""
    created = await client.post(
        "/api/v1/repos/acme-job/autopsy", json={"repo": "acme/job-repo"}
    )
    assert created.status_code == 202
    job_id = created.json()["jobId"]
    assert created.json()["status"] == "accepted"

    detail = await client.get(f"/api/v1/jobs/{job_id}")
    assert detail.status_code == 200
    assert detail.json()["jobId"] == job_id
    assert detail.json()["stage"] == "complete"
    assert detail.json()["progress"] == 1.0

    status = await client.get("/api/v1/repos/acme-job/status")
    assert status.status_code == 200
    assert status.json()["jobId"] == job_id


async def test_failed_job_hides_internals(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing pipeline marks the job failed without leaking the traceback."""
    import src.api.routes as routes

    def fail_clone(url: str, dest: Path, **_kwargs: object) -> Path:
        raise RuntimeError("clone exploded")

    monkeypatch.setattr(routes, "clone_repo", fail_clone)
    monkeypatch.setattr(routes, "GitHubClient", StubGitHubClient)
    created = await client.post(
        "/api/v1/repos/acme-fail/autopsy", json={"repo": "acme/fail-repo"}
    )
    assert created.status_code == 202
    job_id = created.json()["jobId"]

    detail = await client.get(f"/api/v1/jobs/{job_id}")
    assert detail.json()["stage"] == "failed"
    assert detail.json()["progress"] == 1.0
    assert "Traceback" not in detail.json()["error"]
    assert "clone exploded" not in detail.json()["error"]
    assert "Failed to clone" in detail.json()["error"]


async def test_unknown_job_returns_404(client: AsyncClient) -> None:
    """Unknown job and repository identifiers return 404."""
    assert (await client.get("/api/v1/jobs/missing")).status_code == 404
    assert (await client.get("/api/v1/repos/missing/status")).status_code == 404


class StubSandbox:
    """Sandbox stub returning a green test summary."""

    async def run(
        self,
        command: list[str],
        image: str | None = None,
        timeout: int | None = None,
        workdir: object = None,
        network: bool = False,
    ) -> SandboxResult:
        """Return a successful CI result for any command."""
        return SandboxResult(
            tuple(command),
            0,
            "Tests: 20 total, 20 passed, 0 failed, 0 skipped",
            "",
            1.0,
        )

    async def cleanup(self) -> None:
        """Nothing to remove: the stub creates no volumes."""


async def test_resurrection_requires_spec(client: AsyncClient) -> None:
    """Resurrection without a generated spec returns 404."""
    response = await client.post("/api/v1/repos/no-spec-repo/resurrect", json={})
    assert response.status_code == 404
    assert (await client.get("/api/v1/repos/no-spec-repo/resurrect")).status_code == 404


async def test_resurrection_job_lifecycle(
    client: AsyncClient, mock_pipeline: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A generated spec can be resurrected and the result read back."""
    import src.api.routes as routes

    monkeypatch.setattr(routes, "DockerSandbox", StubSandbox)
    await client.post("/api/v1/repos/acme-resurrect/autopsy", json={"repo": "acme/resurrect"})

    created = await client.post("/api/v1/repos/acme-resurrect/resurrect", json={})
    assert created.status_code == 202
    job_id = created.json()["jobId"]

    detail = await client.get(f"/api/v1/jobs/{job_id}")
    assert detail.json()["stage"] in {"complete", "partial_success"}
    assert detail.json()["progress"] == 1.0

    result = await client.get("/api/v1/repos/acme-resurrect/resurrect")
    assert result.status_code == 200
    assert len(result.json()["sandboxResult"]) == 5
    assert "proofOfLife" in result.json()
    assert "logs" not in result.json()


async def test_spec_validation_failure_fails_job(
    client: AsyncClient, mock_pipeline: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An invalid spec fails the job with a validation message."""
    import src.api.routes as routes

    monkeypatch.setattr(routes, "_validate_spec", lambda spec, path: ["bad task dependency"])
    await client.post("/api/v1/repos/acme-invalid-spec/autopsy", json={"repo": "acme/invalid-spec"})
    created = await client.post("/api/v1/repos/acme-invalid-spec/resurrect", json={})
    assert created.status_code == 202

    detail = await client.get(f"/api/v1/jobs/{created.json()['jobId']}")
    assert detail.json()["stage"] == "failed"
    assert "Spec validation failed" in detail.json()["message"]


async def test_non_github_url_rejected(client: AsyncClient) -> None:
    """Only GitHub URLs are accepted."""
    response = await client.post(
        "/api/v1/repos/bad-url/autopsy",
        json={"repo": "https://gitlab.com/acme/widget"},
    )
    assert response.status_code == 400
    assert "Only GitHub" in response.json()["detail"]


async def test_empty_repo_returns_422(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repository with no commits cannot be analyzed."""
    import src.api.routes as routes

    def clone(url: str, dest: Path, **_kwargs: object) -> Path:
        dest.mkdir(parents=True, exist_ok=True)
        return dest

    monkeypatch.setattr(routes, "clone_repo", clone)
    monkeypatch.setattr(routes, "ingest_git_history", lambda path, **_kwargs: [])
    monkeypatch.setattr(routes, "GitHubClient", StubGitHubClient)

    response = await client.post("/api/v1/inquest", json={"repo": "acme/empty"})
    assert response.status_code == 422
    assert "no commit history" in response.json()["detail"].lower()


async def test_recent_repo_marked_active(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recently active repositories are flagged instead of pronounced dead."""
    # Also covers the time-of-death fallback: the stub clone has no git history, so no
    # activity can be measured and the old behavior (last event date) is used with a note.
    import src.api.routes as routes
    from src.config import get_settings

    monkeypatch.setattr(get_settings(), "inquest_min_events", 1)

    def clone(url: str, dest: Path, **_kwargs: object) -> Path:
        dest.mkdir(parents=True, exist_ok=True)
        return dest

    def recent_events(path: Path, **_kwargs: object) -> list[TimelineEvent]:
        return [
            TimelineEvent(
                id="tl-recent",
                type=TimelineEventType.COMMIT_FREQUENCY_CHANGE,
                timestamp=datetime.now(UTC),
                severity=Severity.INFO,
                actor="dev",
                description="Recent commit",
                source_ref="commit:recent",
            )
        ]

    monkeypatch.setattr(routes, "clone_repo", clone)
    monkeypatch.setattr(routes, "ingest_git_history", recent_events)
    monkeypatch.setattr(routes, "GitHubClient", StubGitHubClient)

    response = await client.post("/api/v1/inquest", json={"repo": "acme/active"})
    assert response.status_code == 201
    assert response.json()["activityStatus"] == "RECENTLY_ACTIVE"
    assert "appears active" in response.json()["statusNote"].lower()


async def test_repo_certificate_endpoint(client: AsyncClient, mock_pipeline: None) -> None:
    """A certificate can be fetched by repository id for shareable URLs."""
    await client.post("/api/v1/inquest", json={"repo": "acme/cert"})
    response = await client.get("/api/v1/repos/acme-cert/certificate")
    assert response.status_code == 200
    assert response.json()["repoId"] == "acme-cert"


async def test_certificate_exposes_time_of_death_and_phases(
    client: AsyncClient, mock_pipeline: None
) -> None:
    """New time-of-death fields and phase data are present, and the phases endpoint serves them."""
    created = await client.post("/api/v1/inquest", json={"repo": "acme/phases"})
    assert created.status_code == 201
    body = created.json()
    # The stub clone has no git history, so activity cannot validate an event: it falls back.
    assert body["timeOfDeathMethod"] in {"scored_event", "changepoint", "fallback"}
    assert body["timeOfDeath"] == body["vitals"]["timeOfDeath"]
    assert body["activityBeforeDeath"] >= 0 and body["activityAfterDeath"] >= 0
    assert all(event["phase"] in {"healthy", "declining", "deceased"} for event in body["timeline"])
    assert [item["phase"] for item in body["timelinePhases"]] == ["healthy", "declining", "deceased"]
    if body["timeOfDeathEvent"]:
        assert body["timeOfDeathEvent"]["phase"] is not None

    phases = await client.get("/api/v1/repos/acme-phases/timeline/phases")
    assert phases.status_code == 200
    assert phases.json() == body["timelinePhases"]


async def test_timeline_phases_404_without_certificate(client: AsyncClient) -> None:
    """The phases endpoint returns 404 when no certificate exists."""
    response = await client.get("/api/v1/repos/nothing-here/timeline/phases")
    assert response.status_code == 404
