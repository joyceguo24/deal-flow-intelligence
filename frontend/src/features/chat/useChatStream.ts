import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { openMessageStream } from '@/api/chat'
import { errorMessage } from '@/api/errors'
import { queryKeys } from '@/api/queryKeys'
import type { ChatCitation } from '@/api/types'

import { readAnswerStream } from './streamAnswer'

/** The turn in flight: the question as sent, and the answer as it streams in. */
export interface LiveTurn {
  readonly question: string
  readonly answer: string
  readonly citations: readonly ChatCitation[]
  readonly status: 'streaming' | 'failed'
  readonly error: string | null
}

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export function useChatStream(dealId: string, conversationId: string) {
  const queryClient = useQueryClient()
  const [turn, setTurn] = useState<LiveTurn | null>(null)
  const controller = useRef<AbortController | null>(null)

  useEffect(() => () => controller.current?.abort(), [])

  const update = (change: (current: LiveTurn) => LiveTurn) => setTurn((current) => (current ? change(current) : current))
  const fail = (message: string) => update((current) => ({ ...current, status: 'failed', error: message }))
  const reload = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.conversation(conversationId) }),
      queryClient.invalidateQueries({ queryKey: queryKeys.conversations(dealId) }),
    ])

  const send = async (question: string): Promise<void> => {
    controller.current?.abort()
    const abort = new AbortController()
    controller.current = abort
    setTurn({ question, answer: '', citations: [], status: 'streaming', error: null })
    // Once the server has stored the answer (or its failure), the stored message replaces the live one.
    let stored = false
    try {
      const stream = await openMessageStream(conversationId, question, abort.signal)
      await readAnswerStream(stream, {
        onToken: (text) => update((current) => ({ ...current, answer: current.answer + text })),
        onCitations: (citations) => update((current) => ({ ...current, citations })),
        onDone: () => {
          stored = true
        },
        onError: () => {
          stored = true
        },
        onIncomplete: fail,
      })
    } catch (error) {
      if (isAbort(error)) return
      fail(errorMessage(error))
    }
    await reload()
    if (stored && !abort.signal.aborted) setTurn(null)
  }

  return { turn, send, sending: turn?.status === 'streaming', dismiss: () => setTurn(null) }
}
