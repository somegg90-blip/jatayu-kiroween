"""Shared pytest fixtures for the JATAYU test suite."""

from __future__ import annotations

import os

# Tests must never call a real LLM or require the developer's API key.
# These are set before importing src modules so cached Settings see them.
os.environ.setdefault("LLM_PROVIDER", "deterministic")
os.environ["JATAYU_API_KEY"] = ""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.db import Base, get_session
from src.main import app
from src.types import (
    Claim,
    ClaimCategory,
    DeathCertificate,
    Evidence,
    EvidenceSourceType,
    HealthSnapshot,
    InquestLog,
    InquestLogEntry,
    ProjectVitals,
    ProofOfLife,
    PulseSample,
    Severity,
    TimelineEvent,
    TimelineEventType,
    Verdict,
)

NOW = datetime(2026, 11, 16, 9, 42, tzinfo=UTC)


@pytest.fixture
def sample_evidence() -> list[Evidence]:
    """Provide a small set of evidence artifacts."""
    return [
        Evidence(
            id="ev-001",
            source_type=EvidenceSourceType.COMMIT,
            source_url="https://github.com/acme/widget/commit/a91f3c2",
            source_id="a91f3c2",
            excerpt="final commit",
            relevance_score=0.9,
            fetched_at=NOW,
        ),
        Evidence(
            id="ev-002",
            source_type=EvidenceSourceType.CI_RUN,
            source_url="https://github.com/acme/widget/actions/runs/1",
            source_id="run_1",
            excerpt="build failed",
            relevance_score=0.7,
            fetched_at=NOW,
        ),
    ]


@pytest.fixture
def sample_events() -> list[TimelineEvent]:
    """Provide a small forensic timeline."""
    return [
        TimelineEvent(
            id="tl-001",
            type=TimelineEventType.COMMIT_FREQUENCY_DROP,
            timestamp=datetime(2024, 1, 1, tzinfo=UTC),
            severity=Severity.CRITICAL,
            actor="agent",
            description="commits stopped",
            source_ref="analysis:cadence",
        ),
        TimelineEvent(
            id="tl-002",
            type=TimelineEventType.STALLED_ISSUE,
            timestamp=datetime(2024, 2, 1, tzinfo=UTC),
            severity=Severity.WARNING,
            actor="agent",
            description="issues stalled",
            source_ref="analysis:issues",
        ),
    ]


@pytest.fixture
def sample_verdict() -> Verdict:
    """Provide a verdict model."""
    return Verdict(
        id="verdict-1",
        repo_id="acme-widget",
        cause_of_death="Maintainer abandonment",
        confidence=94,
        time_of_death=NOW,
        contributing_factors=["no commits", "dependency rot"],
        created_at=NOW,
    )


@pytest.fixture
def sample_certificate(
    sample_evidence: list[Evidence],
    sample_events: list[TimelineEvent],
    sample_verdict: Verdict,
) -> DeathCertificate:
    """Provide a complete death certificate."""
    claim = Claim(
        id="claim-01",
        repo_id="acme-widget",
        text="The project is unmaintained.",
        category=ClaimCategory.HUMAN,
        confidence=92,
        evidence=sample_evidence,
        created_at=NOW,
    )
    before = HealthSnapshot(
        build_status="fail", total_tests=10, passed_tests=7, failed_tests=3,
        skipped_tests=0, duration=12.0, dependency_age=900, cve_count=4,
    )
    after = HealthSnapshot(
        build_status="pass", total_tests=10, passed_tests=10, failed_tests=0,
        skipped_tests=0, duration=8.0, dependency_age=5, cve_count=0,
    )
    proof = ProofOfLife(
        id="pol-1",
        repo_id="acme-widget",
        executive_summary="Pulse restored.",
        before=before,
        after=after,
        delta_summary={"Build status": "fail → pass"},
        tasks_executed=[],
        resurrection_verdict="PULSE RESTORED",
        remaining_risks=[],
    )
    log = InquestLog(
        repo_id="acme-widget",
        entries=[
            InquestLogEntry(
                round=1,
                agent_name="intake-agent",
                agent_role="Intake",
                rationale="Opened the case.",
                timestamp=NOW,
            )
        ],
        final_verdict=sample_verdict,
    )
    return DeathCertificate(
        id="cert-1",
        repo_id="acme-widget",
        vitals=ProjectVitals(
            name="widget",
            url="https://github.com/acme/widget",
            last_commit_date=NOW,
            time_of_death=NOW,
            primary_language="JavaScript",
            repo_size=1024,
            stars=100,
            open_issues=20,
        ),
        verdict=sample_verdict,
        claims=[claim],
        proof_of_life=proof,
        pulse_data=[PulseSample(date="2026-11-16", health_score=0.4)],
        timeline=sample_events,
        inquest_log=log,
    )


@pytest_asyncio.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    """Provide an in-memory SQLite engine with all tables created."""
    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Provide an async session bound to the in-memory engine."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as active:
        yield active


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """Provide an httpx ASGI client with the database dependency overridden."""

    async def override_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = override_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _isolate_runtime_state(monkeypatch: pytest.MonkeyPatch, tmp_path: "object") -> None:
    """Reset rate limits and job slots, and keep generated artifacts out of the repo."""
    import src.api.security as security
    from src.config import get_settings

    security.reset_rate_limits()
    security._RUNNING = 0
    monkeypatch.setattr(get_settings(), "artifacts_path", tmp_path / "artifacts")
