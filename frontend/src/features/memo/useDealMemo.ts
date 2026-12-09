import { useQuery } from '@tanstack/react-query'

import { getMemo } from '@/api/deals'
import { ApiError } from '@/api/errors'
import { queryKeys } from '@/api/queryKeys'

export function useDealMemo(dealId: string, kind: 'triage' | 'deep') {
  return useQuery({
    queryKey: queryKeys.memo(dealId, kind),
    queryFn: ({ signal }) => getMemo(dealId, kind, signal),
  })
}

/** The API answers 404 while no memo of that kind exists yet. */
export function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404
}
