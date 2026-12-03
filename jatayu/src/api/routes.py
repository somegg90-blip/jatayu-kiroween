"""All FastAPI endpoints for the JATAYU backend."""

from __future__ import annotations

import asyncio
import logging
import tempfile
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from fastapi import Path as PathParam
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.exceptions import (
    EmptyRepoError,
    IngestionFailedError,
    JataayuError,
    PrivateRepoError,
    RateLimitError,
    RepoTooLargeError,
    UpstreamUnavailableError,
)
from src.api.security import acquire_job_slot, rate_limit, release_job_slot, require_api_key
from src.config import Settings, get_settings
from src.db import (
    SessionFactory,
    certificate_from_record,
    get_session,
    load_case,
    log_from_record,
    save_case,
    timeline_from_record,
)
from src.defibrillator.executor import prepare_workdir, run_tasks
from src.defibrillator.health import (
    HealthChecker,
    PhaseResult,
    dependency_age_days,
    detect_build_system,
    unmeasured_snapshot,
)
from src.defibrillator.process_sandbox import ProcessSandbox
from src.defibrillator.reporter import ProofReporter
from src.defibrillator.sandbox import DockerSandbox, SandboxError
from src.evidence.graph import EvidenceGraph
from src.hooks.pipeline import (
    DefibRequest,
    DefibResult,
    HookEvent,
    IngestionPayload,
    InquestPayload,
    TimelinePayload,
    VerdictPayload,
    emit,
    validate_spec,
)
from src.ingestion.git import clone_repo, commit_times, ingest_git_history, last_commit_time
from src.ingestion.github import GitHubClient
from src.inquest.engine import DeterministicLLMClient, InquestContext, InquestEngine
from src.inquest.steering import load_steering
from src.specs.writer import SpecWriter
from src.timeline.builder import summarize_phases, tag_phases
from src.timeline.changepoint import detect_activity_changepoints, health_series
from src.timeline.scorer import get_time_of_death, score_event
from src.types import (
    DeathCertificate,
    Evidence,
    EvidenceSourceType,
    InquestLog,
    InquestRequest,
    JobAccepted,
    JobStage,
    JobStatus,
    ProjectVitals,
    RepoConfig,
    ResurrectionResult,
    ResurrectionSpec,
    ResurrectRequest,
    SandboxRunSummary,
    Severity,
    TimelineEvent,
    TimelineEventType,
    TimelinePhaseSummary,
    Verdict,
)
from src.validation import REPO_ID_PATTERN, clone_url, is_valid_repo_id, parse_github_repo

router = APIRouter(prefix="/api/v1", tags=["jataayu"])
_GUARDS = [Depends(require_api_key), Depends(rate_limit)]

RepoId = Annotated[str, PathParam(pattern=REPO_ID_PATTERN, max_length=100)]

logger = logging.getLogger(__name__)

# In-memory job store. A lock keeps concurrent stage updates from racing.
_JOBS: dict[str, JobStatus] = {}
_JOBS_LOCK = threading.Lock()
_TERMINAL = {JobStage.COMPLETE, JobStage.FAILED, JobStage.PARTIAL_SUCCESS}
_MAX_JOBS = 1000


def _domain_http_error(exc: JataayuError) -> HTTPException:
    """Translate a domain error into a FastAPI HTTP exception."""
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


def _public_error(exc: BaseException) -> str:
    """Return a client-safe message for an exception. Details stay in the server log."""
    if isinstance(exc, HTTPException):
        return str(exc.detail)
    if isinstance(exc, JataayuError):
        return exc.detail
    return "Internal error. See the server log for details."


def _prune_jobs() -> None:
    """Drop finished jobs past their TTL and cap the store size. Caller holds the lock."""
    cutoff = datetime.now(UTC) - timedelta(seconds=get_settings().job_ttl_seconds)
    for job_id in [j.job_id for j in _JOBS.values() if j.stage in _TERMINAL and j.updated_at < cutoff]:
        del _JOBS[job_id]
    if len(_JOBS) >= _MAX_JOBS:
        oldest = sorted(_JOBS.values(), key=lambda item: item.updated_at)[: len(_JOBS) - _MAX_JOBS + 1]
        for job in oldest:
            del _JOBS[job.job_id]


def create_job(repo_id: str) -> JobStatus:
    """Create and store a new pending job for a repository."""
    now = datetime.now(UTC)
    job = JobStatus(
        job_id=str(uuid4()),
        repo_id=repo_id,
        stage=JobStage.PENDING,
        progress=0.0,
        message="Job accepted and queued",
        created_at=now,
        updated_at=now,
    )
    with _JOBS_LOCK:
        _prune_jobs()
        _JOBS[job.job_id] = job
    logger.info("job %s queued for %s", job.job_id, repo_id)
    return job


def update_job_status(
    job_id: str,
    stage: JobStage | str,
    progress: float,
    message: str,
    error: str | None = None,
) -> None:
    """Update a job's stage, progress, message, and optional error."""
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            logger.warning("update for unknown job %s", job_id)
            return
        job.stage = JobStage(stage)
        job.progress = min(1.0, max(0.0, progress))
        job.message = message
        job.updated_at = datetime.now(UTC)
        job.error = error
    logger.info("job %s: %s (%.0f%%) %s", job_id, stage, job.progress * 100, message)


def _latest_job(repo_id: str) -> JobStatus | None:
    """Return the most recently created job for a repository."""
    with _JOBS_LOCK:
        jobs = [job for job in _JOBS.values() if job.repo_id == repo_id]
    return max(jobs, key=lambda item: item.created_at) if jobs else None


def _progress(job_id: str | None, stage: JobStage, progress: float, message: str) -> None:
    """Emit a progress update when a job ID is supplied."""
    if job_id:
        update_job_status(job_id, stage, progress, message)


