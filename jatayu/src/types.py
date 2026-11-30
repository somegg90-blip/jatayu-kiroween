"""Pydantic v2 models for JATAYU.

Every model uses camelCase aliases so serialized responses match the web
client contract. Construct models with snake_case names (populate_by_name).
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class JataayuModel(BaseModel):
    """Shared base configuration for all JATAYU models."""

    model_config = ConfigDict(populate_by_name=True, ser_json_timedelta="iso8601")


class TimelineEventType(str, Enum):
    """Analyzer-defined classifications of forensic timeline events."""

    CORE_FILE_DELETED = "CORE_FILE_DELETED"
    LARGE_DELETION = "LARGE_DELETION"
    AUTHOR_CHURN = "AUTHOR_CHURN"
    REVERT_CHAIN = "REVERT_CHAIN"
    MERGE_CONFLICT = "MERGE_CONFLICT"
    COMMIT_FREQUENCY_DROP = "COMMIT_FREQUENCY_DROP"
    STALLED_ISSUE = "STALLED_ISSUE"
    ABANDONED_PR = "ABANDONED_PR"
    CRITICAL_BUG = "CRITICAL_BUG"
    HELP_WANTED_ROT = "HELP_WANTED_ROT"
    DUPLICATE_CLUSTER = "DUPLICATE_CLUSTER"
    HIGH_COMMENT_VOLUME = "HIGH_COMMENT_VOLUME"
    CI_FAILURE = "CI_FAILURE"
    FLAKY_TEST = "FLAKY_TEST"
    BUILD_BREAK = "BUILD_BREAK"
    TEST_REGRESSION = "TEST_REGRESSION"
    ENVIRONMENT_DRIFT = "ENVIRONMENT_DRIFT"
    DURATION_SPIKE = "DURATION_SPIKE"
    COMMIT_FREQUENCY_CHANGE = "COMMIT_FREQUENCY_CHANGE"


class TimelinePhase(str, Enum):
    """Life-cycle phase of a repository at the time an event happened."""

    HEALTHY = "healthy"
    DECLINING = "declining"
    DECEASED = "deceased"


class Severity(str, Enum):
    """Severity of a timeline event."""

    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


class EvidenceSourceType(str, Enum):
    """System from which an evidence artifact was retrieved."""

    COMMIT = "commit"
    ISSUE = "issue"
    PR = "pr"
    CI_RUN = "ci_run"
    SPEC_FILE = "spec_file"
    CHAT_MESSAGE = "chat_message"


class ClaimCategory(str, Enum):
    """High-level category assigned to an inquest claim."""

    TECHNICAL = "technical"
    HUMAN = "human"
    MARKET = "market"
    ARCHITECTURAL = "architectural"


class TaskRisk(str, Enum):
    """Relative risk of executing a resurrection task."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskStatus(str, Enum):
    """Execution status of a resurrection task."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"


class BuildStatus(str, Enum):
    """Aggregated build result of a health snapshot."""

    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"


class Evidence(JataayuModel):
    """A citable artifact retrieved from a repository or external system."""

    id: str = Field(..., description="Stable identifier for the evidence record.")
    source_type: EvidenceSourceType = Field(
        ..., alias="sourceType", description="Kind of source this evidence came from."
    )
    source_url: str = Field(..., alias="sourceUrl", description="URL where the artifact can be inspected.")
    source_id: str = Field(..., alias="sourceId", description="Provider-native identifier of the artifact.")
    excerpt: str = Field(..., description="Quoted or summarized portion relevant to the claim.")
    relevance_score: float = Field(
        ..., alias="relevanceScore", ge=0.0, le=1.0, description="Relevance weight as a fraction from 0 to 1."
    )
    fetched_at: datetime = Field(..., alias="fetchedAt", description="Timestamp when the artifact was fetched.")


class EvidenceLink(JataayuModel):
    """Directed relation between two evidence nodes in the evidence graph."""

    source_id: str = Field(..., alias="sourceId", description="Identifier of the source evidence node.")
    target_id: str = Field(..., alias="targetId", description="Identifier of the target evidence node.")
    relation: str = Field(..., description="Semantic relation, e.g. supports, contradicts, precedes.")
    weight: float = Field(
        1.0, ge=0.0, le=1.0, description="Strength of the relation as a fraction from 0 to 1."
    )


class TimelineEvent(JataayuModel):
    """A single forensic observation in a repository's history."""

    id: str = Field(..., description="Stable identifier for the event.")
    type: TimelineEventType = Field(..., description="Analyzer-defined event classification.")
    timestamp: datetime = Field(..., description="ISO 8601 timestamp of the observed event.")
    severity: Severity = Field(..., description="How serious the analyzer considers the event.")
    actor: str = Field(..., description="Actor associated with the event.")
    description: str = Field(..., description="Human-readable description of the observation.")
    source_ref: str = Field(..., alias="sourceRef", description="Reference to the underlying source object.")
    event_metadata: dict[str, Any] | None = Field(
        default=None, alias="metadata", description="Optional analyzer-specific extra data."
    )
    phase: TimelinePhase | None = Field(
        default=None,
        description="healthy, declining or deceased, relative to the time of death. None when unclassified.",
    )


