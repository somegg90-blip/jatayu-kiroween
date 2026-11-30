import type { ApiErrorKind } from '@/utils';

interface ErrorStateProps {
  message: string;
  title?: string;
  kind?: ApiErrorKind;
  onRetry?: () => void;
  actionLabel?: string;
  onAction?: () => void;
  href?: string;
  linkLabel?: string;
}

const KIND_LABELS: Record<ApiErrorKind, string> = {
  generic: 'Inquest Failed',
  not_found: 'Repository Not Found',
  private: 'Repository Not Accessible',
  rate_limit: 'Rate Limited',
  empty_repo: 'No Commit History',
  no_certificate: 'No Certificate Yet',
  offline: 'Offline',
  unauthorized: 'Access Denied',
  conflict: 'Repository Id Conflict',
  too_large: 'Repository Too Large',
  upstream: 'Upstream Unavailable',
  invalid: 'Cannot Analyze Repository',
};

/** Shown when the inquest service fails or returns no usable result. */
export function ErrorState({
  message,
  title,
  kind = 'generic',
  onRetry,
  actionLabel,
  onAction,
  href,
  linkLabel,
}: ErrorStateProps) {
  return (
    <div className="panel border-fatal/40 bg-fatal/[0.04] p-8 text-center" role="alert">
      <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full border border-fatal/40 bg-fatal/10">
        <span className="font-mono text-xl text-fatal">!</span>
      </div>
      <h2 className="font-mono text-sm font-semibold uppercase tracking-widest text-fatal">
        {title ?? KIND_LABELS[kind]}
      </h2>
      <p className="mx-auto mt-2 max-w-md text-xs leading-relaxed text-slate-400">{message}</p>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="min-h-[44px] rounded border border-fatal/40 bg-fatal/10 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-fatal transition-colors hover:bg-fatal/20"
          >
            Retry inquest
          </button>
        )}
        {onAction && actionLabel && (
          <button
            type="button"
            onClick={onAction}
            className="min-h-[44px] rounded border border-pulse/40 bg-pulse/10 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-pulse transition-colors hover:bg-pulse/20"
          >
            {actionLabel}
          </button>
        )}
        {href && linkLabel && (
          <a
            href={href}
            className="inline-flex min-h-[44px] items-center rounded border border-ink-600 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-slate-300 hover:text-white"
          >
            {linkLabel}
          </a>
        )}
      </div>
    </div>
  );
}
