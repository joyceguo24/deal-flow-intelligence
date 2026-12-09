import { useQuery } from '@tanstack/react-query'

import { getMe } from '@/api/auth'
import { queryKeys } from '@/api/queryKeys'

const ME_STALE_MS = 5 * 60 * 1000

export function useMe() {
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: ({ signal }) => getMe(signal),
    staleTime: ME_STALE_MS,
  })
}
