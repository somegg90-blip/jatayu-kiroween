import { memo } from 'react';
import type { HealthSnapshot, ProofOfLife as ProofOfLifeData } from '@/types';
import { cn, formatCount } from '@/utils';

interface ProofOfLifeProps {
  proof: ProofOfLifeData;
}

function SnapshotRow({ label, before, after, inverse = false }: {
  label: string;
  before: number;
  after: number;
  inverse?: boolean;
}) {
  const improved = inverse ? after < before : after > before;
  return (
    <div className="grid grid-cols-[1fr_auto_auto_auto] items-center gap-2 border-b border-ink-800/70 py-1.5 last:border-0">
      <span className="text-[11px] text-slate-400">{label}</span>
      <span className="font-mono text-[11px] text-slate-200">{formatCount(before)}</span>
      <span className="font-mono text-[10px] text-slate-400" aria-hidden="true">→</span>
      <span className={cn('font-mono text-[11px]', improved ? 'text-pulse' : 'text-slate-300')}>
        {formatCount(after)}
        {improved && <span className="sr-only"> (improved)</span>}
      </span>
    </div>
  );
}

function HealthColumn({ title, snapshot }: { title: string; snapshot: HealthSnapshot }) {
  const measured = snapshot.measured !== false && snapshot.buildStatus !== 'unknown';
  const tone = !measured ? 'text-slate-400' : snapshot.buildStatus === 'pass' ? 'text-pulse' : 'text-fatal';
  return (
    <div className="rounded-md border border-ink-700/60 bg-ink-950/50 p-3">
      <p className="font-mono text-[10px] uppercase tracking-widest text-slate-300">{title}</p>
      <p className="mt-1 font-mono text-sm text-slate-200">
        Build: <span className={tone}>{measured ? snapshot.buildStatus.toUpperCase() : 'NOT MEASURED'}</span>
      </p>
      {measured && (
        <p className="mt-0.5 text-[11px] text-slate-400">
          {snapshot.passedTests}/{snapshot.totalTests} tests · {snapshot.cveCount} CVEs · {formatCount(snapshot.duration)}s
        </p>
      )}
    </div>
  );
}

/** Measured before/after health. States plainly when nothing has been run. */
function ProofOfLifeBase({ proof }: ProofOfLifeProps) {
  const measured = proof.after.measured !== false && proof.after.buildStatus !== 'unknown';
  const restored = proof.resurrectionVerdict === 'PULSE RESTORED';
  // Green before and after: measured, but nothing was restored. Never shown as "VERIFIED".
  const alreadyPassing = proof.resurrectionVerdict === 'ALREADY PASSING';
  const badge = !measured
    ? 'NOT VERIFIED'
    : restored
      ? 'VERIFIED'
      : alreadyPassing
        ? 'ALREADY PASSING'
        : 'NOT RESTORED';
  const badgeTone = !measured
    ? 'border-ink-600 bg-ink-800 text-slate-300'
    : restored
      ? 'border-pulse/40 bg-pulse/10 text-pulse'
      : alreadyPassing
        ? 'border-trace/40 bg-trace/10 text-trace'
        : 'border-fatal/40 bg-fatal/10 text-fatal';

  return (
    <section className="panel p-5" aria-labelledby="proof-heading">
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 id="proof-heading" className="font-mono text-sm font-semibold uppercase tracking-widest text-slate-200">
          Proof of Life
        </h2>
        <span className={cn('rounded border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider', badgeTone)}>
          {badge}
        </span>
      </div>

      <p className="text-xs leading-relaxed text-slate-300">{proof.executiveSummary}</p>

      <div className="mt-4 grid gap-2 sm:grid-cols-2">
        <HealthColumn title="Before" snapshot={proof.before} />
        <HealthColumn title="After" snapshot={proof.after} />
      </div>

      {measured && (
        <div className="mt-4 overflow-x-auto">
          <p className="forensic-label mb-1">Metric deltas</p>
          <SnapshotRow label="Passing tests" before={proof.before.passedTests} after={proof.after.passedTests} />
          <SnapshotRow label="Failing tests" before={proof.before.failedTests} after={proof.after.failedTests} inverse />
          <SnapshotRow label="Known CVEs" before={proof.before.cveCount} after={proof.after.cveCount} inverse />
          <SnapshotRow label="Duration (s)" before={proof.before.duration} after={proof.after.duration} inverse />
        </div>
      )}

      {proof.tasksExecuted.length > 0 && (
        <div className="mt-4 border-t border-ink-700/60 pt-3">
          <p className="forensic-label mb-1">Tasks executed</p>
          <ul className="space-y-1">
            {proof.tasksExecuted.map((task) => (
              <li key={task.taskId} className="font-mono text-[11px] text-slate-300">
                {task.taskId}:{' '}
                <span className={task.status === 'success' ? 'text-pulse' : 'text-caution'}>{task.status}</span>
                {task.detail ? <span className="text-slate-400"> · {task.detail}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      )}

      <p className={cn('mt-4 text-xs font-medium', restored ? 'text-pulse' : alreadyPassing ? 'text-trace' : 'text-slate-200')}>
        {proof.resurrectionVerdict}
      </p>

      {proof.remainingRisks.length > 0 && (
        <div className="mt-3">
          <p className="forensic-label mb-1">Remaining risks</p>
          <ul className="list-inside list-disc space-y-0.5 text-[11px] text-slate-400">
            {proof.remainingRisks.map((risk, index) => (
              <li key={`${index}-${risk}`}>{risk}</li>
            ))}
          </ul>
        </div>
      )}

      {proof.prLink && (
        <a
          href={proof.prLink}
          target="_blank"
          rel="noreferrer"
          className="mt-4 inline-flex min-h-[44px] items-center gap-2 rounded border border-pulse/40 bg-pulse/10 px-3 py-2 font-mono text-[11px] uppercase tracking-wider text-pulse transition-colors hover:bg-pulse/20"
        >
          View verified pull request ↗
        </a>
      )}
    </section>
  );
}

export const ProofOfLife = memo(ProofOfLifeBase);
