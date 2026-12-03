import axios from 'axios';
import type {
  DeathCertificate,
  InquestLog,
  JobAcceptance,
  JobStatus,
  ResurrectionResult,
  TimelineEvent,
} from '@/types';

/** Typed error thrown for every non-success HTTP response. */
export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
    public readonly details?: unknown,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

const DEBUG = import.meta.env.VITE_DEBUG_API === 'true';

// VITE_API_KEY is bundled into the page, so it is NOT a secret. Use it only for private demo
// deployments; production should put the key in a server-side proxy.
const API_KEY = import.meta.env.VITE_API_KEY;

/** Normalize the configured API base URL across deployment environments. */
function resolveBaseUrl(raw: string | undefined): string {
  let value = (raw ?? '/api/v1').trim();
  // A bare hostname (no scheme) is treated as a relative path by the browser.
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*\./.test(value) && !value.includes('://')) {
    value = `https://${value}`;
  }
  if (/^https?:\/\/[^/]+$/.test(value)) {
    value = `${value}/api/v1`;
  }
  return value.replace(/\/$/, '');
}

export const apiClient = axios.create({
  baseURL: resolveBaseUrl(import.meta.env.VITE_API_BASE_URL),
  timeout: 30_000,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
    ...(API_KEY ? { 'X-API-Key': API_KEY } : {}),
  },
});

apiClient.interceptors.request.use((config) => {
  if (DEBUG) {
    console.debug('[JATAYU API] →', config.method?.toUpperCase(), config.url, config.data ?? '');
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => {
    if (DEBUG) {
      console.debug('[JATAYU API] ←', response.status, response.config.url, response.data);
    }
    return response;
  },
  (error: unknown) => {
    if (axios.isAxiosError(error)) {
      const payload = error.response?.data as { detail?: unknown; message?: string } | undefined;
      const raw = payload?.detail ?? payload?.message;
      const message = typeof raw === 'string' ? raw : error.message;
      return Promise.reject(new ApiError(message, error.response?.status, payload ?? error.response?.data));
    }
    return Promise.reject(new ApiError(String(error)));
  },
);

/** Normalize a GitHub URL or owner/repo string into owner/repo form. */
export function normalizeRepo(repo: string): string {
  const cleaned = repo.trim().replace(/\/$/, '').replace(/\.git$/, '');
  if (cleaned.startsWith('http')) {
    return cleaned.split('/').slice(-2).join('/');
  }
  return cleaned;
}

/** True for `owner/name` or a github.com URL that the backend will accept. */
export function isValidRepo(repo: string): boolean {
  return /^[A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9_.][A-Za-z0-9_.-]{0,99}$/.test(normalizeRepo(repo));
}

/** Derive the backend case ID for a repository reference. */
export function caseIdForRepo(repo: string): string {
  return `cert-${normalizeRepo(repo).replace('/', '-')}`;
}

/** Queue an asynchronous autopsy for a repository. */
export async function startAutopsy(repo: string): Promise<JobAcceptance> {
  const fullName = normalizeRepo(repo);
  // Path params must use the dashed repo id; owner/name belongs in the body.
  const repoId = fullName.replace('/', '-');
  const { data } = await apiClient.post<JobAcceptance>(
    `/repos/${encodeURIComponent(repoId)}/autopsy`,
    { repo: fullName },
  );
  return data;
}

/** Fetch the latest job status for a repository. */
export async function getRepoStatus(repoId: string): Promise<JobStatus> {
  const { data } = await apiClient.get<JobStatus>(`/repos/${encodeURIComponent(repoId)}/status`);
  return data;
}

/** Fetch a single job by ID. */
export async function getJobStatus(jobId: string): Promise<JobStatus> {
  const { data } = await apiClient.get<JobStatus>(`/jobs/${encodeURIComponent(jobId)}`);
  return data;
}

/** Fetch a stored death certificate by case ID. */
export async function getDeathCertificate(caseId: string): Promise<DeathCertificate> {
  const { data } = await apiClient.get<DeathCertificate>(`/certificates/${encodeURIComponent(caseId)}`);
  return data;
}

/** Fetch the agent audit log for a case. */
export async function getInquestLog(caseId: string): Promise<InquestLog> {
  const { data } = await apiClient.get<InquestLog>(
    `/certificates/${encodeURIComponent(caseId)}/inquest-log`,
  );
  return data;
}

/** Fetch the forensic timeline for a case. */
export async function getTimeline(caseId: string): Promise<TimelineEvent[]> {
  const { data } = await apiClient.get<TimelineEvent[]>(`/certificates/${encodeURIComponent(caseId)}/timeline`);
  return data;
}

/** Queue an asynchronous resurrection for a repository. */
export async function startResurrection(repoId: string, specId?: string): Promise<JobAcceptance> {
  const { data } = await apiClient.post<JobAcceptance>(
    `/repos/${encodeURIComponent(repoId)}/resurrect`,
    specId ? { specId } : {},
  );
  return data;
}

/** Fetch the latest sandbox result and proof of life for a repository. */
export async function getResurrection(repoId: string): Promise<ResurrectionResult> {
  const { data } = await apiClient.get<ResurrectionResult>(`/repos/${encodeURIComponent(repoId)}/resurrect`);
  return data;
}