class TimelinePhaseSummary(JataayuModel):
    """Aggregate view of one life-cycle phase of a repository."""

    phase: TimelinePhase = Field(..., description="Which phase this summary describes.")
    start_date: datetime = Field(..., alias="startDate", description="Start of the phase.")
    end_date: datetime = Field(..., alias="endDate", description="End of the phase.")
    event_count: int = Field(..., alias="eventCount", ge=0, description="Timeline events in the phase.")
    critical_count: int = Field(..., alias="criticalCount", ge=0, description="Critical events in the phase.")
    warning_count: int = Field(..., alias="warningCount", ge=0, description="Warning events in the phase.")
    info_count: int = Field(..., alias="infoCount", ge=0, description="Info events in the phase.")
    avg_commit_frequency_per_week: float = Field(
        ...,
        alias="avgCommitFrequencyPerWeek",
        ge=0.0,
        description="Mean commits per week over the phase, from the analyzed commit history.",
    )


class ActivityChangepoint(JataayuModel):
    """A sustained shift in weekly commit activity."""

    timestamp: datetime = Field(..., description="Start of the week where the new regime begins.")
    direction: str = Field(..., description="'decline' or 'increase'.")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Relative size of the shift, 0 to 1.")
    mean_before: float = Field(..., alias="meanBefore", ge=0.0, description="Commits per week before.")
    mean_after: float = Field(..., alias="meanAfter", ge=0.0, description="Commits per week after.")


class TimeOfDeath(JataayuModel):
    """The validated point at which a repository's activity collapsed."""

    timestamp: datetime = Field(..., description="Time of death.")
    event: TimelineEvent | None = Field(default=None, description="The timeline event chosen, if any.")
    method: str = Field(..., description="scored_event, changepoint or fallback.")
    confidence: float = Field(
        ..., ge=0.0, le=100.0, description="0-100: the chosen event's score, or the changepoint confidence x 100."
    )
    activity_before: int = Field(..., alias="activityBefore", ge=0, description="Commits in the 90 days before.")
    activity_after: int = Field(..., alias="activityAfter", ge=0, description="Commits in the 90 days after.")
    activity_ratio: float = Field(
        ..., alias="activityRatio", ge=0.0, description="activity_after / activity_before, 0.0 when before is 0."
    )
    note: str | None = Field(default=None, description="Set when a weaker method had to be used.")


class Claim(JataayuModel):
    """An assertion about the death of a repository, with supporting evidence."""

    id: str = Field(..., description="Stable identifier for the claim.")
    repo_id: str = Field(..., alias="repoId", description="Identifier of the repository the claim belongs to.")
    text: str = Field(..., description="The claim text.")
    category: ClaimCategory = Field(..., description="Analytic category of the claim.")
    confidence: float = Field(..., ge=0.0, le=100.0, description="Confidence percentage from 0 to 100.")
    evidence: list[Evidence] = Field(default_factory=list, description="Evidence records supporting this claim.")
    created_at: datetime = Field(..., alias="createdAt", description="Timestamp when the claim was created.")


class Verdict(JataayuModel):
    """The inquest's final determination of the cause of death."""

    id: str = Field(..., description="Stable identifier for the verdict.")
    repo_id: str = Field(..., alias="repoId", description="Identifier of the repository the verdict belongs to.")
    cause_of_death: str = Field(..., alias="causeOfDeath", description="Primary cause of death as a short phrase.")
    confidence: float = Field(..., ge=0.0, le=100.0, description="Confidence percentage from 0 to 100.")
    time_of_death: datetime = Field(..., alias="timeOfDeath", description="Estimated time of death.")
    contributing_factors: list[str] = Field(
        ..., alias="contributingFactors", description="Secondary factors that contributed to the outcome."
    )
    dissent_note: str | None = Field(
        default=None, alias="dissentNote", description="Optional note recording agent disagreement."
    )
    created_at: datetime = Field(..., alias="createdAt", description="Timestamp when the verdict was created.")


