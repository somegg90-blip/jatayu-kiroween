import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
  type UseQueryOptions,
} from '@tanstack/react-query';
import { apiClient, getJobStatus, getRepoStatus } from '@/api/client';
import type { JobStage, JobStatus } from '@/types';

/** Stages after which polling should stop. */
const TERMINAL_STAGES = new Set<JobStage>(['complete', 'failed', 'partial_success']);

function pollInterval(status: JobStatus | undefined): number | false {
  return status && TERMINAL_STAGES.has(status.stage) ? false : 2000;
}

/** Central query-key registry keeps cache invalidation predictable. */
export const apiKeys = {
  all: ['jataayu'] as const,
  deathCertificate: (caseId: string) => ['jataayu', 'death-certificate', caseId] as const,
  job: (jobId: string) => ['jataayu', 'job', jobId] as const,
  repoStatus: (repoId: string) => ['jataayu', 'repo-status', repoId] as const,
};

type QueryOptions<T> = Omit<UseQueryOptions<T, Error>, 'queryKey' | 'queryFn'>;

/** Generic GET hook for read-only API resources. */
export function useApiQuery<T>(queryKey: readonly unknown[], path: string, options?: QueryOptions<T>) {
  return useQuery<T, Error>({
    queryKey,
    queryFn: async () => {
      const { data } = await apiClient.get<T>(path);
      return data;
    },
    ...options,
  });
}

/** Generic POST mutation with query-cache invalidation support. */
export function useApiMutation<TResult, TVariables>(
  path: string,
  options?: Omit<UseMutationOptions<TResult, Error, TVariables>, 'mutationFn'>,
  invalidateKeys: readonly unknown[][] = [],
) {
  const queryClient = useQueryClient();

  return useMutation<TResult, Error, TVariables>({
    ...options,
    mutationFn: async (variables) => {
      const { data } = await apiClient.post<TResult>(path, variables);
      return data;
    },
    onSuccess: (...args) => {
      void Promise.all(invalidateKeys.map((key) => queryClient.invalidateQueries({ queryKey: key })));
      options?.onSuccess?.(...args);
    },
  });
}

/** Poll GET /jobs/{job_id} every 2s until the job reaches a terminal stage. */
export function useJobStatus(jobId: string | undefined) {
  return useQuery<JobStatus, Error>({
    queryKey: apiKeys.job(jobId ?? 'none'),
    queryFn: () => getJobStatus(jobId as string),
    enabled: Boolean(jobId),
    refetchInterval: (query) => pollInterval(query.state.data),
    retry: 1,
  });
}

/** Poll GET /repos/{id}/status every 2s until the latest job finishes. */
export function useRepoStatus(repoId: string | undefined) {
  return useQuery<JobStatus, Error>({
    queryKey: apiKeys.repoStatus(repoId ?? ''),
    queryFn: () => getRepoStatus(repoId as string),
    enabled: Boolean(repoId),
    refetchInterval: (query) => pollInterval(query.state.data),
    // A 404 just means no job has run for this repository yet.
    retry: (count, error) => (error as { status?: number }).status !== 404 && count < 1,
  });
}
