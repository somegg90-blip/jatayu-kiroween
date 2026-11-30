import type { JobStatus } from '@/types';
import { asPercent } from '@/utils';

interface JobProgressProps {
  job: JobStatus;
}

/** Live progress readout for an asynchronous inquest or resurrection job. */
export function JobProgress({ job }: JobProgressProps) {
  return (
    <div className="panel mb-4 p-4" role="status" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 animate-pulse rounded-full bg-trace" />
          <span className="font-mono text-xs uppercase tracking-widest text-trace">{job.stage}</span>
        </div>
        <span className="font-mono text-xs text-slate-400">{asPercent(job.progress)}</span>
      </div>

      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-ink-700">
        <div
          className="h-full rounded-full bg-trace transition-all duration-500"
          style={{ width: asPercent(job.progress) }}
        />
      </div>

      <p className="mt-3 text-xs text-slate-400">{job.message}</p>
      {job.error && (
        <p className="mt-2 break-words font-mono text-[10px] leading-relaxed text-fatal">{job.error}</p>
      )}
    </div>
  );
}