class Task(JataayuModel):
    """A single actionable step in a resurrection plan."""

    id: str = Field(..., description="Stable identifier for the task.")
    description: str = Field(..., description="What the task does.")
    files_affected: list[str] = Field(
        ..., alias="filesAffected", description="Repository-relative paths touched by the task."
    )
    risk: TaskRisk = Field(..., description="Relative risk of applying the task.")
    rollback_command: str = Field(..., alias="rollbackCommand", description="Command that reverts this task.")
    dependencies: list[str] = Field(default_factory=list, description="Identifiers of tasks that must run first.")
    acceptance_criteria: str = Field(
        ..., alias="acceptanceCriteria", description="Condition that marks the task complete."
    )
    status: TaskStatus | None = Field(default=None, description="Current execution status, if started.")
    parallel_group: str | None = Field(
        default=None, alias="parallelGroup", description="Tasks sharing a group may run concurrently."
    )


class ResurrectionSpecMetadata(JataayuModel):
    """Detected project metadata embedded in a resurrection spec."""

    repo_name: str = Field(..., alias="repoName", description="Human-readable repository name.")
    language: str = Field(..., description="Primary programming language.")
    framework: str = Field(..., description="Detected framework.")
    detected_version: str = Field(..., alias="detectedVersion", description="Detected framework or runtime version.")
    verdict_confidence: float = Field(
        ..., alias="verdictConfidence", ge=0.0, le=1.0, description="Verdict confidence as a 0 to 1 fraction."
    )
    generated_at: datetime = Field(..., alias="generatedAt", description="Timestamp when the spec was generated.")


class ResurrectionSpec(JataayuModel):
    """A machine-verifiable plan for restoring a pulse to a dead repository."""

    id: str = Field(..., description="Stable identifier for the spec.")
    repo_id: str = Field(..., alias="repoId", description="Identifier of the repository the spec targets.")
    metadata: ResurrectionSpecMetadata = Field(..., description="Detected project metadata.")
    requirements: list[str] = Field(..., description="Requirements the revival must satisfy.")
    current_state: str = Field(..., alias="currentState", description="Description of the current dead state.")
    target_state: str = Field(..., alias="targetState", description="Description of the desired living state.")
    migration_strategy: str = Field(..., alias="migrationStrategy", description="Strategy for the migration.")
    tasks: list[Task] = Field(default_factory=list, description="Ordered resurrection steps.")
    rollback_plan: str = Field(..., alias="rollbackPlan", description="Overall rollback procedure.")
    acceptance_criteria: list[str] = Field(
        ..., alias="acceptanceCriteria", description="Acceptance criteria for the resurrection."
    )
    base_branch: str = Field("main", alias="baseBranch", description="Branch the resurrection starts from.")
    base_commit: str = Field("unknown", alias="baseCommit", description="Commit SHA the spec was generated against.")
    working_branch: str = Field("", alias="workingBranch", description="Resurrection working branch name.")
    overall_risk: str = Field("Medium", alias="overallRisk", description="Low, Medium, or High.")
    estimated_effort: str = Field("", alias="estimatedEffort", description="Human-readable effort estimate.")
    out_of_scope: list[str] = Field(
        default_factory=list, alias="outOfScope", description="Work explicitly excluded from the resurrection."
    )
    runtime: str = Field("", description="Detected runtime and language versions.")
    key_dependencies: list[str] = Field(
        default_factory=list, alias="keyDependencies", description="Key dependencies with versions and status."
    )
    build_status: str = Field("", alias="buildStatus", description="Current build, test, and CI status.")
    current_state_details: list[str] = Field(
        default_factory=list, alias="currentStateDetails", description="Current-state bullet points."
    )
    target_state_details: list[str] = Field(
        default_factory=list, alias="targetStateDetails", description="Target-state bullet points."
    )
    sequencing_rationale: str = Field(
        "", alias="sequencingRationale", description="Why the tasks are ordered this way."
    )
    rollback_triggers: list[str] = Field(
        default_factory=list, alias="rollbackTriggers", description="Conditions that require a rollback."
    )
    external_state: list[str] = Field(
        default_factory=list, alias="externalState", description="External state that must be restored."
    )
    inquest_verdict: str = Field(
        "", alias="inquestVerdict", description="One-sentence consensus root cause from the inquest."
    )