# In-memory stores for generated specs, completed resurrections and repo ownership.
_SPECS: dict[str, ResurrectionSpec] = {}
_LATEST_SPEC_BY_REPO: dict[str, str] = {}
_RESURRECTIONS: dict[str, ResurrectionResult] = {}
_REPO_TARGETS: dict[str, str] = {}
_STORE_LOCK = threading.Lock()


def _store_spec(repo_id: str, spec: ResurrectionSpec) -> None:
    """Register a generated spec for later lookup by ID or repository."""
    with _STORE_LOCK:
        _SPECS[spec.id] = spec
        _LATEST_SPEC_BY_REPO[repo_id] = spec.id
    logger.info("stored resurrection spec %s for %s", spec.id, repo_id)


def _get_spec(spec_id: str, repo_id: str) -> ResurrectionSpec | None:
    """Return a spec only when it exists and belongs to the repository."""
    with _STORE_LOCK:
        spec = _SPECS.get(spec_id)
    if spec is None or spec.repo_id != repo_id:
        return None
    return spec


def _latest_spec(repo_id: str) -> ResurrectionSpec | None:
    """Return the most recently generated spec for a repository."""
    with _STORE_LOCK:
        spec_id = _LATEST_SPEC_BY_REPO.get(repo_id)
        spec = _SPECS.get(spec_id) if spec_id else None
    return spec


def _claim_repo_id(repo_id: str, full_name: str) -> None:
    """Bind a repo_id to one repository so another request cannot overwrite its case."""
    key = full_name.lower()
    with _STORE_LOCK:
        owner = _REPO_TARGETS.setdefault(repo_id, key)
    if owner != key:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This repo_id is already bound to a different repository.",
        )


def _parse_repo(value: str) -> str:
    """Normalize a GitHub URL or owner/repo string into a validated owner/repo string."""
    owner, name = parse_github_repo(value)
    return f"{owner}/{name}"


def _parse_repo_url(url: str) -> tuple[str, str]:
    """Return a validated ``(owner, name)`` for a GitHub URL or owner/repo string.

    Raises:
        JataayuError: If the reference is not a plain GitHub repository.
    """
    return parse_github_repo(url)


