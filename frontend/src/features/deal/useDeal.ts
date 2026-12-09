import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

import { addDocuments, cancelRun, getDeal, startRun, updateDeal } from '@/api/deals'
import { queryKeys } from '@/api/queryKeys'
import type { Deal, DealStage, DocumentKind } from '@/api/types'

import { isActiveStatus } from './labels'

export const DEAL_POLL_MS = 5_000

export function hasActiveRun(deal: Deal | undefined): boolean {
  return (deal?.runs ?? []).some((run) => isActiveStatus(run.status))
}

/** The deal, polled while a run is active. When the last run ends, its memos are reloaded. */
export function useDeal(dealId: string) {
  const queryClient = useQueryClient()
  const deal = useQuery({
    queryKey: queryKeys.deal(dealId),
    queryFn: ({ signal }) => getDeal(dealId, signal),
    refetchInterval: (query) => (hasActiveRun(query.state.data) ? DEAL_POLL_MS : false),
  })
  const active = hasActiveRun(deal.data)
  const wasActive = useRef(active)
  useEffect(() => {
    if (wasActive.current && !active) {
      void queryClient.invalidateQueries({ queryKey: queryKeys.memos(dealId) })
      void queryClient.invalidateQueries({ queryKey: queryKeys.dealLists })
    }
    wasActive.current = active
  }, [active, dealId, queryClient])
  return deal
}

function useRefreshDeal(dealId: string) {
  const queryClient = useQueryClient()
  return () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.deal(dealId) })
    void queryClient.invalidateQueries({ queryKey: queryKeys.dealLists })
  }
}

export function useUpdateStage(dealId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (stage: DealStage) => updateDeal(dealId, { stage }),
    onSuccess: (deal) => {
      queryClient.setQueryData(queryKeys.deal(dealId), deal)
      void queryClient.invalidateQueries({ queryKey: queryKeys.dealLists })
    },
  })
}

export function useStartDeepRun(dealId: string) {
  const refresh = useRefreshDeal(dealId)
  return useMutation({ mutationFn: () => startRun(dealId, 'deep'), onSuccess: refresh })
}

export function useCancelRun(dealId: string) {
  const refresh = useRefreshDeal(dealId)
  return useMutation({ mutationFn: (runId: string) => cancelRun(runId), onSuccess: refresh })
}

export function useAddDocuments(dealId: string) {
  const refresh = useRefreshDeal(dealId)
  return useMutation({
    mutationFn: (input: { readonly files: readonly File[]; readonly kind: DocumentKind }) => addDocuments(dealId, input.files, input.kind),
    onSuccess: refresh,
  })
}