class HealthSnapshot(JataayuModel):
    """Point-in-time CI and test health measurements."""

    build_status: BuildStatus = Field(..., alias="buildStatus", description="Overall build result.")
    total_tests: int = Field(..., alias="totalTests", ge=0, description="Total number of discovered tests.")
    passed_tests: int = Field(..., alias="passedTests", ge=0, description="Number of passing tests.")
    failed_tests: int = Field(..., alias="failedTests", ge=0, description="Number of failing tests.")
    skipped_tests: int = Field(..., alias="skippedTests", ge=0, description="Number of skipped tests.")
    duration: float = Field(..., ge=0.0, description="Test suite duration in seconds.")
    dependency_age: int = Field(..., alias="dependencyAge", ge=0, description="Newest dependency age in days.")
    cve_count: int = Field(..., alias="cveCount", ge=0, description="Number of known CVEs in dependencies.")
    measured: bool = Field(
        True, description="False when nothing was run to produce this snapshot (all numbers are placeholders)."
    )


class ExecutedTask(JataayuModel):
    """A task as actually executed during resurrection verification."""

    task_id: str = Field(..., alias="taskId", description="Identifier of the task that ran.")
    status: str = Field(..., description="success, failed, or skipped.")
    duration: float = Field(..., ge=0.0, description="Duration in seconds.")
    detail: str = Field("", description="Short outcome note, for example why a task was skipped.")


class ProofOfLife(JataayuModel):
    """Verifiable evidence that a resurrection restored a pulse."""

    id: str = Field(..., description="Stable identifier for the proof record.")
    repo_id: str = Field(..., alias="repoId", description="Identifier of the repository the proof belongs to.")
    executive_summary: str = Field(..., alias="executiveSummary", description="Summary of the resurrection outcome.")
    before: HealthSnapshot = Field(..., description="Health measurements before the resurrection.")
    after: HealthSnapshot = Field(..., description="Health measurements after the resurrection.")
    delta_summary: dict[str, str] = Field(
        ..., alias="deltaSummary", description="Human-readable metric deltas keyed by metric name."
    )
    tasks_executed: list[ExecutedTask] = Field(
        ..., alias="tasksExecuted", description="Tasks executed while verifying the resurrection."
    )
    resurrection_verdict: str = Field(
        ..., alias="resurrectionVerdict", description="Verdict reached after reviewing the proof."
    )
    remaining_risks: list[str] = Field(..., alias="remainingRisks", description="Risks remaining after revival.")
    pr_link: str | None = Field(default=None, alias="prLink", description="Optional link to the verified PR.")


class ProjectVitals(JataayuModel):
    """High-level vital statistics for the subject repository."""

    name: str = Field(..., description="Repository name.")
    url: str = Field(..., description="Canonical repository URL.")
    last_commit_date: datetime = Field(..., alias="lastCommitDate", description="Timestamp of the last commit.")
    time_of_death: datetime = Field(..., alias="timeOfDeath", description="Estimated time of death.")
    primary_language: str = Field(..., alias="primaryLanguage", description="Primary programming language.")
    repo_size: int = Field(..., alias="repoSize", ge=0, description="Repository size in kilobytes.")
    stars: int = Field(..., ge=0, description="Number of stars.")
    open_issues: int = Field(..., alias="openIssues", ge=0, description="Number of open issues.")


class PulseSample(JataayuModel):
    """One sample in a repository's historical health score series."""

    date: str = Field(..., description="ISO date of the sample.")
    health_score: float = Field(..., alias="healthScore", ge=0.0, le=1.0, description="Health score from 0 to 1.")


class CausalStep(JataayuModel):
    """One step in a forensic causal chain."""

    step: int = Field(..., ge=1, description="One-based ordering of the step.")
    description: str = Field(..., description="What happened at this step.")
    event_ids: list[str] = Field(..., alias="eventIds", description="Timeline event IDs supporting the step.")


class KeyEvidence(JataayuModel):
    """A single cited timeline observation."""

    event_id: str = Field(..., alias="eventId", description="Timeline event ID being cited.")
    observation: str = Field(..., description="What the event shows.")


