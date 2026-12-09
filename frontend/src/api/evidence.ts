import { request } from './client'
import type { FeedbackInput, Source } from './types'

export function getSource(sourceId: string, signal?: AbortSignal): Promise<Source> {
  return request<Source>(`/sources/${encodeURIComponent(sourceId)}`, { signal })
}

export function putFeedback(claimId: string, input: FeedbackInput): Promise<void> {
  return request<void>(`/claims/${encodeURIComponent(claimId)}/feedback`, { method: 'PUT', json: input })
}
