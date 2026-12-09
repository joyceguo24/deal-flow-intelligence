import { useInfiniteQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'

import { listDeals, type DealFilters } from '@/api/deals'
import { queryKeys } from '@/api/queryKeys'
import type { DealPage, FitFilter } from '@/api/types'

import { isActiveStatus, STAGES } from '../deal/labels'

export const PIPELINE_POLL_MS = 10_000

export const FIT_FILTERS: readonly FitFilter[] = ['prioritize', 'consider', 'pass', 'untriaged']

function oneOf<T extends string>(value: string | null, allowed: readonly T[]): T | '' {
  return allowed.find((item) => item === value) ?? ''
}

export interface PipelineFilters {
  readonly fit: FitFilter | ''
  readonly stage: string
  readonly q: string
}

/** Filters live in the URL, so a filtered pipeline can be shared and survives a reload. */
export function usePipelineFilters() {
  const [params, setParams] = useSearchParams()
  const filters: PipelineFilters = {
    fit: oneOf(params.get('fit'), FIT_FILTERS),
    stage: oneOf(params.get('stage'), STAGES),
    q: params.get('q') ?? '',
  }
  const setFilter = (key: keyof PipelineFilters, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }
  return { filters, setFilter }
}

export function hasActiveRun(pages: readonly DealPage[] | undefined): boolean {
  return (pages ?? []).some((page) =>
    page.items.some((deal) => isActiveStatus(deal.triage_status) || isActiveStatus(deal.deep_status)),
  )
}

export function usePipeline(filters: DealFilters) {
  const key = { fit: filters.fit ?? '', stage: filters.stage ?? '', q: filters.q?.trim() ?? '' }
  return useInfiniteQuery({
    queryKey: queryKeys.dealList(key),
    queryFn: ({ pageParam, signal }) => listDeals(key, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    // Keep the pipeline fresh while triage or research is under way anywhere on it.
    refetchInterval: (query) => (hasActiveRun(query.state.data?.pages) ? PIPELINE_POLL_MS : false),
  })
}