class ForensicAnalysis(JataayuModel):
    """Structured output of the Forensic agent."""

    agent: str = Field("forensic", description="Agent identifier.")
    hypothesis: str = Field(..., description="Most likely technical root cause.")
    causal_chain: list[CausalStep] = Field(..., alias="causalChain", description="Ordered causal steps.")
    key_evidence: list[KeyEvidence] = Field(..., alias="keyEvidence", description="Cited observations.")
    evidence_gaps: list[str] = Field(..., alias="evidenceGaps", description="Missing evidence, if any.")
    confidence: int = Field(..., ge=0, le=100, description="Confidence percentage from 0 to 100.")
    what_would_change_my_mind: str = Field(
        ..., alias="whatWouldChangeMyMind", description="Testable evidence that would revise the hypothesis."
    )


class ArchitecturalFinding(JataayuModel):
    """A structural or design finding from the Architect agent."""

    finding: str = Field(..., description="The finding itself.")
    type: str = Field(..., description="Category such as coupling, scalability, migration, or tech_debt.")
    is_inference: bool = Field(..., alias="isInference", description="Whether the finding is inferred rather than stated.")
    event_ids: list[str] = Field(..., alias="eventIds", description="Timeline event IDs supporting the finding.")


class DecisionAssessment(JataayuModel):
    """The Architect agent's judgment on a historical decision."""

    decision: str = Field(..., description="Decision being assessed.")
    verdict: str = Field(..., description="reasonable, costly, or unclear.")
    event_ids: list[str] = Field(..., alias="eventIds", description="Timeline event IDs supporting the verdict.")


class ArchitectAnalysis(JataayuModel):
    """Structured output of the Architect agent."""

    agent: str = Field("architect", description="Agent identifier.")
    hypothesis: str = Field(..., description="Architectural explanation for the decline.")
    architectural_findings: list[ArchitecturalFinding] = Field(
        ..., alias="architecturalFindings", description="Structural findings."
    )
    decisions_assessment: list[DecisionAssessment] = Field(
        ..., alias="decisionsAssessment", description="Assessed historical decisions."
    )
    evidence_gaps: list[str] = Field(..., alias="evidenceGaps", description="Missing evidence, if any.")
    confidence: int = Field(..., ge=0, le=100, description="Confidence percentage from 0 to 100.")
    what_would_change_my_mind: str = Field(
        ..., alias="whatWouldChangeMyMind", description="Testable evidence that would revise the hypothesis."
    )


class MarketSignal(JataayuModel):
    """A product or market signal from the Product agent."""

    signal: str = Field(..., description="The observed signal.")
    type: str = Field(..., description="demand, adoption, churn, competition, positioning, or other.")
    direction: str = Field(..., description="positive, negative, or neutral.")
    event_ids: list[str] = Field(..., alias="eventIds", description="Timeline event IDs supporting the signal.")


class UnmetNeed(JataayuModel):
    """A user need left unaddressed, per the Product agent."""

    need: str = Field(..., description="The unmet user need.")
    event_ids: list[str] = Field(..., alias="eventIds", description="Timeline event IDs supporting the need.")


class ProductAnalysis(JataayuModel):
    """Structured output of the Product agent."""

    agent: str = Field("product", description="Agent identifier.")
    hypothesis: str = Field(..., description="Product-market explanation for the decline.")
    market_signals: list[MarketSignal] = Field(..., alias="marketSignals", description="Observed market signals.")
    user_needs_unmet: list[UnmetNeed] = Field(..., alias="userNeedsUnmet", description="Unaddressed user needs.")
    evidence_gaps: list[str] = Field(..., alias="evidenceGaps", description="Missing evidence, if any.")
    confidence: int = Field(..., ge=0, le=100, description="Confidence percentage from 0 to 100.")
    what_would_change_my_mind: str = Field(
        ..., alias="whatWouldChangeMyMind", description="Testable evidence that would revise the hypothesis."
    )


class Weakness(JataayuModel):
    """A specific attack on the leading hypothesis."""

    weakness: str = Field(..., description="The weakness identified.")
    type: str = Field(..., description="Weakness category such as ignored_evidence or reversed_causality.")
    event_ids: list[str] = Field(..., alias="eventIds", description="Timeline event IDs supporting the attack.")


class AlternativeHypothesis(JataayuModel):
    """An alternative explanation proposed by the Skeptic agent."""

    hypothesis: str = Field(..., description="The alternative explanation.")
    why_it_fits_better: str = Field(..., alias="whyItFitsBetter", description="Why it explains the evidence better.")
    event_ids: list[str] = Field(..., alias="eventIds", description="Timeline event IDs supporting the alternative.")