def _as_datetime(value: object) -> datetime:
    """Coerce a GitHub timestamp into an aware datetime."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    return datetime.now(UTC)


def _unwrap(value: object, default: object) -> object:
    """Replace a gather() exception with a safe default."""
    return default if isinstance(value, BaseException) else value


def _empty_if_error(value: object) -> list:
    """Return an empty list when a gathered GitHub call failed."""
    return [] if isinstance(value, BaseException) or not isinstance(value, list) else value


def _make_event(
    index: int,
    kind: TimelineEventType,
    when: datetime,
    severity: Severity,
    actor: str,
    description: str,
    source_ref: str,
) -> TimelineEvent:
    """Build a TimelineEvent whose ID is unique across sources."""
    prefix = source_ref.split(":", 1)[0]
    return TimelineEvent(
        id=f"{prefix}-{index:04d}",
        type=kind,
        timestamp=when,
        severity=severity,
        actor=actor,
        description=description,
        source_ref=source_ref,
    )


def _events_from_issues(issues: list[dict], now: datetime) -> list[TimelineEvent]:
    """Convert stale open GitHub issues into STALLED_ISSUE events."""
    events: list[TimelineEvent] = []
    for issue in issues:
        if issue.get("pull_request") or issue.get("state") != "open":
            continue
        created = _as_datetime(issue.get("created_at"))
        age = (now - created).days
        if age < 90:
            continue
        number = issue.get("number", "?")
        actor = (issue.get("user") or {}).get("login", "unknown")
        events.append(
            _make_event(
                len(events) + 1,
                TimelineEventType.STALLED_ISSUE,
                created,
                Severity.WARNING,
                str(actor),
                f"Issue #{number} open {age} days: {issue.get('title', '')}",
                f"issue:{number}",
            )
        )
    return events


def _events_from_prs(prs: list[dict], now: datetime) -> list[TimelineEvent]:
    """Convert stale open pull requests into ABANDONED_PR events."""
    events: list[TimelineEvent] = []
    for pr in prs:
        created = _as_datetime(pr.get("created_at"))
        age = (now - created).days
        if age < 30:
            continue
        number = pr.get("number", "?")
        actor = (pr.get("user") or {}).get("login", "unknown")
        events.append(
            _make_event(
                len(events) + 1,
                TimelineEventType.ABANDONED_PR,
                created,
                Severity.WARNING,
                str(actor),
                f"PR #{number} open {age} days: {pr.get('title', '')}",
                f"pr:{number}",
            )
        )
    return events


def _events_from_runs(runs: list[dict], now: datetime) -> list[TimelineEvent]:
    """Convert failed CI workflow runs into CI_FAILURE events."""
    events: list[TimelineEvent] = []
    for run in runs:
        conclusion = run.get("conclusion")
        if conclusion not in {"failure", "timed_out"}:
            continue
        when = _as_datetime(run.get("created_at") or run.get("updated_at"))
        kind = (
            TimelineEventType.DURATION_SPIKE
            if conclusion == "timed_out"
            else TimelineEventType.CI_FAILURE
        )
        events.append(
            _make_event(
                len(events) + 1,
                kind,
                when,
                Severity.CRITICAL,
                "ci-bot",
                f"Workflow run {run.get('id')} {conclusion}",
                f"ci:{run.get('id')}",
            )
        )
    return events


def _directory_size_kb(path: Path) -> int:
    """Return the total size of a directory tree in kilobytes."""
    total = 0
    for file in path.rglob("*"):
        if file.is_file():
            try:
                total += file.stat().st_size
            except OSError:
                continue
    return total // 1024


def _manifest_names(path: Path) -> list[str]:
    """List package manifests anywhere in a clone, to detect monorepos."""
    names = {"package.json", "pyproject.toml", "go.mod", "Cargo.toml"}
    return [item.name for item in path.rglob("*") if item.is_file() and item.name in names]


def _focus_events(events: list[TimelineEvent], limit: int = 50) -> list[TimelineEvent]:
    """Pick the highest-scoring events for the Crew, in chronological order."""
    top = sorted(events, key=lambda item: (-score_event(item), item.id))[:limit]
    return sorted(top, key=lambda item: item.timestamp)


def _source_url(full_name: str, ref: str) -> str:
    """Build a real GitHub URL for a timeline source reference."""
    kind, _, ident = ref.partition(":")
    base = f"https://github.com/{full_name}"
    paths = {"commit": "commit", "issue": "issues", "pr": "pull", "ci": "actions/runs"}
    if kind in paths and ident:
        return f"{base}/{paths[kind]}/{ident}"
    return base


def _build_evidence(events: list[TimelineEvent], full_name: str) -> list[Evidence]:
    """Turn timeline events into citable evidence with real URLs and computed relevance."""
    evidence: list[Evidence] = []
    fetched = datetime.now(UTC)
    for event in events:
        ref = event.source_ref
        if ref.startswith("issue:"):
            source_type = EvidenceSourceType.ISSUE
        elif ref.startswith("pr:"):
            source_type = EvidenceSourceType.PR
        elif ref.startswith("ci:"):
            source_type = EvidenceSourceType.CI_RUN
        else:
            source_type = EvidenceSourceType.COMMIT
        evidence.append(
            Evidence(
                id=f"evd-{event.id}",
                source_type=source_type,
                source_url=_source_url(full_name, ref),
                source_id=ref.split(":", 1)[-1],
                excerpt=event.description,
                relevance_score=round(min(1.0, score_event(event) / 100), 2),
                fetched_at=fetched,
            )
        )
    return evidence


def _fallback_verdict(repo_id: str, note: str, now: datetime) -> Verdict:
    """Build a low-confidence verdict when the inquest engine fails."""
    return Verdict(
        id=f"verdict-{repo_id}",
        repo_id=repo_id,
        cause_of_death="Inquest unavailable",
        confidence=0.0,
        time_of_death=now,
        contributing_factors=["Pipeline error"],
        dissent_note=f"Pipeline note: {note}",
        created_at=now,
    )


def _write_spec(spec: ResurrectionSpec) -> Path | None:
    """Persist the generated resurrection spec as Markdown under the artifacts directory.

    Each repository gets its own folder, so concurrent runs never overwrite each
    other and nothing is written into the application source tree.
    """
    if not is_valid_repo_id(spec.repo_id):
        logger.error("pipeline: refusing to write a spec for unsafe repo id")
        return None
    target = get_settings().artifacts_path / spec.repo_id / "resurrection.md"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            stamp = spec.metadata.generated_at.strftime("%Y%m%dT%H%M%S")
            archive = target.with_name(f"resurrection-{stamp}.md")
            archive.write_bytes(target.read_bytes())
            logger.info("pipeline: archived previous spec to %s", archive)
        target.write_text(SpecWriter().render(spec), encoding="utf-8")
        logger.info("pipeline: wrote resurrection spec to %s", target)
        return target
    except OSError:
        logger.exception("pipeline: failed to write resurrection spec to %s", target)
        return None


def _raise_for_repo_meta(repo_meta: object) -> None:
    """Translate a failed repository-metadata call into a domain error."""
    if not isinstance(repo_meta, BaseException):
        return
    response = getattr(repo_meta, "response", None)
    code = getattr(response, "status_code", None)
    if code == 404:
        raise PrivateRepoError()
    if code in (403, 429):
        headers = getattr(response, "headers", {}) or {}
        reset = str(headers.get("x-ratelimit-reset", "an unknown time"))
        if reset.isdigit():
            reset = datetime.fromtimestamp(int(reset), UTC).isoformat()
        raise RateLimitError(reset)
    logger.warning("pipeline: GitHub metadata request failed: %r", repo_meta)
    raise UpstreamUnavailableError()


async def _fetch_github(settings: Settings, full_name: str) -> tuple[object, object, object, object]:
    """Fetch repository metadata, issues, pull requests and CI runs concurrently."""
    try:
        async with GitHubClient(settings) as github:
            results = await asyncio.gather(
                github.get_repository(full_name),
                github.list_issues(full_name),
                github.list_pull_requests(full_name),
                github.list_workflow_runs(full_name),
                return_exceptions=True,
            )
        return results[0], results[1], results[2], results[3]
    except Exception as exc:  # noqa: BLE001 - reported as an upstream failure by the caller
        logger.exception("pipeline: GitHub client failed")
        return exc, [], [], []


async def _build_case(
    repo_id: str, repo_url: str, job_id: str | None = None, max_commits: int = 500
) -> tuple[DeathCertificate, InquestLog | None, list[TimelineEvent]]:
    """Run the real forensic pipeline and assemble a DeathCertificate.

    Args:
        repo_id: Stable identifier for the case.
        repo_url: GitHub URL or owner/repo reference to analyze.
        job_id: Optional job to report progress to.
        max_commits: Newest commits to analyze.

    Returns:
        Certificate, inquest log (when available), and scored timeline events.

    Raises:
        HTTPException / JataayuError: On invalid input, clone or ingestion failure,
            or insufficient data.
    """
    owner, name = _parse_repo_url(repo_url)
    full_name = f"{owner}/{name}"
    settings = get_settings()
    now = datetime.now(UTC)
    logger.info("pipeline: starting case %s for %s", repo_id, full_name)

    # GitHub first: it exposes private/rate-limited repos and the size before any clone.
    _progress(job_id, JobStage.INGESTING, 0.05, "Fetching GitHub metadata")
    repo_meta, issues, prs, runs = await _fetch_github(settings, full_name)
    _raise_for_repo_meta(repo_meta)
    meta = _unwrap(repo_meta, {})
    issue_list = _empty_if_error(issues)
    pr_list = _empty_if_error(prs)
    run_list = _empty_if_error(runs)
    logger.info(
        "pipeline: GitHub ingestion produced issues=%d prs=%d runs=%d",
        len(issue_list), len(pr_list), len(run_list),
    )
    reported_kb = int(meta.get("size") or 0)
    if reported_kb > settings.max_repo_size_kb:
        raise RepoTooLargeError(reported_kb, settings.max_repo_size_kb)
    failed_sources = [
        label
        for label, value in (("issues", issues), ("pull_requests", prs), ("ci_runs", runs))
        if isinstance(value, BaseException)
    ]

    _progress(job_id, JobStage.CLONING, 0.15, "Cloning repository")
    with tempfile.TemporaryDirectory(prefix="jatayu-clone-", ignore_cleanup_errors=True) as tmp_dir:
        clone_path = Path(tmp_dir) / "repo"
        try:
            await asyncio.to_thread(
                clone_repo, clone_url(owner, name), clone_path, timeout=settings.clone_timeout_seconds
            )
            logger.info("pipeline: cloned %s", full_name)
        except Exception as exc:
            logger.exception("pipeline: clone failed for %s", full_name)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to clone the repository. It may be missing, private, or too slow to clone.",
            ) from exc

        _progress(job_id, JobStage.INGESTING, 0.30, "Ingesting git history")
        try:
            git_events = await asyncio.to_thread(ingest_git_history, clone_path, max_commits=max_commits)
            logger.info("pipeline: git ingestion produced %d events", len(git_events))
        except Exception as exc:
            logger.exception("pipeline: git ingestion failed for %s", full_name)
            raise IngestionFailedError() from exc
        if not git_events:
            logger.warning("pipeline: repository %s has no commit history", full_name)
            raise EmptyRepoError()

        git_head_time = await asyncio.to_thread(last_commit_time, clone_path)
        commit_history = await asyncio.to_thread(commit_times, clone_path, max_commits)
        dep_age = await asyncio.to_thread(dependency_age_days, clone_path)
        repo_size_kb = await asyncio.to_thread(_directory_size_kb, clone_path)
        manifests = await asyncio.to_thread(_manifest_names, clone_path)

    context_notes: list[str] = []
    if not (issue_list or pr_list or run_list):
        context_notes.append(
            "Limited GitHub metadata available — analysis based primarily on commit history."
        )
    if failed_sources:
        context_notes.append(f"GitHub sources unavailable: {', '.join(failed_sources)}.")
    if len(manifests) > 1:
        context_notes.append(f"Monorepo detected with {len(manifests)} sub-projects.")

    collected = [
        *git_events,
        *_events_from_issues(issue_list, now),
        *_events_from_prs(pr_list, now),
        *_events_from_runs(run_list, now),
    ]
    last_commit = git_head_time or max(item.timestamp for item in git_events)
    days_idle = (now - last_commit).days
    activity_status = "RECENTLY_ACTIVE" if days_idle < 30 else "DECEASED"
    status_note = (
        "This repository appears active. JATAYU specializes in forensic analysis of inactive projects."
        if days_idle < 30
        else None
    )

    # Hook 1: post-ingestion builds the Decline Timeline.
    _progress(job_id, JobStage.BUILDING_TIMELINE, 0.50, "Building timeline DAG")
    built = await emit(
        HookEvent.INGESTION_COMPLETED,
        IngestionPayload(run_id=repo_id, events=collected, sources_failed=failed_sources),
    )
    if not built.proceed:
        logger.warning("pipeline: no timeline data for %s (%s)", full_name, built.error)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Insufficient data to build timeline",
        )
    events: list[TimelineEvent] = built.output["events"]

    # Hook 2: post-timeline scores events and detects changepoints.
    _progress(job_id, JobStage.SCORING, 0.60, "Scoring timeline events")
    scoring = await emit(HookEvent.TIMELINE_BUILT, TimelinePayload(run_id=repo_id, events=events))
    if not scoring.proceed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Timeline scoring failed: {scoring.error}",
        )
    scored: list[TimelineEvent] = scoring.output["events"]
    changepoints: list[str] = scoring.output["changepoint_dates"]
    # Time of death: the highest-scored event followed by a sustained, low-activity collapse.
    # Falls back to the strongest activity decline, then the top critical event, then the
    # last commit date (the old behavior), with a note saying which was used.
    activity_shifts = detect_activity_changepoints(commit_history, until=now)
    death = get_time_of_death(
        scored,
        commit_history,
        activity_shifts,
        now=now,
        fallback=git_head_time or max(item.timestamp for item in scored),
    )
    time_of_death = death.timestamp
    scored = tag_phases(scored, time_of_death)
    if death.event is not None:
        # Use the tagged copy so the chosen event carries its phase too.
        tagged = {item.id: item for item in scored}
        death = death.model_copy(update={"event": tagged.get(death.event.id, death.event)})
    phase_summaries = summarize_phases(scored, commit_history, time_of_death)
    if death.note:
        context_notes.append(f"Time of death: {death.note}")
    logger.info(
        "pipeline: timeline nodes=%d health=%.2f changepoints=%s time_of_death=%s method=%s ratio=%.3f",
        built.output["graph_nodes"],
        scoring.output["health_score"],
        changepoints,
        time_of_death.isoformat(),
        death.method,
        death.activity_ratio,
    )
    if changepoints:
        context_notes.append(f"Health trace shifts detected around: {', '.join(changepoints[:3])}.")

    # Hook 3: pre-inquest gate. The Crew only debates a timeline with enough events.
    gate = await emit(
        HookEvent.INQUEST_REQUESTED,
        InquestPayload(run_id=repo_id, events=scored, min_events=settings.inquest_min_events),
    )
    if not gate.proceed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Insufficient evidence for an inquest: {gate.error}",
        )

    focus = _focus_events(scored)
    evidence = _build_evidence(focus, full_name)
    vitals = ProjectVitals(
        name=name,
        url=f"https://github.com/{full_name}",
        last_commit_date=last_commit,
        time_of_death=time_of_death,
        primary_language=str(meta.get("language") or "unknown"),
        repo_size=repo_size_kb,
        stars=int(meta.get("stargazers_count") or 0),
        open_issues=int(meta.get("open_issues_count") or len(issue_list)),
    )
    if vitals.repo_size > 1_000_000:
        status_note = f"{status_note or ''} Large repository — analysis may be incomplete.".strip()
        context_notes.append("Large repository — analysis may be incomplete.")

    config = RepoConfig(
        id=repo_id,
        full_name=full_name,
        url=f"https://github.com/{full_name}",
        default_branch=str(meta.get("default_branch") or "main"),
    )

    steering = load_steering(vitals.primary_language)
    if steering:
        context_notes.append(f"Steering applied: {steering[0]}")

    _progress(job_id, JobStage.INQUEST, 0.70, "Running inquest agents")
    try:
        engine = InquestEngine()
        if isinstance(engine.llm, DeterministicLLMClient):
            context_notes.append(
                "Offline demo mode: the inquest used the deterministic template client, not an LLM. "
                "Set LLM_PROVIDER and the matching API key for real analysis."
            )
        result = await engine.run(
            InquestContext(
                repo_id=repo_id,
                evidence=evidence,
                events=focus,
                vitals=vitals,
                steering=steering[1] if steering else None,
            )
        )
        verdict, claims, log = result.verdict, result.claims, result.log
        logger.info("pipeline: inquest produced %d claims", len(claims))
    except Exception:
        logger.exception("pipeline: inquest failed for %s", repo_id)
        verdict = _fallback_verdict(repo_id, "Inquest engine failed; see server logs.", now)
        claims, log = [], None
    _progress(job_id, JobStage.INQUEST, 0.85, "Inquest complete")
    if context_notes:
        verdict.contributing_factors = [*verdict.contributing_factors, *context_notes]

    _progress(job_id, JobStage.GENERATING_SPEC, 0.90, "Generating resurrection spec")
    # Hook 4: post-inquest checks claim evidence and generates the resurrection spec.
    drafted = await emit(
        HookEvent.INQUEST_COMPLETED,
        VerdictPayload(run_id=repo_id, verdict=verdict, claims=claims, evidence=evidence, config=config),
    )
    for warning in drafted.warnings:
        logger.warning("pipeline: post_inquest: %s", warning)
    if drafted.proceed:
        spec = drafted.output["spec"]
        _write_spec(spec)
        _store_spec(repo_id, spec)
    else:
        logger.error("pipeline: spec generation failed for %s: %s", repo_id, drafted.error)

    # Nothing has been run yet, so health is reported as unmeasured rather than invented.
    before = unmeasured_snapshot(dependency_age=dep_age)
    after = before.model_copy()
    proof = ProofReporter().build(
        repo_id=repo_id,
        before=before,
        after=after,
        deltas=HealthChecker().compare(before, after),
        tasks=[],
        remaining_risks=["Resurrection has not been executed; build and test health are unmeasured."],
        pr_link=None,
    )

    certificate = DeathCertificate(
        id=f"cert-{repo_id}",
        repo_id=repo_id,
        vitals=vitals,
        verdict=verdict,
        claims=claims,
        proof_of_life=proof,
        pulse_data=health_series(scored, dormant_since=last_commit),
        timeline=scored,
        inquest_log=log,
        activity_status=activity_status,
        status_note=status_note,
        time_of_death=time_of_death,
        time_of_death_event=death.event,
        time_of_death_method=death.method,
        time_of_death_confidence=death.confidence,
        activity_before_death=death.activity_before,
        activity_after_death=death.activity_after,
        activity_ratio=death.activity_ratio,
        timeline_phases=phase_summaries,
    )
    _progress(job_id, JobStage.COMPLETE, 1.0, f"Case {certificate.id} ready")
    logger.info("pipeline: case %s complete", certificate.id)
    return certificate, log, scored


async def _execute_job(job_id: str, repo_id: str, repo_url: str, max_commits: int) -> None:
    """Run the pipeline in the background and persist the resulting case."""
    try:
        async with SessionFactory() as session:
            certificate, log, events = await _build_case(
                repo_id, repo_url, job_id=job_id, max_commits=max_commits
            )
            await save_case(session, certificate, log, events)
        update_job_status(job_id, JobStage.COMPLETE, 1.0, f"Case {certificate.id} ready")
    except Exception as exc:
        public = _public_error(exc)
        logger.exception("job %s failed for %s", job_id, repo_id)
        update_job_status(job_id, JobStage.FAILED, 1.0, f"Pipeline failed: {public}", error=public)
    finally:
        release_job_slot()


@router.post(
    "/repos/{repo_id}/autopsy",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobAccepted,
    dependencies=_GUARDS,
)
@router.post(
    "/repos/{repo_id}/inquest",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobAccepted,
    dependencies=_GUARDS,
)
async def start_autopsy(
    repo_id: RepoId,
    background_tasks: BackgroundTasks,
    request: InquestRequest | None = None,
    repo_url: str | None = Query(
        default=None, max_length=300, description="GitHub URL or owner/repo to analyze"
    ),
) -> JobAccepted:
    """Accept an inquest job and run it in the background."""
    target = repo_url or (request.repo if request else repo_id)
    try:
        owner, name = _parse_repo_url(target)  # validate early so bad input returns 400 immediately
    except JataayuError as exc:
        raise _domain_http_error(exc) from exc
    _claim_repo_id(repo_id, f"{owner}/{name}")
    try:
        acquire_job_slot(get_settings().max_concurrent_jobs)
    except JataayuError as exc:
        raise _domain_http_error(exc) from exc
    job = create_job(repo_id)
    background_tasks.add_task(
        _execute_job, job.job_id, repo_id, f"{owner}/{name}", request.max_commits if request else 500
    )
    return JobAccepted(job_id=job.job_id, status="accepted")


@router.get("/repos/{repo_id}/status", response_model=JobStatus)
async def get_repo_status(repo_id: RepoId) -> JobStatus:
    """Return the most recent job status for a repository."""
    job = _latest_job(repo_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No job found for repository")
    return job


@router.get("/jobs/{job_id}", response_model=JobStatus)
async def get_job(job_id: str) -> JobStatus:
    """Return the full status of a single job."""
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


@router.get("/health")
async def service_health() -> dict[str, str]:
    """Report service health."""
    return {"status": "ok"}


@router.post(
    "/inquest",
    response_model=DeathCertificate,
    status_code=status.HTTP_201_CREATED,
    dependencies=_GUARDS,
)
async def run_inquest(
    request: InquestRequest,
    session: AsyncSession = Depends(get_session),
) -> DeathCertificate:
    """Run a complete inquest and persist the resulting death certificate."""
    try:
        full_name = _parse_repo(request.repo)
        repo_id = full_name.replace("/", "-")
        _claim_repo_id(repo_id, full_name)
        acquire_job_slot(get_settings().max_concurrent_jobs)
    except JataayuError as exc:
        raise _domain_http_error(exc) from exc
    try:
        certificate, log, events = await _build_case(
            repo_id, f"https://github.com/{full_name}", max_commits=request.max_commits
        )
    except JataayuError as exc:
        raise _domain_http_error(exc) from exc
    finally:
        release_job_slot()
    await save_case(session, certificate, log, events)
    return certificate


@router.get("/certificates/{case_id}", response_model=DeathCertificate)
async def get_certificate(
    case_id: str,
    session: AsyncSession = Depends(get_session),
) -> DeathCertificate:
    """Retrieve a stored death certificate by case identifier."""
    record = await load_case(session, case_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    return await certificate_from_record(record)


@router.get("/repos/{repo_id}/certificate", response_model=DeathCertificate)
async def get_repo_certificate(
    repo_id: RepoId,
    session: AsyncSession = Depends(get_session),
) -> DeathCertificate:
    """Return the latest death certificate generated for a repository."""
    record = await load_case(session, f"cert-{repo_id}")
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No certificate generated yet")
    return await certificate_from_record(record)


@router.get("/certificates/{case_id}/inquest-log", response_model=InquestLog)
async def get_inquest_log(
    case_id: str,
    session: AsyncSession = Depends(get_session),
) -> InquestLog:
    """Retrieve the audit log for a stored case."""
    record = await load_case(session, case_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    log = await log_from_record(record)
    if log is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inquest log not found")
    return log


@router.get("/certificates/{case_id}/timeline", response_model=list[TimelineEvent])
async def get_timeline(
    case_id: str,
    session: AsyncSession = Depends(get_session),
) -> list[TimelineEvent]:
    """Retrieve the forensic timeline for a stored case."""
    record = await load_case(session, case_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    return await timeline_from_record(record)


@router.get("/repos/{repo_id}/timeline/phases", response_model=list[TimelinePhaseSummary])
async def get_timeline_phases(
    repo_id: RepoId,
    session: AsyncSession = Depends(get_session),
) -> list[TimelinePhaseSummary]:
    """Return healthy, declining and deceased phase summaries for a repository.

    Certificates created before phase classification existed have no summaries. They return
    404 with a hint to re-run the autopsy, rather than numbers computed without commit data.
    """
    record = await load_case(session, f"cert-{repo_id}")
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No certificate generated yet")
    certificate = await certificate_from_record(record)
    if not certificate.timeline_phases:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This certificate predates phase analysis. Run the autopsy again.",
        )
    return certificate.timeline_phases


@router.get("/evidence/{case_id}")
async def get_evidence_graph(
    case_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    """Build and serialize the evidence graph for a stored case.

    Edges link evidence cited by the same claim ("co_cited"). Nothing is linked
    just because it is adjacent in a list.
    """
    record = await load_case(session, case_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
    certificate = await certificate_from_record(record)
    graph = EvidenceGraph()
    unique: dict[str, Evidence] = {}
    for claim in certificate.claims:
        for item in claim.evidence:
            unique.setdefault(item.id, item)
    for item in unique.values():
        graph.add(item)
    seen: set[tuple[str, str]] = set()
    for claim in certificate.claims:
        ids = [item.id for item in claim.evidence]
        for i, source_id in enumerate(ids):
            for target_id in ids[i + 1 :]:
                if source_id == target_id or (source_id, target_id) in seen:
                    continue
                seen.add((source_id, target_id))
                weight = min(unique[source_id].relevance_score, unique[target_id].relevance_score)
                graph.link(source_id, target_id, "co_cited", weight)
    return graph.to_dict()


def _validate_spec(spec: ResurrectionSpec, repo_path: Path) -> list[str]:
    """Check a spec for structural errors, dependency cycles and out-of-scope file paths."""
    return validate_spec(spec, repo_path)


def _fail_resurrection_job(job_id: str, message: str, details: str = "") -> None:
    """Mark a resurrection job failed. Details go to the server log, not the client."""
    if details:
        logger.error("resurrection job %s failed: %s\n%s", job_id, message, details[-4000:])
    update_job_status(job_id, JobStage.FAILED, 1.0, message, error=message)


def _sandbox_failure_message(exc: SandboxError) -> str:
    """A fixed, client-safe sentence for a sandbox failure. The raw text goes to the log only.

    Docker's error text can contain host paths and container output, which must not reach
    clients (see .kiro/steering/backend-security.md).
    """
    text = str(exc).lower()
    if "timeout" in text:
        return f"The sandbox timed out after {get_settings().sandbox_timeout_seconds}s."
    if "cli is not available" in text:
        return "The sandbox could not run: the docker command is not installed on the server."
    # Checked before "not running": Docker prefixes many errors with "Error response from daemon".
    if "access is denied" in text or "permission denied" in text:
        return "The sandbox could not run: Docker was denied access to the work files on the server."
    if any(
        marker in text
        for marker in ("failed to connect", "cannot connect", "is the docker daemon running", "daemon is not running")
    ):
        return "The sandbox could not run: Docker is not running on the server."
    if "unable to find image" in text or "pull access denied" in text:
        return "The sandbox could not run: the sandbox image is not available on the server."
    if "copy the repository" in text or "create a volume" in text:
        return "The sandbox could not run: the repository could not be copied into the sandbox."
    if "disabled" in text:
        return "The sandbox is disabled on this deployment."
    return "The sandbox could not run. See the server log for details."


def _summaries(phases: list[PhaseResult], label: str) -> list[SandboxRunSummary]:
    """Convert phase results into client-safe summaries (no raw output, no host paths)."""
    return [
        SandboxRunSummary(
            command=list(item.command),
            exit_code=item.result.exit_code,
            duration=item.result.duration,
            phase=f"{label}:{item.phase}",
        )
        for item in phases
    ]


async def _execute_resurrection_job(
    job_id: str, repo_id: str, spec: ResurrectionSpec
) -> None:
    """Measure the repository in the sandbox, run automatable tasks, and persist a proof of life."""
    settings = get_settings()
    sandbox: DockerSandbox | None = None
    try:
        _progress(job_id, JobStage.PREPARING, 0.05, "Preparing resurrection")
        use_process_sandbox = not settings.sandbox_enabled and settings.host_sandbox_enabled
        if not settings.sandbox_enabled and not use_process_sandbox:
            # Hosted deployments have no Docker daemon. Report an honest,
            # unmeasured proof of life rather than a hard failure.
            from src.defibrillator.health import unmeasured_snapshot

            snapshot = unmeasured_snapshot()
            proof = ProofReporter().build(
                repo_id=repo_id,
                before=snapshot,
                after=snapshot.model_copy(),
                deltas=HealthChecker().compare(snapshot, snapshot),
                tasks=[],
                remaining_risks=[
                    "Sandbox is disabled on this deployment; no build was executed.",
                    "Enable JATAYU_HOST_SANDBOX_ENABLED for process-level measurement.",
                ],
                pr_link=None,
            )
            with _STORE_LOCK:
                _RESURRECTIONS[repo_id] = ResurrectionResult(
                    spec_id=spec.id, sandbox_result=[], proof_of_life=proof
                )
            update_job_status(
                job_id,
                JobStage.PARTIAL_SUCCESS,
                1.0,
                "Sandbox unavailable on this deployment — proof of life not measured.",
            )
            return

        async with SessionFactory() as session:
            record = await load_case(session, f"cert-{repo_id}")
            case = await certificate_from_record(record) if record is not None else None
        if case is None:
            _fail_resurrection_job(job_id, "No case found for this repository. Run an autopsy first.")
            return
        try:
            owner, name = parse_github_repo(case.vitals.url)
        except JataayuError:
            _fail_resurrection_job(job_id, "The stored case has an invalid repository URL.")
            return

        with tempfile.TemporaryDirectory(prefix="jatayu-resurrect-", ignore_cleanup_errors=True) as tmp_dir:
            source = Path(tmp_dir) / "repo"
            try:
                await asyncio.to_thread(
                    clone_repo, clone_url(owner, name), source, timeout=settings.clone_timeout_seconds
                )
            except Exception as exc:
                _fail_resurrection_job(job_id, "Failed to clone the repository.", repr(exc))
                return

            # Hook 5: pre-defibrillator gate. The sandbox never starts on an invalid or cyclic spec.
            gate = await emit(
                HookEvent.DEFIBRILLATOR_REQUESTED,
                DefibRequest(run_id=repo_id, spec=spec, repo_path=source, validator=_validate_spec),
            )
            if not gate.proceed:
                problems = gate.output.get("problems") or [gate.error or "unknown error"]
                _fail_resurrection_job(job_id, f"Spec validation failed: {'; '.join(problems)}")
                return

            plan = detect_build_system(source)
            if plan is None:
                _fail_resurrection_job(
                    job_id,
                    "Unsupported project: only Node.js (with a test script) and Python projects "
                    "can be verified.",
                )
                return
            dep_age = await asyncio.to_thread(dependency_age_days, source)
            workdir = await asyncio.to_thread(prepare_workdir, source, Path(tmp_dir) / "work")

            _progress(job_id, JobStage.RUNNING_SANDBOX, 0.20, "Measuring baseline in the sandbox")
            sandbox = ProcessSandbox() if use_process_sandbox else DockerSandbox()
            checker = HealthChecker(sandbox)
            before, baseline_phases = await checker.measure_plan(plan, workdir, dep_age)

            _progress(job_id, JobStage.RUNNING_SANDBOX, 0.50, "Running resurrection tasks")
            image = (
                settings.sandbox_image
                or (settings.sandbox_image_node if plan.system == "node" else settings.sandbox_image_python)
            )
            executed, task_phases = await run_tasks(spec.tasks, plan, sandbox, workdir, image)

            _progress(job_id, JobStage.CHECKING_HEALTH, 0.75, "Checking post-resurrection health")
            if task_phases:
                after, after_phases = await checker.measure_plan(plan, workdir, dep_age)
            else:
                after, after_phases = before.model_copy(), []

        _progress(job_id, JobStage.GENERATING_REPORT, 0.85, "Generating proof of life")
        remaining: list[str] = [f"Task {t.task_id} skipped: {t.detail}" for t in executed if t.status == "skipped"]
        if use_process_sandbox:
            remaining.insert(0, "Measured with a process-level sandbox on the host; no Docker container isolation.")
        remaining += [f"Task {t.task_id} failed: {t.detail}" for t in executed if t.status == "failed"]
        if after.build_status.value != "pass":
            remaining.append(f"Build is {after.build_status.value} with {after.failed_tests} failing tests")
        if case.verdict.cause_of_death:
            remaining.append(f"Inquest verdict: {case.verdict.cause_of_death}")
        proof = ProofReporter().build(
            repo_id=repo_id,
            before=before,
            after=after,
            deltas=checker.compare(before, after),
            tasks=executed,
            remaining_risks=remaining,
            pr_link=None,
        )

        case.proof_of_life = proof
        async with SessionFactory() as session:
            record = await load_case(session, f"cert-{repo_id}")
            if record is not None:
                await save_case(
                    session, case, await log_from_record(record), await timeline_from_record(record)
                )

        # Hook 6: post-defibrillator writes the Death Certificate and proof-of-life reports.
        # A reporting failure never changes the measured sandbox outcome.
        reported = await emit(
            HookEvent.DEFIBRILLATOR_COMPLETED,
            DefibResult(
                run_id=repo_id, proof=proof, artifacts_dir=settings.artifacts_path, certificate=case
            ),
        )
        for warning in reported.warnings:
            logger.warning("pipeline: post_defibrillator: %s", warning)

        summaries = (
            _summaries(baseline_phases, "baseline")
            + _summaries(task_phases, "task")
            + _summaries(after_phases, "verify")
        )
        with _STORE_LOCK:
            _RESURRECTIONS[repo_id] = ResurrectionResult(
                spec_id=spec.id, sandbox_result=summaries, proof_of_life=proof
            )

        verdict = proof.resurrection_verdict
        if verdict == "PULSE RESTORED":
            stage, message = JobStage.COMPLETE, "Resurrection verified: the build now passes."
        elif verdict == "ALREADY PASSING":
            stage = JobStage.COMPLETE
            message = (
                f"Measured in the sandbox: the build and {before.total_tests} tests already passed "
                "before any change."
            )
        else:
            stage, message = JobStage.PARTIAL_SUCCESS, "Resurrection completed with remaining risks."
        update_job_status(job_id, stage, 1.0, message)
    except SandboxError as exc:
        _fail_resurrection_job(job_id, _sandbox_failure_message(exc), f"{type(exc).__name__}: {exc}")
    except Exception as exc:
        logger.exception("resurrection job %s crashed", job_id)
        _fail_resurrection_job(job_id, f"Resurrection failed: {_public_error(exc)}")
    finally:
        if sandbox is not None:
            await sandbox.cleanup()
        release_job_slot()


@router.post(
    "/repos/{repo_id}/resurrect",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobAccepted,
    dependencies=_GUARDS,
)
async def start_resurrection(
    repo_id: RepoId,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    request: ResurrectRequest | None = None,
) -> JobAccepted:
    """Accept a resurrection job and run the Defibrillator in the background."""
    if request is not None and request.spec_id:
        spec = _get_spec(request.spec_id, repo_id)
    else:
        spec = _latest_spec(repo_id)
    if spec is None:
        # The spec store is in memory and is lost on restart. Rebuild a spec
        # from the persisted certificate so resurrection survives restarts.
        record = await load_case(session, f"cert-{repo_id}")
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No certificate found for repository; run an autopsy first",
            )
        case = await certificate_from_record(record)
        owner, name = _parse_repo_url(case.vitals.url)
        artifacts: dict[str, Evidence] = {}
        for claim in case.claims:
            for item in claim.evidence:
                artifacts.setdefault(item.id, item)
        config = RepoConfig(
            id=repo_id,
            full_name=f"{owner}/{name}",
            url=case.vitals.url,
            default_branch="main",
        )
        spec = SpecWriter().write(case.verdict, list(artifacts.values()), config)
        _write_spec(spec)
        _store_spec(repo_id, spec)
    try:
        acquire_job_slot(get_settings().max_concurrent_jobs)
    except JataayuError as exc:
        raise _domain_http_error(exc) from exc
    job = create_job(repo_id)
    background_tasks.add_task(_execute_resurrection_job, job.job_id, repo_id, spec)
    return JobAccepted(job_id=job.job_id, status="accepted")


@router.get("/repos/{repo_id}/resurrect", response_model=ResurrectionResult)
async def get_resurrection(repo_id: RepoId) -> ResurrectionResult:
    """Return the latest sandbox summary and proof of life for a repository."""
    with _STORE_LOCK:
        record = _RESURRECTIONS.get(repo_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No resurrection result found for repository",
        )
    return record
