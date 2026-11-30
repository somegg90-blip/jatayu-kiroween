import { memo } from 'react';
import type { Claim } from '@/types';
import { categoryTone, cn, scorePercent } from '@/utils';
import { EvidenceTag } from './EvidenceTag';

interface ClaimCardProps {
  claim: Claim;
}

/** A single adjudicated claim with its embedded evidence chain. */
function ClaimCardBase({ claim }: ClaimCardProps) {
  return (
    <article className="panel flex flex-col gap-3 p-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-medium leading-snug text-slate-100">“{claim.text}”</p>
        <span
          className={cn(
            'shrink-0 rounded border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider',
            categoryTone(claim.category),
          )}
        >
          {claim.category}
        </span>
      </div>

      <div className="mt-auto">
        <div className="mb-1.5 flex items-center justify-between">
          <span className="forensic-label" id={`conf-${claim.id}`}>Confidence</span>
          <span className="font-mono text-[10px] text-slate-400">{scorePercent(claim.confidence)}</span>
        </div>
        <div className="h-1 w-full overflow-hidden rounded-full bg-ink-700" role="progressbar" aria-labelledby={`conf-${claim.id}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(claim.confidence)}>
          <div className="h-full rounded-full bg-trace" style={{ width: scorePercent(claim.confidence) }} />
        </div>
      </div>

      {claim.evidence.length > 0 && (
        <div className="grid gap-1.5 border-t border-ink-700/60 pt-3">
          {claim.evidence.map((item) => (
            <EvidenceTag key={item.id} evidence={item} />
          ))}
        </div>
      )}
    </article>
  );
}

export const ClaimCard = memo(ClaimCardBase);
