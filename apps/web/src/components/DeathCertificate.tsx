import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import type {
  DeathCertificate as DeathCertificateData,
  Evidence,
  InquestLog as InquestLogData,
  PulseSample,
  TimelineEvent,
  TimelinePhase,
  TimelinePhaseSummary,
} from '@/types';
import { asPercent, cn, formatApiError } from '@/utils';
import { caseIdForRepo, startAutopsy, startResurrection } from '@/api/client';
import { useDeathCertificate } from '@/hooks/useDeathCertificate';
import { apiKeys, useRepoStatus } from '@/hooks/useApi';
import { ClaimCard } from './ClaimCard';
import { ErrorState } from './ErrorState';
import { EvidenceTag } from './EvidenceTag';
import { InquestLog } from './InquestLog';
import { JobProgress } from './JobProgress';
import { LoadingState } from './LoadingState';
import { ProofOfLife } from './ProofOfLife';
import { ProjectVitals } from './ProjectVitals';
import { TimelineView } from './TimelineView';
import { VerdictHeader } from './VerdictHeader';

interface DeathCertificateProps {
  certificate: DeathCertificateData;
  inquestLog?: InquestLogData;
  timeline?: TimelineEvent[];
}

const PHASE_SHADE: Record<TimelinePhase, string> = {
  healthy: 'bg-pulse/[0.08]',
  declining: 'bg-caution/[0.14]',
  deceased: 'bg-fatal/[0.10]',
};

/** Which phase a pulse sample falls in, using the phase summaries' date ranges. */
function samplePhase(date: string, phases: TimelinePhaseSummary[]): TimelinePhase | undefined {
  const moment = +new Date(date);
  return phases.find((item) => moment >= +new Date(item.startDate) && moment <= +new Date(item.endDate))?.phase
    ?? (phases.length && moment > +new Date(phases[phases.length - 1].endDate) ? 'deceased' : undefined);
}

