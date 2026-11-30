"""JATAYU forensic pipeline hooks.

These are JATAYU pipeline events, not native Kiro IDE triggers. The API layer calls
``emit(event, payload)``, and ``emit`` runs the handler registered for that event
in ``HOOKS`` with a timeout and retries.

Status semantics (``HookStatus``):
    OK        proceed.
    DEGRADED  proceed; warnings are recorded in ``HookResult.warnings``.
    BLOCKED   a gate rejected the input. No retry. The pipeline stops.
    FAILED    unexpected error or retries exhausted. The pipeline stops.

Hook summary:
    1. post_ingestion        ingestion.completed       build Decline Timeline
    2. post_timeline         timeline.built            score events + changepoint detection
    3. pre_inquest           inquest.requested         gate: timeline has >= N events
    4. post_inquest          inquest.completed         verdict -> resurrection spec
    5. pre_defibrillator     defibrillator.requested   gate: spec tasks valid and acyclic
    6. post_defibrillator    defibrillator.completed   Death Certificate + proof-of-life reports
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from src.specs.writer import SpecWriter
from src.timeline.builder import build_dag
from src.timeline.changepoint import detect_changepoints, health_series
from src.timeline.scorer import repository_health_score, score_events
from src.types import (
    BuildStatus,
    Claim,
    DeathCertificate,
    Evidence,
    ExecutedTask,
    ProofOfLife,
    RepoConfig,
    ResurrectionSpec,
    Task,
    TimelineEvent,
    Verdict,
)

logger = logging.getLogger("jatayu.hooks")

# ---------------------------------------------------------------------------
# Shared types
# ---------------------------------------------------------------------------


class HookEvent(str, Enum):
    """Pipeline events that trigger a hook."""

    INGESTION_COMPLETED = "ingestion.completed"
    TIMELINE_BUILT = "timeline.built"
    INQUEST_REQUESTED = "inquest.requested"
    INQUEST_COMPLETED = "inquest.completed"
    DEFIBRILLATOR_REQUESTED = "defibrillator.requested"
    DEFIBRILLATOR_COMPLETED = "defibrillator.completed"


class HookStatus(str, Enum):
    """Outcome of a hook run."""

    OK = "ok"
    DEGRADED = "degraded"
    BLOCKED = "blocked"
    FAILED = "failed"


class HookError(Exception):
    """Raised by a hook. ``retryable=True`` makes ``run_hook`` retry with backoff."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        """Store the message and the retry flag."""
        super().__init__(message)
        self.retryable = retryable


@dataclass
class HookResult:
    """Result returned by every hook."""

    hook: str
    status: HookStatus
    output: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def proceed(self) -> bool:
        """Return True when the pipeline may continue."""
        return self.status in (HookStatus.OK, HookStatus.DEGRADED)


@dataclass(frozen=True)
class IngestionPayload:
    """Raw events from git, GitHub and CI ingestion."""

    run_id: str
    events: list[TimelineEvent]
    sources_failed: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class TimelinePayload:
    """Deduplicated, time-ordered events awaiting scoring."""

    run_id: str
    events: list[TimelineEvent]


@dataclass(frozen=True)
class InquestPayload:
    """Scored events about to be handed to the Crew."""

    run_id: str
    events: list[TimelineEvent]
    min_events: int = 10


@dataclass(frozen=True)
class VerdictPayload:
    """Crew output plus the context needed to write the spec."""

    run_id: str
    verdict: Verdict
    claims: list[Claim]
    evidence: list[Evidence]
    config: RepoConfig


SpecValidator = Callable[[ResurrectionSpec, Path], list[str]]


@dataclass(frozen=True)
class DefibRequest:
    """Spec about to be executed in the sandbox."""

    run_id: str
    spec: ResurrectionSpec
    repo_path: Path
    validator: SpecValidator | None = None


@dataclass(frozen=True)
class DefibResult:
    """Measured sandbox outcome."""

    run_id: str
    proof: ProofOfLife
    artifacts_dir: Path
    certificate: DeathCertificate | None = None


Handler = Callable[[Any], Awaitable[HookResult]]

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def find_cycle(graph: dict[str, list[str]]) -> list[str] | None:
    """Return one dependency cycle as ``[a, b, ..., a]``, or None. Unknown nodes are ignored."""
    white, gray, black = 0, 1, 2
    color = {node: white for node in graph}

    def visit(node: str, stack: list[str]) -> list[str] | None:
        color[node] = gray
        stack.append(node)
        for dep in graph[node]:
            if dep not in color:
                continue
            if color[dep] == gray:
                return [*stack[stack.index(dep) :], dep]
            if color[dep] == white:
                found = visit(dep, stack)
                if found:
                    return found
        stack.pop()
        color[node] = black
        return None

    for node in graph:
        if color[node] == white:
            found = visit(node, [])
            if found:
                return found
    return None


def validate_tasks(tasks: list[Task]) -> list[str]:
    """Return human-readable problems with a task graph. An empty list means valid."""
    problems: list[str] = []
    if not tasks:
        return ["spec has no tasks"]
    ids = [task.id for task in tasks]
    for dup in sorted({item for item in ids if ids.count(item) > 1}):
        problems.append(f"duplicate task id: {dup}")
    known = set(ids)
    for task in tasks:
        if not task.description.strip():
            problems.append(f"{task.id}: empty description")
        if not task.rollback_command.strip():
            problems.append(f"{task.id}: missing rollback_command")
        for dep in task.dependencies:
            if dep == task.id:
                problems.append(f"{task.id}: depends on itself")
            elif dep not in known:
                problems.append(f"task {task.id} depends on unknown task {dep}")
    cycle = find_cycle({task.id: list(task.dependencies) for task in tasks})
    if cycle:
        problems.append("dependency cycle: " + " -> ".join(cycle))
    return problems


def validate_spec(spec: ResurrectionSpec, repo_path: Path) -> list[str]:
    """Check a spec's task graph, file scope, acceptance criteria and working directory."""
    errors = validate_tasks(spec.tasks)
    for task in spec.tasks:
        for raw_path in task.files_affected:
            path = Path(raw_path)
            if path.is_absolute() or ".." in path.parts:
                errors.append(f"task {task.id} targets out-of-scope path {raw_path}")
    if not spec.acceptance_criteria:
        errors.append("spec declares no acceptance criteria")
    if not repo_path.exists():
        errors.append("working directory is unavailable")
    return errors