class SkepticAnalysis(JataayuModel):
    """Structured output of the Skeptic agent."""

    agent: str = Field("skeptic", description="Agent identifier.")
    leading_hypothesis_restated: str = Field(
        ..., alias="leadingHypothesisRestated", description="The hypothesis being challenged."
    )
    disagreement: str = Field(..., description="Why the leading hypothesis should be rejected.")
    weaknesses: list[Weakness] = Field(..., description="Specific weaknesses in the leading hypothesis.")
    alternative_hypotheses: list[AlternativeHypothesis] = Field(
        ..., alias="alternativeHypotheses", description="Competing explanations."
    )
    evidence_gaps: list[str] = Field(..., alias="evidenceGaps", description="Missing evidence, if any.")
    confidence: int = Field(..., ge=0, le=100, description="Confidence that the alternative is better.")
    what_would_change_my_mind: str = Field(
        ..., alias="whatWouldChangeMyMind", description="Testable evidence that would drop the alternative."
    )


class InquestLogEntry(JataayuModel):
    """A single round of an inquest agent's reasoning."""

    round: int = Field(..., ge=0, description="Deliberation round number.")
    agent_name: str = Field(..., alias="agentName", description="Name of the agent that produced the entry.")
    agent_role: str = Field(..., alias="agentRole", description="Role of the agent in the inquest.")
    hypothesis: str | None = Field(default=None, description="Hypothesis considered in this round, if any.")
    confidence: float | None = Field(
        default=None, ge=0.0, le=100.0, description="Agent confidence in its hypothesis."
    )
    rationale: str = Field(..., description="Reasoning behind the entry.")
    timestamp: datetime = Field(..., description="Timestamp of the entry.")
    structured_output: dict[str, object] | None = Field(
        default=None, alias="structuredOutput", description="Validated JSON returned by the agent."
    )


class InquestLog(JataayuModel):
    """Complete audit log of an inquest."""

    repo_id: str = Field(..., alias="repoId", description="Identifier of the repository the log belongs to.")
    entries: list[InquestLogEntry] = Field(default_factory=list, description="Ordered deliberation entries.")
    final_verdict: Verdict = Field(..., alias="finalVerdict", description="Verdict reached by the inquest.")


class RepoConfig(JataayuModel):
    """Configuration describing how to ingest and analyze a repository."""

    id: str = Field(..., description="Stable identifier for the repository.")
    full_name: str = Field(..., alias="fullName", description="GitHub full name in owner/repo form.")
    url: str = Field(..., description="Canonical repository URL.")
    default_branch: str = Field("main", alias="defaultBranch", description="Default branch to analyze.")
    max_commits: int = Field(500, alias="maxCommits", gt=0, description="Maximum commits to ingest.")
    include_paths: list[str] = Field(
        default_factory=list, alias="includePaths", description="Path globs to include during ingestion."
    )
    exclude_paths: list[str] = Field(
        default_factory=list, alias="excludePaths", description="Path globs to exclude during ingestion."
    )
    ci_log_globs: list[str] = Field(
        default_factory=lambda: ["**/*.log"], alias="ciLogGlobs", description="Globs for CI log files."
    )

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        """Ensure the repository name uses the owner/repo form."""
        if "/" not in value:
            raise ValueError("full_name must be in owner/repo form")
        return value