function HealthHistory({ samples, phases = [] }: { samples: PulseSample[]; phases?: TimelinePhaseSummary[] }) {
  const first = samples[0];
  const last = samples[samples.length - 1];
  const summary = first && last
    ? `Health history, ${samples.length} samples from ${first.date} to ${last.date}. Started at ${asPercent(first.healthScore)}, ended at ${asPercent(last.healthScore)}.`
    : 'No health history.';
  return (
    <section className="panel p-5" aria-labelledby="history-heading">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h2 id="history-heading" className="font-mono text-sm font-semibold uppercase tracking-widest text-slate-200">
          Health History
        </h2>
        <span className="forensic-label">{samples.length} samples</span>
      </div>
      {samples.length === 0 ? (
        <p className="py-6 text-center font-mono text-[11px] text-slate-400">No pulse data available yet.</p>
      ) : (
        <>
          <div className="flex h-16 items-end gap-1 overflow-x-auto" role="img" aria-label={summary}>
            {samples.map((sample, index) => {
              const phase = samplePhase(sample.date, phases);
              return (
                <div
                  key={`${sample.date}-${index}`}
                  className={cn('flex h-full min-w-[3px] flex-1 items-end rounded-t', phase && PHASE_SHADE[phase])}
                  title={`${sample.date}: ${asPercent(sample.healthScore)}${phase ? ` · ${phase}` : ''}`}
                >
                  <div className="w-full rounded-t bg-trace/70" style={{ height: `${Math.max(4, sample.healthScore * 100)}%` }} />
                </div>
              );
            })}
          </div>
          {phases.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-3 font-mono text-[10px] text-slate-400" aria-hidden="true">
              <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-pulse/40" />healthy</span>
              <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-caution/50" />declining</span>
              <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-fatal/40" />deceased</span>
            </div>
          )}
          <p className="mt-2 font-mono text-[10px] text-slate-400">
            {first.date} → {last.date} · latest health {asPercent(last.healthScore)}
          </p>
        </>
      )}
    </section>
  );
}
/** Presentational report. Handles missing optional fields without crashing. */
function DeathCertificateBase({ certificate, inquestLog, timeline = [] }: DeathCertificateProps) {
  const claims = useMemo(() => certificate.claims ?? [], [certificate.claims]);
  const pulse = certificate.pulseData ?? [];
  const uniqueEvidence = useMemo(() => {
    const byId = new Map<string, Evidence>();
    for (const claim of claims) for (const item of claim.evidence ?? []) byId.set(item.id, item);
    return [...byId.values()];
  }, [claims]);
  const hasLog = Boolean(inquestLog?.entries?.length);

  return (
    <div className="space-y-4">
      {certificate.statusNote && (
        <div className="panel border-caution/40 bg-caution/5 p-3 text-xs text-caution">
          {certificate.statusNote}
          {certificate.activityStatus ? ` (${certificate.activityStatus})` : ''}
        </div>
      )}

      <VerdictHeader certificate={certificate} />
      <ProjectVitals vitals={certificate.vitals} activityStatus={certificate.activityStatus} />

      <HealthHistory samples={pulse} phases={certificate.timelinePhases} />

      <div className="grid gap-4 lg:grid-cols-2">
        <ProofOfLife proof={certificate.proofOfLife} />
        <div className="overflow-x-auto">
          <TimelineView
            events={timeline}
            phases={certificate.timelinePhases}
            timeOfDeathEventId={certificate.timeOfDeathEvent?.id}
          />
        </div>
      </div>

      <section className="panel p-5">
        <div className="mb-4 flex items-baseline justify-between gap-3">
          <h2 className="font-mono text-sm font-semibold uppercase tracking-widest text-slate-200">Adjudicated Claims</h2>
          <span className="forensic-label">{claims.length} claims evaluated</span>
        </div>
        {claims.length === 0 ? (
          <p className="py-6 text-center font-mono text-[11px] text-slate-400">No claims generated yet.</p>
        ) : (
          <div className="grid max-h-[1200px] gap-3 overflow-y-auto md:grid-cols-2 xl:grid-cols-3">
            {claims.map((claim) => (
              <ClaimCard key={claim.id} claim={claim} />
            ))}
          </div>
        )}
      </section>

      <section className="panel p-5">
        <div className="mb-4 flex items-baseline justify-between gap-3">
          <h2 className="font-mono text-sm font-semibold uppercase tracking-widest text-slate-200">Evidence Ledger</h2>
          <span className="forensic-label">{uniqueEvidence.length} artifacts logged</span>
        </div>
        <div className="grid max-h-[900px] gap-2 overflow-y-auto md:grid-cols-2">
          {uniqueEvidence.map((evidence) => (
            <EvidenceTag key={evidence.id} evidence={evidence} />
          ))}
        </div>
      </section>

      {hasLog ? (
        <InquestLog entries={inquestLog!.entries} />
      ) : (
        <section className="panel p-5 text-center font-mono text-[11px] text-slate-400">Inquest pending.</section>
      )}

      <footer className="flex flex-wrap items-center justify-between gap-2 pb-8 pt-2 font-mono text-[10px] uppercase tracking-widest text-slate-400">
        <span>JATAYU // Forensic Resurrection Engine</span>
        <span className="truncate">Case {certificate.id} · Repo {certificate.repoId}</span>
      </footer>
    </div>
  );
}

export const DeathCertificate = memo(DeathCertificateBase);

const TERMINAL_STAGES = new Set(['complete', 'failed', 'partial_success']);

