import type { DeathCertificate } from '@/types';
import { describeTimeOfDeath, formatDate } from '@/utils';

interface TimeOfDeathProps {
  certificate: DeathCertificate;
}

/** Time of death with a subtle line explaining how it was determined. */
export function TimeOfDeath({ certificate }: TimeOfDeathProps) {
  const when = certificate.timeOfDeath ?? certificate.verdict.timeOfDeath;
  const detail = describeTimeOfDeath(certificate);
  return (
    <div>
      <span className="font-mono text-[10px] uppercase tracking-widest text-slate-400">
        Time of death: <time dateTime={when} className="text-slate-200">{formatDate(when)}</time>
      </span>
      {detail && (
        <p className="mt-0.5 text-[10px] normal-case tracking-normal text-slate-400" title={detail}>
          {detail}
        </p>
      )}
    </div>
  );
}
