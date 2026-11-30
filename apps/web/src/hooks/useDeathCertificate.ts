import { useMutation, useQueries } from '@tanstack/react-query';
import { getDeathCertificate, getInquestLog, getTimeline, startResurrection } from '@/api/client';
import type { JobAcceptance } from '@/types';
import { apiKeys } from './useApi';

/**
 * Fetch the certificate, audit log, and timeline in parallel.
 *
 * The proof of life is embedded in the certificate by the backend, so no
 * separate proof request is required. `isLoading` is true only until all
 * three queries have finished their initial load.
 */
export function useDeathCertificate(caseId: string, refreshKey = '') {
  const enabled = caseId.trim().length > 0;
  const queryOptions = {
    enabled,
    staleTime: 5 * 60 * 1000,
    retry: 1,
    refetchOnWindowFocus: false,
  } as const;

  return useQueries({
    queries: [
      {
        ...queryOptions,
        queryKey: [...apiKeys.deathCertificate(caseId), refreshKey] as const,
        queryFn: () => getDeathCertificate(caseId),
      },
      {
        ...queryOptions,
        queryKey: [...apiKeys.deathCertificate(caseId), 'inquest-log', refreshKey] as const,
        queryFn: () => getInquestLog(caseId),
      },
      {
        ...queryOptions,
        queryKey: [...apiKeys.deathCertificate(caseId), 'timeline', refreshKey] as const,
        queryFn: () => getTimeline(caseId),
      },
    ],
    combine: (results) => ({
      data: results[0].data,
      inquestLog: results[1].data,
      timeline: results[2].data ?? [],
      isLoading: results[0].isLoading,
      isPending: results[0].isPending,
      isFetching: results.some((result) => result.isFetching),
      // Only the certificate is essential. A missing log or timeline must not hide it.
      error: results[0].error ?? null,
      refetch: () => {
        results.forEach((result) => void result.refetch());
      },
    }),
  });
}

/** Queue an asynchronous resurrection job for a repository. */
export function useResurrection() {
  return useMutation<JobAcceptance, Error, { repoId: string; specId?: string }>({
    mutationFn: ({ repoId, specId }) => startResurrection(repoId, specId),
  });
}