/** Page-level container: fetches the case, runs autopsies, and shows job progress. */
export function CertificatePage({ repoId, repoFullName }: { repoId: string; repoFullName: string }) {
  const queryClient = useQueryClient();
  const [offline, setOffline] = useState(() => !navigator.onLine);
  const [slow, setSlow] = useState(false);
  const headingRef = useRef<HTMLDivElement>(null);
  const [resurrectionJobId, setResurrectionJobId] = useState<string | undefined>();

  const autopsy = useMutation({
    mutationFn: startAutopsy,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: apiKeys.repoStatus(repoId) }),
  });
  // One poller: the repo status endpoint reports the latest job, including its id and stage.
  const repoStatus = useRepoStatus(repoId);
  const job = repoStatus.data;
  const stage = job?.stage;
  const certificate = useDeathCertificate(caseIdForRepo(repoId), stage);

  const jobRunning = job ? !TERMINAL_STAGES.has(job.stage) : false;
  const isBusy = jobRunning || autopsy.isPending;
  const jobFailed = job?.stage === 'failed' && !certificate.data;

  // A resurrection is just the repository's latest job, so the single repo-status poller tracks
  // it. Invalidating that query restarts polling, which had stopped when the autopsy finished.
  const resurrection = useMutation({
    mutationFn: () => startResurrection(repoId),
    onSuccess: (accepted) => {
      setResurrectionJobId(accepted.jobId);
      void queryClient.invalidateQueries({ queryKey: apiKeys.repoStatus(repoId) });
    },
  });
  const resurrectionJob = job && job.jobId === resurrectionJobId ? job : undefined;
  const resurrectionRunning = resurrectionJob ? !TERMINAL_STAGES.has(resurrectionJob.stage) : false;

  // When any job finishes, reload the certificate. Its query key includes the stage, but a
  // resurrection ends on the same 'complete' key as the earlier autopsy, so the cache would
  // otherwise keep showing the old Proof of Life.
  const lastRunningJob = useRef<string | undefined>();
  const caseId = caseIdForRepo(repoId);
  useEffect(() => {
    if (!job) return;
    if (!TERMINAL_STAGES.has(job.stage)) {
      lastRunningJob.current = job.jobId;
    } else if (lastRunningJob.current === job.jobId) {
      lastRunningJob.current = undefined;
      void queryClient.invalidateQueries({ queryKey: apiKeys.deathCertificate(caseId) });
    }
  }, [job, caseId, queryClient]);

  useEffect(() => {
    const goOnline = () => setOffline(false);
    const goOffline = () => setOffline(true);
    window.addEventListener('online', goOnline);
    window.addEventListener('offline', goOffline);
    return () => {
      window.removeEventListener('online', goOnline);
      window.removeEventListener('offline', goOffline);
    };
  }, []);

  useEffect(() => {
    if (!isBusy) {
      setSlow(false);
      return;
    }
    const timer = window.setTimeout(() => setSlow(true), 30_000);
    return () => window.clearTimeout(timer);
  }, [isBusy]);

  // Move focus to the certificate when it first appears so screen-reader users land on it.
  const certificateId = certificate.data?.id;
  useEffect(() => {
    if (certificateId) headingRef.current?.focus();
  }, [certificateId]);

  function runAutopsy() {
    // The path uses the dashed ID, but the body needs the full owner/name.
    autopsy.mutate(repoFullName);
  }

  const certificateError = certificate.error ? formatApiError(certificate.error) : undefined;
  const autopsyError = autopsy.error ? formatApiError(autopsy.error) : undefined;
  const failure = autopsyError ?? (jobFailed ? undefined : certificateError);

  return (
    <div className="space-y-4">
      {offline && (
        <div className="panel border-caution/40 bg-caution/5 p-3 text-center text-xs text-caution" role="status">
          You appear to be offline. Data may be stale.
        </div>
      )}
      {slow && (
        <div className="panel border-trace/40 bg-trace/5 p-3 text-center text-xs text-trace" role="status">
          Taking longer than expected… the job may still be running.
        </div>
      )}

      {/* A resurrection's progress is shown in the Defibrillator panel instead. */}
      {job && jobRunning && job.jobId !== resurrectionJobId && <JobProgress job={job} />}

      {isBusy && !certificate.data && <LoadingState sections />}
      {!isBusy && certificate.isPending && <LoadingState sections />}

      {!isBusy && jobFailed && job && (
        <ErrorState
          title="Inquest failed"
          message={job.error ?? job.message}
          kind="generic"
          onRetry={runAutopsy}
        />
      )}

      {!isBusy && failure && (
        <ErrorState
          title={autopsyError ? failure.title : failure.kind === 'not_found' ? 'No certificate for this repository' : failure.title}
          message={failure.message}
          kind={failure.kind}
          onRetry={autopsyError ? undefined : failure.retryable ? () => void certificate.refetch() : undefined}
          actionLabel={failure.kind === 'unauthorized' || failure.kind === 'invalid' ? undefined : 'Run autopsy'}
          onAction={runAutopsy}
        />
      )}

      {certificate.data && (
        <>
          <div ref={headingRef} tabIndex={-1} className="sr-only" aria-live="polite">
            Death certificate for {certificate.data.vitals.name} loaded.
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-ink-700/60 bg-ink-950/40 px-4 py-3">
            <p className="font-mono text-[10px] uppercase tracking-widest text-slate-500">
              Case {certificate.data.id} · issued {new Date(certificate.data.verdict.createdAt).toLocaleDateString()}
            </p>
            <button
              type="button"
              disabled={autopsy.isPending || isBusy}
              onClick={runAutopsy}
              className="min-h-[44px] rounded border border-trace/40 bg-trace/10 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-trace transition-colors hover:bg-trace/20 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {autopsy.isPending || isBusy ? 'Re-running autopsy…' : 'Re-run autopsy'}
            </button>
          </div>
          <DeathCertificate
            certificate={certificate.data}
            inquestLog={certificate.inquestLog}
            timeline={certificate.timeline}
          />
          <section className="panel space-y-3 p-5 pb-6" aria-labelledby="defib-heading">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 id="defib-heading" className="font-mono text-sm font-semibold uppercase tracking-widest text-slate-200">
                  Defibrillator
                </h2>
                <p className="mt-1 text-[11px] text-slate-400">
                  Installs and tests a throwaway copy in a locked-down Docker container, runs the automatable
                  tasks, then measures again. Takes a few minutes.
                </p>
              </div>
              <button
                type="button"
                disabled={resurrection.isPending || resurrectionRunning}
                onClick={() => resurrection.mutate()}
                className="min-h-[44px] rounded border border-pulse/40 bg-pulse/10 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-pulse transition-colors hover:bg-pulse/20 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {resurrection.isPending
                  ? 'Queuing resurrection…'
                  : resurrectionRunning
                    ? 'Resurrection running…'
                    : 'Verify resurrection'}
              </button>
            </div>

            {resurrectionJob && resurrectionRunning && <JobProgress job={resurrectionJob} />}

            {resurrection.error && (
              <ErrorState
                title="Resurrection not started"
                message={formatApiError(resurrection.error).message}
                kind={formatApiError(resurrection.error).kind}
              />
            )}

            {resurrectionJob?.stage === 'failed' && (
              <ErrorState
                title="Resurrection failed"
                message={resurrectionJob.error ?? resurrectionJob.message}
                kind="generic"
                onRetry={() => resurrection.mutate()}
              />
            )}

            {resurrectionJob && (resurrectionJob.stage === 'complete' || resurrectionJob.stage === 'partial_success') && (
              <p
                role="status"
                className={cn(
                  'rounded border p-3 text-xs',
                  resurrectionJob.stage === 'complete'
                    ? 'border-pulse/40 bg-pulse/5 text-pulse'
                    : 'border-caution/40 bg-caution/5 text-caution',
                )}
              >
                {resurrectionJob.message}{' '}
                {resurrectionJob.stage === 'partial_success' && resurrectionJob.message.includes('not measured')
                  ? 'The Proof of Life above states that no measurement was taken.'
                  : 'The Proof of Life above now shows the measured result.'}
              </p>
            )}
          </section>
        </>
      )}
    </div>
  );
}