def topological_levels(tasks: list[Task]) -> list[list[str]]:
    """Group task ids into levels. Tasks in one level can run in parallel."""
    remaining = {task.id: set(task.dependencies) & {t.id for t in tasks} for task in tasks}
    levels: list[list[str]] = []
    while remaining:
        ready = sorted(item for item, deps in remaining.items() if not deps)
        if not ready:
            raise ValueError("cycle detected")
        levels.append(ready)
        for item in ready:
            del remaining[item]
        for deps in remaining.values():
            deps.difference_update(ready)
    return levels


def _md_cell(text: str) -> str:
    """Escape a value for use inside a Markdown table cell."""
    return text.replace("|", "\\|").replace("\n", " ").strip()


# ---------------------------------------------------------------------------
# HOOK 1: post-ingestion
# ---------------------------------------------------------------------------


async def post_ingestion(payload: IngestionPayload) -> HookResult:
    """Build the Decline Timeline from ingested git/GitHub/CI events.

    Trigger:
        ``HookEvent.INGESTION_COMPLETED``, emitted after every source finished or failed.

    Inputs:
        payload.run_id: str                     pipeline run id (repo id)
        payload.events: list[TimelineEvent]     events from all sources, any order
        payload.sources_failed: list[str]       sources that raised

    Output:
        ``{"events": list[TimelineEvent], "event_count": int, "duplicates": int,
        "graph_nodes": int}``. Events are deduplicated by ``source_ref`` and sorted by time.

    Errors:
        Zero usable events: HookError (not retryable) -> FAILED.
        Any failed source: DEGRADED with one warning per source.
    """
    unique: dict[str, TimelineEvent] = {}
    for event in payload.events:
        unique.setdefault(event.source_ref, event)
    ordered = sorted(unique.values(), key=lambda item: item.timestamp)
    if not ordered:
        raise HookError("no usable events after normalization")
    graph = build_dag(ordered)
    warnings = [f"ingestion source failed: {name}" for name in payload.sources_failed]
    return HookResult(
        hook="post_ingestion",
        status=HookStatus.DEGRADED if warnings else HookStatus.OK,
        output={
            "events": ordered,
            "event_count": len(ordered),
            "duplicates": len(payload.events) - len(ordered),
            "graph_nodes": len(graph),
        },
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# HOOK 2: post-timeline
# ---------------------------------------------------------------------------


async def post_timeline(payload: TimelinePayload) -> HookResult:
    """Score events and run changepoint detection on the health series.

    Trigger:
        ``HookEvent.TIMELINE_BUILT``, emitted after post_ingestion returns OK or DEGRADED.

    Inputs:
        payload.run_id: str
        payload.events: list[TimelineEvent]

    Output:
        ``{"events": list[TimelineEvent], "health_score": float,
        "changepoint_dates": list[str]}``. Event severities are reclassified by score.

    Errors:
        Empty timeline: HookError (not retryable) -> FAILED.
        Changepoint detection raises: no changepoints, DEGRADED. Scoring still applies.
    """
    if not payload.events:
        raise HookError("timeline is empty")
    scored = score_events(payload.events)
    warnings: list[str] = []
    changepoint_dates: list[str] = []
    try:
        series = health_series(scored)
        indices = detect_changepoints([sample.health_score for sample in series])
        changepoint_dates = [series[index].date for index in indices]
    except Exception as exc:  # noqa: BLE001 - detection must never block the pipeline
        logger.exception("changepoint detection failed")
        warnings.append(f"changepoint detection failed ({exc!r}); scored by event type only")
    return HookResult(
        hook="post_timeline",
        status=HookStatus.DEGRADED if warnings else HookStatus.OK,
        output={
            "events": scored,
            "health_score": repository_health_score(scored),
            "changepoint_dates": changepoint_dates,
        },
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# HOOK 3: pre-inquest
# ---------------------------------------------------------------------------


async def pre_inquest(payload: InquestPayload) -> HookResult:
    """Gate: the Crew may debate only if the timeline has at least ``min_events`` events.

    Trigger:
        ``HookEvent.INQUEST_REQUESTED``, emitted immediately before the Crew debate.
        If the result is BLOCKED or FAILED, the Crew must not start.

    Inputs:
        payload.run_id: str
        payload.events: list[TimelineEvent]
        payload.min_events: int   default 10

    Output:
        ``{"event_count": int, "allowed_event_ids": list[str]}``.

    Errors:
        Fewer than ``min_events``: BLOCKED (no retry).
    """
    count = len(payload.events)
    if count < payload.min_events:
        detail = f"timeline has {count} event(s), need at least {payload.min_events}"
        return HookResult(
            hook="pre_inquest",
            status=HookStatus.BLOCKED,
            output={"event_count": count},
            error=detail,
        )
    return HookResult(
        hook="pre_inquest",
        status=HookStatus.OK,
        output={"event_count": count, "allowed_event_ids": [item.id for item in payload.events]},
    )


# ---------------------------------------------------------------------------
# HOOK 4: post-inquest
# ---------------------------------------------------------------------------


async def post_inquest(payload: VerdictPayload) -> HookResult:
    """Check claim evidence, then generate and validate the resurrection spec.

    Trigger:
        ``HookEvent.INQUEST_COMPLETED``, emitted after the Crew returns its verdict.

    Inputs:
        payload.run_id: str
        payload.verdict: Verdict
        payload.claims: list[Claim]
        payload.evidence: list[Evidence]   the only evidence the Crew was given
        payload.config: RepoConfig

    Output:
        ``{"spec": ResurrectionSpec, "task_count": int, "high_risk_tasks": list[str]}``.

    Errors:
        A claim with no evidence, or evidence the Crew was never given: DEGRADED warning.
        Generated spec fails ``validate_tasks``: HookError (not retryable) -> FAILED.
    """
    warnings: list[str] = []
    known = {item.id for item in payload.evidence}
    for claim in payload.claims:
        if not claim.evidence:
            warnings.append(f"claim {claim.id} has no evidence")
            continue
        unknown = sorted({item.id for item in claim.evidence} - known)
        if unknown:
            warnings.append(f"claim {claim.id} cites evidence outside the timeline: {unknown[:3]}")

    spec = SpecWriter().write(payload.verdict, payload.evidence, payload.config)
    problems = validate_tasks(spec.tasks)
    if problems:
        raise HookError("generated spec invalid: " + "; ".join(problems))
    return HookResult(
        hook="post_inquest",
        status=HookStatus.DEGRADED if warnings else HookStatus.OK,
        output={
            "spec": spec,
            "task_count": len(spec.tasks),
            "high_risk_tasks": [task.id for task in spec.tasks if task.risk.value == "high"],
        },
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# HOOK 5: pre-defibrillator
# ---------------------------------------------------------------------------


async def pre_defibrillator(payload: DefibRequest) -> HookResult:
    """Gate: the spec's task graph must be valid and acyclic before the sandbox runs.

    Trigger:
        ``HookEvent.DEFIBRILLATOR_REQUESTED``, emitted immediately before the sandbox run.
        If the result is BLOCKED or FAILED, the sandbox must not start.

    Inputs:
        payload.run_id: str
        payload.spec: ResurrectionSpec
        payload.repo_path: Path
        payload.validator: optional ``(spec, repo_path) -> list[str]``; default ``validate_spec``

    Output:
        ``{"task_count": int, "execution_order": list[list[str]]}``. Tasks in one level
        have no dependencies on each other and can run in parallel.

    Errors:
        Any problem (cycle, unknown dependency, out-of-scope path, ...): BLOCKED (no retry),
        full list in ``output["problems"]``. A cycle is reported as ``T-002 -> T-005 -> T-002``.
    """
    validator = payload.validator or validate_spec
    problems = validator(payload.spec, payload.repo_path)
    if problems:
        return HookResult(
            hook="pre_defibrillator",
            status=HookStatus.BLOCKED,
            output={"problems": problems},
            error="; ".join(problems),
        )
    return HookResult(
        hook="pre_defibrillator",
        status=HookStatus.OK,
        output={
            "task_count": len(payload.spec.tasks),
            "execution_order": topological_levels(payload.spec.tasks),
        },
    )


# ---------------------------------------------------------------------------
# HOOK 6: post-defibrillator
# ---------------------------------------------------------------------------


def resurrection_outcome(proof: ProofOfLife) -> str:
    """Return resurrected, partially_resurrected or deceased from measured results only."""
    tasks: list[ExecutedTask] = proof.tasks_executed
    succeeded = sum(1 for task in tasks if task.status == "success")
    healthy = (
        proof.after.measured
        and proof.after.build_status == BuildStatus.PASS
        and proof.after.total_tests > 0
        and proof.after.failed_tests == 0
    )
    if healthy and tasks and succeeded == len(tasks):
        return "resurrected"
    if healthy or succeeded > 0:
        return "partially_resurrected"
    return "deceased"


def render_proof_of_life(proof: ProofOfLife, outcome: str) -> str:
    """Render the proof-of-life report as Markdown."""
    before, after = proof.before, proof.after
    succeeded = sum(1 for task in proof.tasks_executed if task.status == "success")
    lines = [
        f"# Proof of Life: {proof.repo_id}",
        "",
        f"- **Outcome:** {outcome}",
        f"- **Verdict:** {proof.resurrection_verdict}",
        f"- **Tasks succeeded:** {succeeded}/{len(proof.tasks_executed)}",
        f"- **Summary:** {_md_cell(proof.executive_summary)}",
        "",
        "## Health",
        "",
        "| | Build | Total | Passed | Failed | Skipped | Dependency age (days) | CVEs |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, snap in (("Before", before), ("After", after)):
        lines.append(
            f"| {label} | {snap.build_status.value} | {snap.total_tests} | {snap.passed_tests} "
            f"| {snap.failed_tests} | {snap.skipped_tests} | {snap.dependency_age} | {snap.cve_count} |"
        )
    if proof.delta_summary:
        lines += ["", "## Deltas", ""]
        lines += [f"- **{key}:** {_md_cell(value)}" for key, value in proof.delta_summary.items()]
    if proof.remaining_risks:
        lines += ["", "## Remaining risks", ""]
        lines += [f"- {_md_cell(risk)}" for risk in proof.remaining_risks]
    if proof.pr_link:
        lines += ["", f"Pull request: {proof.pr_link}"]
    return "\n".join([*lines, ""])


def render_death_certificate(certificate: DeathCertificate, outcome: str) -> str:
    """Render the Death Certificate as Markdown."""
    verdict = certificate.verdict
    top = sorted(certificate.timeline, key=lambda item: item.timestamp)[-5:]
    lines = [
        f"# Death Certificate: {certificate.vitals.name}",
        "",
        f"- **Outcome of resuscitation:** {outcome}",
        f"- **Cause of death:** {verdict.cause_of_death}",
        f"- **Crew confidence:** {verdict.confidence:.0f}/100",
        f"- **Time of death:** {verdict.time_of_death.isoformat()}",
        f"- **Last commit:** {certificate.vitals.last_commit_date.isoformat()}",
    ]
    if verdict.contributing_factors:
        lines += ["", "## Contributing factors", ""]
        lines += [f"- {_md_cell(item)}" for item in verdict.contributing_factors]
    if certificate.claims:
        lines += ["", "## Claims and evidence", ""]
        for claim in certificate.claims:
            refs = ", ".join(item.id for item in claim.evidence) or "none"
            lines.append(f"- {_md_cell(claim.text)} ({claim.confidence:.0f}%, evidence: {refs})")
    if top:
        lines += ["", "## Most recent events", "", "| Event | Time | Type | Severity |", "|---|---|---|---|"]
        lines += [
            f"| {event.id} | {event.timestamp.isoformat()} | {event.type.value} | {event.severity.value} |"
            for event in top
        ]
    if verdict.dissent_note:
        lines += ["", "## Dissent", "", _md_cell(verdict.dissent_note)]
    return "\n".join([*lines, ""])


async def post_defibrillator(payload: DefibResult) -> HookResult:
    """Write the Death Certificate and, if alive, the proof-of-life report.

    Trigger:
        ``HookEvent.DEFIBRILLATOR_COMPLETED``, emitted after the sandbox run whether it
        succeeded or not.

    Inputs:
        payload.run_id: str
        payload.proof: ProofOfLife           measured before/after results
        payload.artifacts_dir: Path          base directory for reports
        payload.certificate: DeathCertificate | None

    Output:
        ``{"outcome": str, "artifacts": dict[str, str]}``. ``death_certificate.md`` is written
        when a certificate is supplied. ``proof_of_life.md`` is written unless outcome is
        ``deceased``. Outcome comes from measured results only.

    Errors:
        One artifact fails: the other is still written, DEGRADED.
        All artifacts fail: HookError (retryable) -> FAILED after retries.
    """
    outcome = resurrection_outcome(payload.proof)
    base = payload.artifacts_dir.resolve()
    target = (base / payload.run_id).resolve()
    if base not in target.parents:
        raise HookError("run id resolves outside the artifacts directory")
    artifacts: dict[str, str] = {}
    warnings: list[str] = []

    def write(name: str, content: str) -> None:
        try:
            target.mkdir(parents=True, exist_ok=True)
            path = target / name
            path.write_text(content, encoding="utf-8")
            artifacts[name] = str(path)
        except OSError as exc:
            logger.exception("artifact %s failed", name)
            warnings.append(f"{name} failed: {exc!r}")

    if payload.certificate is not None:
        write("death_certificate.md", render_death_certificate(payload.certificate, outcome))
    else:
        warnings.append("no certificate supplied; death_certificate.md skipped")
    if outcome != "deceased":
        write("proof_of_life.md", render_proof_of_life(payload.proof, outcome))

    if not artifacts and outcome != "deceased":
        raise HookError("no artifact could be written: " + "; ".join(warnings), retryable=True)
    return HookResult(
        hook="post_defibrillator",
        status=HookStatus.DEGRADED if warnings else HookStatus.OK,
        output={"outcome": outcome, "artifacts": artifacts},
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Registry and dispatcher
# ---------------------------------------------------------------------------

HOOKS: dict[HookEvent, tuple[str, Handler]] = {
    HookEvent.INGESTION_COMPLETED: ("post_ingestion", post_ingestion),
    HookEvent.TIMELINE_BUILT: ("post_timeline", post_timeline),
    HookEvent.INQUEST_REQUESTED: ("pre_inquest", pre_inquest),
    HookEvent.INQUEST_COMPLETED: ("post_inquest", post_inquest),
    HookEvent.DEFIBRILLATOR_REQUESTED: ("pre_defibrillator", pre_defibrillator),
    HookEvent.DEFIBRILLATOR_COMPLETED: ("post_defibrillator", post_defibrillator),
}


async def run_hook(
    name: str,
    handler: Handler,
    payload: Any,
    *,
    retries: int = 2,
    timeout_s: float = 300.0,
    base_delay_s: float = 1.0,
) -> HookResult:
    """Run one handler with a timeout and exponential-backoff retries.

    Retries apply to timeouts and ``HookError(retryable=True)``. Anything else becomes a
    FAILED result. This function never raises, so the caller always gets a ``HookResult``.
    """
    attempt = 0
    while True:
        try:
            result = await asyncio.wait_for(handler(payload), timeout=timeout_s)
            logger.info("hook %s -> %s", name, result.status.value)
            return result
        except (HookError, TimeoutError) as exc:
            retryable = isinstance(exc, TimeoutError) or exc.retryable
            message = str(exc) or type(exc).__name__
            if retryable and attempt < retries:
                delay = base_delay_s * 2**attempt
                logger.warning("hook %s attempt %d failed (%s); retrying in %.1fs", name, attempt + 1, message, delay)
                await asyncio.sleep(delay)
                attempt += 1
                continue
        except Exception as exc:  # noqa: BLE001 - unexpected bug; do not retry
            logger.exception("hook %s crashed", name)
            message = f"unexpected error: {exc!r}"
        logger.error("hook %s failed: %s", name, message)
        return HookResult(hook=name, status=HookStatus.FAILED, error=message)


async def emit(event: HookEvent, payload: Any, **kwargs: Any) -> HookResult:
    """Run the hook registered for ``event``."""
    name, handler = HOOKS[event]
    return await run_hook(name, handler, payload, **kwargs)
