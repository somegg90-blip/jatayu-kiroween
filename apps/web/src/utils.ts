import type { ClaimCategory, DeathCertificate, EvidenceSourceType, Severity } from '@/types';

export type ApiErrorKind =
  | 'generic'
  | 'not_found'
  | 'private'
  | 'rate_limit'
  | 'empty_repo'
  | 'no_certificate'
  | 'offline'
  | 'unauthorized'
  | 'conflict'
  | 'too_large'
  | 'upstream'
  | 'invalid';

export interface FriendlyError {
  title: string;
  message: string;
  kind: ApiErrorKind;
  retryable: boolean;
}

/** Map a raw API/client error to a user-friendly, displayable error. */
export function formatApiError(error: unknown): FriendlyError {
  const status = (error as { status?: number } | undefined)?.status;
  const message = error instanceof Error ? error.message : String(error ?? '');
  const lower = message.toLowerCase();

  if (status === 401 || status === 503) {
    return { title: 'Access denied', message: 'This server requires a valid API key for this action.', kind: 'unauthorized', retryable: false };
  }
  if (status === 409) {
    return { title: 'Repository id conflict', message, kind: 'conflict', retryable: false };
  }
  if (status === 413) {
    return { title: 'Repository too large', message, kind: 'too_large', retryable: false };
  }
  if (status === 502) {
    return { title: 'Upstream unavailable', message, kind: 'upstream', retryable: true };
  }
  if (status === 400 || status === 422) {
    return { title: 'Cannot analyze this repository', message, kind: 'invalid', retryable: false };
  }
  if (status === 429 || lower.includes('rate limit')) {
    return { title: 'Rate limited', message, kind: 'rate_limit', retryable: true };
  }
  if (lower.includes('not found or not accessible') || lower.includes('private')) {
    return { title: 'Repository not accessible', message, kind: 'private', retryable: false };
  }
  if (lower.includes('no commit history')) {
    return { title: 'Empty repository', message, kind: 'empty_repo', retryable: false };
  }
  if (status === 404 || lower.includes('no certificate generated')) {
    return {
      title: 'Repository not found',
      message: message || 'No certificate exists for this repository yet.',
      kind: 'not_found',
      retryable: false,
    };
  }
  if (lower.includes('network') || lower.includes('failed to fetch')) {
    return { title: 'Network unavailable', message, kind: 'offline', retryable: true };
  }
  return { title: 'Inquest failed', message: message || 'An unexpected error occurred.', kind: 'generic', retryable: true };
}

/** Compile-time exhaustiveness check for union switches. */
export function assertNever(value: never): never {
  throw new Error(`Unhandled variant: ${String(value)}`);
}

/** Join conditional class names. */
export function cn(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(' ');
}

/** Format an ISO date as a short, forensic-style stamp. */
export function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'UNKNOWN';
  return date
    .toLocaleDateString('en-GB', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      timeZone: 'UTC',
    })
    .toUpperCase();
}

export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return 'UNKNOWN';
  return `${formatDate(iso)} · ${date.toISOString().slice(11, 16)}Z`;
}

/** Human readable count (1.2k, 3.4m). */
export function formatCount(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}m`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}k`;
  return String(value);
}

/** Format a 0-1 fraction as a percentage. */
export function asPercent(ratio: number): string {
  return `${Math.round(Math.min(1, Math.max(0, ratio)) * 100)}%`;
}

