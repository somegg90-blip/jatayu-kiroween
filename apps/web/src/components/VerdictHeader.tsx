import type { DeathCertificate as DeathCertificateData } from '@/types';
import { cn, formatDateTime, healthTone, scorePercent } from '@/utils';
import { PulseTrace } from './PulseTrace';
import { TimeOfDeath } from './TimeOfDeath';

interface VerdictHeaderProps {
  certificate: DeathCertificateData;
}

/** The headline banner — the inquest's cause-of-death determination. */
export function VerdictHeader({ certificate }: VerdictHeaderProps) {
  const { verdict, pulseData } = certificate;
  const latestHealth = pulseData.length > 0 ? pulseData[pulseData.length - 1].healthScore : 0;
  const tone = healthTone(latestHealth);

  return (
    <header className={cn('panel relative overflow-hidden border-t-2 p-5 sm:p-6', tone.border)}>
      <div className={cn('pointer-events-none absolute inset-0 opacity-[0.05]', tone.bg)} />

      <div className="relative flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
        <div className="max-w-2xl">
          <div className="flex flex-wrap items-center gap-3">
            <span className="rounded border border-ink-600 bg-ink-800 px-2 py-0.5 font-mono text-[10px] uppercase tracking-widest text-slate-300">
              {certificate.id}
            </span>
            <span className="forensic-label">Repo: {certificate.repoId}</span>
          </div>

          <p className="mt-4 forensic-label">Cause of death</p>
          <h1 className={cn('mt-1 font-mono text-3xl font-bold leading-tight sm:text-4xl', tone.text, 'text-glow')}>
            {verdict.causeOfDeath}
          </h1>

          <div className="mt-4 flex flex-wrap items-start gap-x-5 gap-y-2">
            <TimeOfDeath certificate={certificate} />
            <span className="font-mono text-[10px] uppercase tracking-widest text-slate-400">
              Issued: {formatDateTime(verdict.createdAt)}
            </span>
          </div>

          {verdict.contributingFactors.length > 0 && (
            <div className="mt-4 flex flex-wrap gap-1.5">
              {verdict.contributingFactors.map((factor) => (
                <span
                  key={factor}
                  className="rounded border border-ink-600 bg-ink-800/80 px-2 py-0.5 text-[10px] text-slate-400"
                >
                  {factor}
                </span>
              ))}
            </div>
          )}

          {verdict.dissentNote && (
            <p className="mt-4 border-l-2 border-caution/50 pl-3 text-xs italic leading-relaxed text-slate-400">
              Dissent: {verdict.dissentNote}
            </p>
          )}

          <div className="mt-5 max-w-md">
            <div className="mb-1 flex items-center justify-between">
              <span className="forensic-label">Verdict confidence</span>
              <span className={cn('font-mono text-xs', tone.text)}>{scorePercent(verdict.confidence)}</span>
            </div>
            <div className="h-1.5 overflow-hidden rounded-full bg-ink-700">
              <div className={cn('h-full rounded-full bg-current', tone.text)} style={{ width: scorePercent(verdict.confidence) }} />
            </div>
          </div>
        </div>

        <div className="w-full lg:w-[42%]">
          <PulseTrace healthScore={latestHealth} height={120} />
        </div>
      </div>
    </header>
  );
}
