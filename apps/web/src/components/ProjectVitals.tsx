import type { ProjectVitals as ProjectVitalsData } from '@/types';
import { cn, formatCount, formatDate, pluralize } from '@/utils';

interface ProjectVitalsProps {
  vitals: ProjectVitalsData;
  /** DECEASED or RECENTLY_ACTIVE, as classified by the backend. */
  activityStatus?: string | null;
}

interface StatProps {
  label: string;
  value: string;
  hint?: string;
  tone?: 'default' | 'bad' | 'good';
}

function Stat({ label, value, hint, tone = 'default' }: StatProps) {
  return (
    <div className="rounded-md border border-ink-700/60 bg-ink-950/50 px-3 py-2.5">
      <p className="forensic-label">{label}</p>
      <p
        className={cn(
          'mt-1 font-mono text-lg font-semibold',
          tone === 'bad' ? 'text-fatal' : tone === 'good' ? 'text-pulse' : 'text-slate-100',
        )}
      >
        {value}
      </p>
      {hint && <p className="mt-0.5 text-[10px] text-slate-400">{hint}</p>}
    </div>
  );
}

/** Grid of vital statistics for the subject repository. */
export function ProjectVitals({ vitals, activityStatus }: ProjectVitalsProps) {
  const active = activityStatus === 'RECENTLY_ACTIVE';
  // Time of death now precedes the last commit: a repository limps on after it dies.
  // The "afterlife" is how long it kept receiving occasional commits.
  const afterlifeDays = Math.max(
    0,
    Math.floor((+new Date(vitals.lastCommitDate) - +new Date(vitals.timeOfDeath)) / 86_400_000),
  );

  return (
    <section className="panel p-5" aria-labelledby="vitals-heading">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="vitals-heading" className="font-mono text-sm font-semibold uppercase tracking-widest text-slate-200">Project Vitals</h2>
        <a
          href={vitals.url}
          target="_blank"
          rel="noreferrer"
          className="font-mono text-xs text-trace underline decoration-dotted underline-offset-4 hover:text-pulse"
        >
          {vitals.name} ↗
        </a>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
        <Stat label="Stars" value={formatCount(vitals.stars)} />
        <Stat label="Open issues" value={formatCount(vitals.openIssues)} tone={vitals.openIssues > 100 ? 'bad' : 'default'} />
        <Stat label="Language" value={vitals.primaryLanguage} />
        <Stat label="Repo size" value={`${formatCount(Math.round(vitals.repoSize / 1024))} MB`} />
        <Stat label="Last commit" value={formatDate(vitals.lastCommitDate)} />
        <Stat label="Time of death" value={formatDate(vitals.timeOfDeath)} tone="bad" />
        <Stat
          label="Afterlife"
          value={afterlifeDays >= 365 ? `${(afterlifeDays / 365).toFixed(1)}y` : `${afterlifeDays}d`}
          hint="Death → last commit"
        />
        <Stat label="Vital status" value={active ? 'ACTIVE' : 'DECEASED'} tone={active ? 'good' : 'bad'} />
      </div>

      <div className="mt-4 border-t border-ink-700/60 pt-3 font-mono text-[10px] uppercase tracking-wider text-slate-400">
        {pluralize(vitals.stars, 'star')} · {pluralize(vitals.openIssues, 'open issue')} · subject: {vitals.name}
      </div>
    </section>
  );
}