/** Format a 0-100 percentage score as a percentage. */
export function scorePercent(score: number): string {
  return `${Math.round(Math.min(100, Math.max(0, score)))}%`;
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${formatCount(count)} ${count === 1 ? singular : plural}`;
}

/** Tailwind classes keyed by a 0-1 health score used across components. */
export function healthTone(healthScore: number): { text: string; border: string; bg: string; hex: string } {
  if (healthScore >= 0.8) return { text: 'text-pulse', border: 'border-pulse/50', bg: 'bg-pulse/10', hex: '#39ff9e' };
  if (healthScore >= 0.5) return { text: 'text-trace', border: 'border-trace/50', bg: 'bg-trace/10', hex: '#4cc9ff' };
  if (healthScore >= 0.25) return { text: 'text-caution', border: 'border-caution/50', bg: 'bg-caution/10', hex: '#ffb454' };
  return { text: 'text-fatal', border: 'border-fatal/50', bg: 'bg-fatal/10', hex: '#ff5c72' };
}

export function severityTone(severity: Severity): string {
  switch (severity) {
    case 'critical':
      return 'border-fatal/40 bg-fatal/10 text-fatal';
    case 'warning':
      return 'border-caution/40 bg-caution/10 text-caution';
    case 'info':
      return 'border-trace/40 bg-trace/10 text-trace';
    default:
      return assertNever(severity);
  }
}

export function categoryTone(category: ClaimCategory): string {
  switch (category) {
    case 'technical':
      return 'border-trace/40 bg-trace/10 text-trace';
    case 'human':
      return 'border-caution/40 bg-caution/10 text-caution';
    case 'market':
      return 'border-fatal/40 bg-fatal/10 text-fatal';
    case 'architectural':
      return 'border-pulse/40 bg-pulse/10 text-pulse';
    default:
      return assertNever(category);
  }
}

export function sourceTone(sourceType: EvidenceSourceType): string {
  switch (sourceType) {
    case 'commit':
      return 'text-trace';
    case 'issue':
      return 'text-caution';
    case 'pr':
      return 'text-pulse';
    case 'ci_run':
      return 'text-fatal';
    case 'spec_file':
    case 'chat_message':
      return 'text-slate-400';
    default:
      return assertNever(sourceType);
  }
}

/**
 * Build an SVG polyline path for an ECG-style trace.
 * `alive` produces rhythmic QRS spikes; otherwise the line is near-flat.
 */
export function buildTracePath(width: number, height: number, alive: boolean): string {
  const mid = height / 2;
  const points: string[] = [];
  const beatWidth = 120;
  const step = 4;

  for (let x = 0; x <= width; x += step) {
    const phase = x % beatWidth;
    let y = mid;

    if (alive) {
      if (phase > 30 && phase < 38) y = mid + height * 0.12;
      else if (phase >= 38 && phase < 46) y = mid - height * 0.42;
      else if (phase >= 46 && phase < 54) y = mid + height * 0.22;
      else if (phase >= 70 && phase < 92) y = mid - height * 0.08;
    } else {
      y = mid + Math.sin(x / 9) * (height * 0.012);
    }

    points.push(`${x},${y.toFixed(2)}`);
  }

  return points.join(' ');
}

/** Build the one-line explanation, for example "Identified from commit 20a6190 · 90% confidence · activity dropped 95%". */
export function describeTimeOfDeath(certificate: DeathCertificate): string | null {
  const method = certificate.timeOfDeathMethod;
  if (!method) return null;
  const parts: string[] = [];
  const event = certificate.timeOfDeathEvent;

  if (method === 'scored_event' && event) {
    const [kind, ref] = event.sourceRef.split(':', 2);
    parts.push(kind === 'commit' && ref ? `Identified from commit ${ref.slice(0, 7)}` : `Identified from ${event.type}`);
  } else if (method === 'changepoint') {
    parts.push('Identified from the strongest drop in commit activity');
  } else if (event) {
    parts.push(`Estimated from ${event.type} (not confirmed by an activity drop)`);
  } else {
    parts.push('Estimated from the last commit');
  }

  if (certificate.timeOfDeathConfidence != null && certificate.timeOfDeathConfidence > 0) {
    parts.push(`${Math.round(certificate.timeOfDeathConfidence)}% confidence`);
  }
  const before = certificate.activityBeforeDeath ?? 0;
  const after = certificate.activityAfterDeath ?? 0;
  if (before > 0 && certificate.activityRatio != null) {
    const drop = Math.round((1 - certificate.activityRatio) * 100);
    parts.push(
      drop >= 0
        ? `activity dropped ${drop}% (${before} → ${after} commits in 90 days)`
        : `activity rose ${-drop}% afterwards`,
    );
  }
  return parts.join(' · ');
}
