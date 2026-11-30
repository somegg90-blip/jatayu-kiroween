/**
 * JATAYU frontend domain types.
 *
 * These interfaces mirror the Python Pydantic models used by the JATAYU
 * backend. Field names and shapes intentionally use camelCase to match the
 * serialized JSON contract (`response_model_by_alias = true`).
 *
 * Notes on numeric ranges:
 *  - `relevanceScore` and `verdictConfidence` are fractions in the range 0-1.
 *  - `confidence` on Claim and Verdict is a percentage in the range 0-100.
 */

/** Categories of forensic events recorded on a repository's activity timeline. */
export type TimelineEventType =
  | 'CORE_FILE_DELETED'
  | 'LARGE_DELETION'
  | 'AUTHOR_CHURN'
  | 'REVERT_CHAIN'
  | 'MERGE_CONFLICT'
  | 'COMMIT_FREQUENCY_DROP'
  | 'STALLED_ISSUE'
  | 'ABANDONED_PR'
  | 'CRITICAL_BUG'
  | 'HELP_WANTED_ROT'
  | 'DUPLICATE_CLUSTER'
  | 'HIGH_COMMENT_VOLUME'
  | 'CI_FAILURE'
  | 'FLAKY_TEST'
  | 'BUILD_BREAK'
  | 'TEST_REGRESSION'
  | 'ENVIRONMENT_DRIFT'
  | 'DURATION_SPIKE'
  | 'COMMIT_FREQUENCY_CHANGE';

/** Severity level shared by timeline events. */
export type Severity = 'critical' | 'warning' | 'info';

/** System that produced a piece of evidence. */
export type EvidenceSourceType = 'commit' | 'issue' | 'pr' | 'ci_run' | 'spec_file' | 'chat_message';

/** High-level category assigned to an inquest claim. */
export type ClaimCategory = 'technical' | 'human' | 'market' | 'architectural';

/** Relative risk of executing a resurrection task. */
export type TaskRisk = 'low' | 'medium' | 'high';

/** Execution status of a resurrection task. */
export type TaskStatus = 'pending' | 'running' | 'success' | 'failed' | 'skipped';

/** Aggregated CI build result for a health snapshot. */
export type BuildStatus = 'pass' | 'fail' | 'unknown';

/**
 * A single forensic observation in a repository's history. Produced by the
 * timeline analyzers and used to support or contradict claims.
 */
export interface TimelineEvent {
  /** Stable identifier for the event. */
  id: string;
  /** Analyzer-defined event classification. */
  type: TimelineEventType;
  /** ISO 8601 timestamp of the observed event. */
  timestamp: string;
  /** How serious the analyzer considers this event. */
  severity: Severity;
  /** Actor (author, bot, or agent) associated with the event. */
  actor: string;
  /** Human-readable description of what was observed. */
  description: string;
  /** Reference to the underlying source object (commit SHA, issue URL, etc.). */
  sourceRef: string;
  /** Optional analyzer-specific extra data. */
  metadata?: Record<string, unknown>;
  /** Life-cycle phase relative to the time of death. Null on older certificates. */
  phase?: TimelinePhase | null;
}

/** Life-cycle phase of a repository at the time an event happened. */
export type TimelinePhase = 'healthy' | 'declining' | 'deceased';

/** How the time of death was determined. */
export type TimeOfDeathMethod = 'scored_event' | 'changepoint' | 'fallback';

/** Aggregate view of one life-cycle phase (GET /repos/{id}/timeline/phases). */
export interface TimelinePhaseSummary {
  phase: TimelinePhase;
  startDate: string;
  endDate: string;
  eventCount: number;
  criticalCount: number;
  warningCount: number;
  infoCount: number;
  avgCommitFrequencyPerWeek: number;
}

/**
 * A citable artifact retrieved from a repository or external system. Used as
 * evidence for claims; `relevanceScore` is a 0-1 fraction, not a percentage.
 */
export interface Evidence {
  /** Stable identifier for the evidence record. */
  id: string;
  /** Kind of source this evidence was extracted from. */
  sourceType: EvidenceSourceType;
  /** URL where the original artifact can be inspected. */
  sourceUrl: string;
  /** Provider-native identifier (commit SHA, issue number, run id, etc.). */
  sourceId: string;
  /** Quoted or summarized portion of the source relevant to the claim. */
  excerpt: string;
  /** Relevance weight in the range 0-1. */
  relevanceScore: number;
  /** ISO 8601 timestamp of when the backend fetched this evidence. */
  fetchedAt: string;
}

/**
 * An assertion made by the inquest about why the repository died, together
 * with the evidence chain that supports it. `confidence` is 0-100.
 */
