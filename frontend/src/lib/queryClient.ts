import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'

import { ApiError, isUnauthenticated } from '@/api/errors'

const MAX_RETRIES = 2
const STALE_MS = 15_000

function shouldRetry(failureCount: number, error: unknown): boolean {
  // Client errors will not fix themselves; only retry server and network failures.
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false
  return failureCount < MAX_RETRIES
}

/** `onUnauthenticated` runs whenever any request comes back 401 (the session ended). */
export function createQueryClient(onUnauthenticated: () => void): QueryClient {
  const handle = (error: unknown): void => {
    if (isUnauthenticated(error)) onUnauthenticated()
  }
  return new QueryClient({
    queryCache: new QueryCache({ onError: handle }),
    mutationCache: new MutationCache({ onError: handle }),
    defaultOptions: {
      queries: { retry: shouldRetry, staleTime: STALE_MS, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  })
}
