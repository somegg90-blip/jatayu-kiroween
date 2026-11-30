import { memo, useId, useState } from 'react';
import type { Evidence } from '@/types';
import { asPercent, cn, formatDate, sourceTone } from '@/utils';

interface EvidenceTagProps {
  evidence: Evidence;
  interactive?: boolean;
}

/** A compact, expandable citable evidence artifact. */
function EvidenceTagBase({ evidence, interactive = true }: EvidenceTagProps) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = useId();
  const canToggle = interactive && evidence.excerpt.length > 0;
  const percent = asPercent(evidence.relevanceScore);

  const summary = (
    <>
      <span className="flex items-center justify-between gap-3">
        <span className="flex min-w-0 items-center gap-2">
          <span className={cn('font-mono text-[10px] uppercase tracking-wider', sourceTone(evidence.sourceType))}>
            {evidence.sourceType}
          </span>
          <span className="truncate font-mono text-[10px] text-slate-400">{evidence.sourceId}</span>
        </span>
        <span className="shrink-0 font-mono text-[10px] text-slate-300" aria-label={`Relevance ${percent}`}>
          {percent}
        </span>
      </span>
      <span
        className={cn('mt-1 block break-words text-[11px] leading-relaxed text-slate-300', !expanded && 'line-clamp-2')}
      >
        {evidence.excerpt}
      </span>
      <span className="mt-1.5 block h-0.5 w-full overflow-hidden rounded-full bg-black/40" aria-hidden="true">
        <span className="block h-full rounded-full bg-trace" style={{ width: percent }} />
      </span>
    </>
  );

  return (
    <div className="rounded-md border border-ink-700/70 bg-ink-950/50 transition-colors hover:border-ink-600">
      {canToggle ? (
        <button
          type="button"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
          aria-controls={detailsId}
          className="block min-h-[44px] w-full px-2.5 py-2 text-left"
        >
          {summary}
        </button>
      ) : (
        <div className="px-2.5 py-2">{summary}</div>
      )}

      {expanded && (
        <div id={detailsId} className="flex items-center justify-between gap-2 border-t border-white/10 px-2.5 py-2">
          <a
            href={evidence.sourceUrl}
            target="_blank"
            rel="noreferrer"
            className="truncate font-mono text-[10px] text-trace underline decoration-dotted underline-offset-2 hover:text-pulse"
            title={evidence.sourceUrl}
          >
            Open source ↗
          </a>
          <span className="shrink-0 font-mono text-[10px] uppercase tracking-wider text-slate-400">
            {formatDate(evidence.fetchedAt)}
          </span>
        </div>
      )}
    </div>
  );
}

export const EvidenceTag = memo(EvidenceTagBase);