class DeathCertificate(JataayuModel):
    """Complete forensic report returned for a repository inquest."""

    id: str = Field(..., description="Stable identifier for the certificate.")
    repo_id: str = Field(..., alias="repoId", description="Identifier of the repository the certificate belongs to.")
    vitals: ProjectVitals = Field(..., description="Repository vital statistics.")
    verdict: Verdict = Field(..., description="The inquest's final verdict.")
    claims: list[Claim] = Field(default_factory=list, description="Claims evaluated during the inquest.")
    proof_of_life: ProofOfLife = Field(..., alias="proofOfLife", description="Proof of life from verification.")
    pulse_data: list[PulseSample] = Field(
        default_factory=list, alias="pulseData", description="Historical health samples for the pulse trace."
    )
    timeline: list[TimelineEvent] = Field(default_factory=list, description="Optional forensic timeline events.")
    inquest_log: InquestLog | None = Field(
        default=None, alias="inquestLog", description="Optional inquest audit log."
    )
    activity_status: str | None = Field(
        default=None, alias="activityStatus", description="ALIVE, RECENTLY_ACTIVE, or DECEASED."
    )
    status_note: str | None = Field(
        default=None, alias="statusNote", description="Human-readable lifecycle note."
    )
    time_of_death: datetime | None = Field(
        default=None, alias="timeOfDeath", description="Validated time of death. None on older certificates."
    )
    time_of_death_event: TimelineEvent | None = Field(
        default=None, alias="timeOfDeathEvent", description="The timeline event the time of death was taken from."
    )
    time_of_death_method: str | None = Field(
        default=None, alias="timeOfDeathMethod", description="scored_event, changepoint or fallback."
    )
    time_of_death_confidence: float | None = Field(
        default=None, alias="timeOfDeathConfidence", description="0-100 confidence in the time of death."
    )
    activity_before_death: int | None = Field(
        default=None, alias="activityBeforeDeath", description="Commits in the 90 days before death."
    )
    activity_after_death: int | None = Field(
        default=None, alias="activityAfterDeath", description="Commits in the 90 days after death."
    )
    activity_ratio: float | None = Field(
        default=None, alias="activityRatio", description="activity_after_death / activity_before_death."
    )
    timeline_phases: list[TimelinePhaseSummary] = Field(
        default_factory=list, alias="timelinePhases", description="Per-phase summaries of the timeline."
    )


class JobStage(str, Enum):
    """Lifecycle stages of an asynchronous inquest job."""

    PENDING = "pending"
    CLONING = "cloning"
    INGESTING = "ingesting"
    BUILDING_TIMELINE = "building_timeline"
    SCORING = "scoring"
    INQUEST = "inquest"
    GENERATING_SPEC = "generating_spec"
    COMPLETE = "complete"
    FAILED = "failed"
    PREPARING = "preparing"
    RUNNING_SANDBOX = "running_sandbox"
    CHECKING_HEALTH = "checking_health"
    GENERATING_REPORT = "generating_report"
    PARTIAL_SUCCESS = "partial_success"


class JobStatus(JataayuModel):
    """Progress snapshot for a long-running inquest job."""

    job_id: str = Field(..., alias="jobId", description="UUID identifying the job.")
    repo_id: str = Field(..., alias="repoId", description="Repository the job is processing.")
    stage: JobStage = Field(..., description="Current lifecycle stage.")
    progress: float = Field(..., ge=0.0, le=1.0, description="Completion fraction from 0 to 1.")
    message: str = Field(..., description="Human-readable status message.")
    created_at: datetime = Field(..., alias="createdAt", description="Job creation timestamp.")
    updated_at: datetime = Field(..., alias="updatedAt", description="Timestamp of the last update.")
    error: str | None = Field(default=None, description="Full traceback when the job fails.")


class ResurrectRequest(JataayuModel):
    """Request body for starting an asynchronous resurrection."""

    spec_id: str | None = Field(
        default=None, alias="specId", description="Spec to apply; latest spec is used when omitted."
    )


class InquestRequest(JataayuModel):
    """Request body for starting a new inquest."""

    repo: str = Field(
        ..., min_length=3, max_length=300, description="Repository full name in owner/repo form or a GitHub URL."
    )
    max_commits: int = Field(
        500, alias="maxCommits", gt=0, le=10_000, description="Newest commits to analyze."
    )


class JobAccepted(JataayuModel):
    """Acknowledgement returned when a background job is queued."""

    job_id: str = Field(..., alias="jobId", description="UUID of the queued job.")
    status: str = Field(..., description="Always 'accepted'.")


class SandboxRunSummary(JataayuModel):
    """One sandbox command outcome. Raw output is deliberately not exposed."""

    command: list[str] = Field(..., description="Command that ran.")
    exit_code: int = Field(..., alias="exitCode", description="Process exit code.")
    duration: float = Field(..., ge=0.0, description="Seconds the command ran.")
    phase: str = Field("", description="baseline, task, or verify.")


class ResurrectionResult(JataayuModel):
    """Latest resurrection outcome for a repository."""

    spec_id: str = Field(..., alias="specId", description="Spec that was executed.")
    sandbox_result: list[SandboxRunSummary] = Field(..., alias="sandboxResult", description="Commands that ran.")
    proof_of_life: ProofOfLife = Field(..., alias="proofOfLife", description="Measured before/after proof.")