export interface Claim {
  /** Stable identifier for the claim. */
  id: string;
  /** Identifier of the repository the claim belongs to. */
  repoId: string;
  /** The claim text. */
  text: string;
  /** Analytic category of the claim. */
  category: ClaimCategory;
  /** Confidence percentage in the range 0-100. */
  confidence: number;
  /** Evidence records supporting this claim. */
  evidence: Evidence[];
  /** ISO 8601 timestamp of when the claim was created. */
  createdAt: string;
}

/**
 * The inquest's final determination of the cause of death. `confidence` and
 * verdict-level percentages are 0-100.
 */
export interface Verdict {
  /** Stable identifier for the verdict. */
  id: string;
  /** Identifier of the repository the verdict belongs to. */
  repoId: string;
  /** Primary cause of death, stated as a short phrase. */
  causeOfDeath: string;
  /** Confidence percentage in the range 0-100. */
  confidence: number;
  /** ISO 8601 timestamp of the estimated time of death. */
  timeOfDeath: string;
  /** Secondary factors that contributed to the outcome. */
  contributingFactors: string[];
  /** Optional note recording disagreement among inquest agents. */
  dissentNote?: string;
  /** ISO 8601 timestamp of when the verdict was created. */
  createdAt: string;
}

/**
 * A single actionable step in a resurrection plan, including its rollback
 * procedure and acceptance criteria.
 */
export interface Task {
  /** Stable identifier for the task. */
  id: string;
  /** What the task does. */
  description: string;
  /** Repository-relative paths touched by the task. */
  filesAffected: string[];
  /** Relative risk of applying the task. */
  risk: TaskRisk;
  /** Command that reverts this task if it fails. */
  rollbackCommand: string;
  /** Identifiers of tasks that must run first. */
  dependencies: string[];
  /** Condition that must hold for the task to be considered complete. */
  acceptanceCriteria: string;
  /** Current execution status, if the task has started. */
  status?: TaskStatus;
}

/** Metadata block embedded in a generated resurrection specification. */
export interface ResurrectionSpecMetadata {
  /** Human-readable repository name. */
  repoName: string;
  /** Primary programming language. */
  language: string;
  /** Detected framework. */
  framework: string;
  /** Detected framework/runtime version. */
  detectedVersion: string;
  /** Confidence of the associated verdict as a 0-1 fraction. */
  verdictConfidence: number;
  /** ISO 8601 timestamp of spec generation. */
  generatedAt: string;
}

/**
 * A machine-verifiable plan for restoring a pulse to a dead repository. The
 * backend emits this after the inquest completes.
 */
export interface ResurrectionSpec {
  /** Stable identifier for the spec. */
  id: string;
  /** Identifier of the repository the spec targets. */
  repoId: string;
  /** Detected project metadata. */
  metadata: ResurrectionSpecMetadata;
  /** Functional and non-functional requirements the revival must satisfy. */
  requirements: string[];
  /** Description of the repository's current (dead) state. */
  currentState: string;
  /** Description of the desired (living) state. */
  targetState: string;
  /** Strategy for moving from currentState to targetState. */
  migrationStrategy: string;
  /** Ordered resurrection steps. */
  tasks: Task[];
  /** Overall rollback procedure. */
  rollbackPlan: string;
  /** Acceptance criteria for the resurrection as a whole. */
  acceptanceCriteria: string[];
}

/**
 * Point-in-time CI/test health measurements. `before` and `after` snapshots
 * are compared to prove that a resurrection actually restored a pulse.
 */
export interface HealthSnapshot {
  /** Overall build result. */
  buildStatus: BuildStatus;
  /** Total number of discovered tests. */
  totalTests: number;
  /** Number of passing tests. */
  passedTests: number;
  /** Number of failing tests. */
  failedTests: number;
  /** Number of skipped tests. */
  skippedTests: number;
  /** Test-suite duration in seconds. */
  duration: number;
  /** Age of the newest dependency in days. */
  dependencyAge: number;
  /** Number of known CVEs in the dependency tree. */
  cveCount: number;
  /** False when nothing was run to produce this snapshot (numbers are placeholders). */
  measured?: boolean;
}

/** A task as actually executed during verification. */
export interface ExecutedTask {
  /** Identifier of the task that ran. */
  taskId: string;
  /** Execution status reported by the runner. */
  status: string;
  /** Duration in seconds. */
  duration: number;
  /** Short outcome note, for example why a task was skipped. */
  detail?: string;
}

/**
 * Verifiable evidence that a resurrection worked: before/after health,
 * executed tasks, residual risks, and an optional pull request link.
 */
export interface ProofOfLife {
  /** Stable identifier for the proof record. */
  id: string;
  /** Identifier of the repository the proof belongs to. */
  repoId: string;
  /** Executive summary of the resurrection outcome. */
  executiveSummary: string;
  /** Health measurements taken before the resurrection. */
  before: HealthSnapshot;
  /** Health measurements taken after the resurrection. */
  after: HealthSnapshot;
  /** Human-readable deltas keyed by metric name. */
  deltaSummary: Record<string, string>;
  /** Tasks executed while verifying the resurrection. */
  tasksExecuted: ExecutedTask[];
  /** Verdict reached after reviewing the proof of life. */
  resurrectionVerdict: string;
  /** Risks that remain after the resurrection. */
  remainingRisks: string[];
  /** Optional link to the verified pull request. */
  prLink?: string;
}

