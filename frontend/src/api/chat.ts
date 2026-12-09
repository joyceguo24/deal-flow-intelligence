import { buildUrl, CSRF_HEADERS, readBody, request, send } from './client'
import { toApiError } from './errors'
import type { Conversation, ConversationDetail } from './types'

export function listConversations(dealId: string, signal?: AbortSignal): Promise<Conversation[]> {
  return request<Conversation[]>(`/deals/${encodeURIComponent(dealId)}/conversations`, { signal })
}

export function createConversation(dealId: string): Promise<Conversation> {
  return request<Conversation>(`/deals/${encodeURIComponent(dealId)}/conversations`, { method: 'POST' })
}

export function getConversation(conversationId: string, signal?: AbortSignal): Promise<ConversationDetail> {
  return request<ConversationDetail>(`/conversations/${encodeURIComponent(conversationId)}`, { signal })
}

/**
 * POST a question and return the open `text/event-stream` body. A refusal before the stream
 * starts (validation, rate limit, CSRF) arrives as an ApiError with the server's message.
 */
export async function openMessageStream(
  conversationId: string,
  content: string,
  signal?: AbortSignal,
): Promise<ReadableStream<Uint8Array>> {
  const response = await send(buildUrl(`/conversations/${encodeURIComponent(conversationId)}/messages`), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { ...CSRF_HEADERS, Accept: 'text/event-stream', 'Content-Type': 'application/json' },
    body: JSON.stringify({ content }),
    signal,
  })
  if (!response.ok) throw toApiError(response.status, await readBody(response))
  if (!response.body) throw toApiError(response.status, undefined)
  return response.body
}