/** High-level vital statistics for the subject repository. */
export interface ProjectVitals {
  /** Repository name. */
  name: string;
  /** Canonical repository URL. */
  url: string;
  /** ISO 8601 timestamp of the last commit. */
  lastCommitDate: string;
  /** ISO 8601 timestamp of the estimated time of death. */
  timeOfDeath: string;
  /** Primary programming language. */
  primaryLanguage: string;
  /** Repository size in kilobytes. */
  repoSize: number;
  /** Number of stars. */
  stars: number;
  /** Number of open issues. */
  openIssues: number;
}

/** One sample in a repository's historical health score series. */
export interface PulseSample {
  /** ISO 8601 date of the sample. */
  date: string;
  /** Health score as a 0-1 fraction. */
  healthScore: number;
}

/**
 * The complete death certificate document returned by the backend for a
 * repository inquest.
 */
export interface DeathCertificate {
  /** Stable identifier for the certificate. */
  id: string;
  /** Identifier of the repository the certificate belongs to. */
  repoId: string;
  /** Repository vital statistics. */
  vitals: ProjectVitals;
  /** The inquest's final verdict. */
  verdict: Verdict;
  /** Claims evaluated during the inquest. */
  claims: Claim[];
  /** Proof of life produced by resurrection verification. */
  proofOfLife: ProofOfLife;
  /** Historical health samples used to render the pulse trace. */
  pulseData: PulseSample[];
  /** ALIVE, RECENTLY_ACTIVE, or DECEASED. */
  activityStatus?: string | null;
  /** Human-readable lifecycle note from the pipeline. */
  statusNote?: string | null;
  /** Validated time of death. Absent on certificates created before this field existed. */
  timeOfDeath?: string | null;
  /** The timeline event the time of death was taken from. */
  timeOfDeathEvent?: TimelineEvent | null;
  timeOfDeathMethod?: TimeOfDeathMethod | null;
  /** 0-100. */
  timeOfDeathConfidence?: number | null;
  /** Commits in the 90 days before the time of death. */
  activityBeforeDeath?: number | null;
  /** Commits in the 90 days after the time of death. */
  activityAfterDeath?: number | null;
  /** activityAfterDeath / activityBeforeDeath; 0 when before is 0. */
  activityRatio?: number | null;
  /** Per-phase summaries, embedded so the UI needs no extra request. */
  timelinePhases?: TimelinePhaseSummary[];
}

/**
 * A single round of an inquest agent's reasoning, used to build the audit log.
 */
export interface InquestLogEntry {
  /** Zero- or one-based deliberation round number. */
  round: number;
  /** Name of the agent that produced the entry. */
  agentName: string;
  /** Role of the agent in the inquest. */
  agentRole: string;
  /** Hypothesis considered in this round, if any. */
  hypothesis?: string;
  /** Agent's confidence in its hypothesis, if provided. */
  confidence?: number;
  /** Reasoning behind the entry. */
  rationale: string;
  /** ISO 8601 timestamp of the entry. */
  timestamp: string;
}

/**
 * Complete audit log of an inquest, including the verdict it converged on.
 */
export interface InquestLog {
  /** Identifier of the repository the log belongs to. */
  repoId: string;
  /** Ordered deliberation entries. */
  entries: InquestLogEntry[];
  /** Final verdict reached by the inquest. */
  finalVerdict: Verdict;
}

/** Lifecycle stage of an asynchronous JATAYU job. */
export type JobStage =
  | 'pending'
  | 'cloning'
  | 'ingesting'
  | 'building_timeline'
  | 'scoring'
  | 'inquest'
  | 'generating_spec'
  | 'complete'
  | 'failed'
  | 'preparing'
  | 'running_sandbox'
  | 'checking_health'
  | 'generating_report'
  | 'partial_success';

/** Progress snapshot returned by the job endpoints. */
export interface JobStatus {
  jobId: string;
  repoId: string;
  stage: JobStage;
  progress: number;
  message: string;
  createdAt: string;
  updatedAt: string;
  error: string | null;
}

/** Response from POST /repos/{id}/autopsy. */
export interface JobAcceptance {
  jobId: string;
  status: 'accepted';
}

/** Summary of one sandbox command. Raw output is not exposed by the API. */
export interface SandboxResult {
  command: string[];
  exitCode: number;
  duration: number;
  phase: string;
}

/** Latest resurrection verification for a repository. */
export interface ResurrectionResult {
  specId: string;
  sandboxResult: SandboxResult[];
  proofOfLife: ProofOfLife;
}
