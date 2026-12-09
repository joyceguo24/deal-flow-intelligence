import type { ChatCitation } from '@/api/types'

import { readChatCitations } from './citationMarkers'
import { createSseParser, type SseEvent } from './sse'

export interface AnswerHandlers {
  readonly onToken: (text: string) => void
  readonly onCitations: (citations: ChatCitation[]) => void
  readonly onDone: (messageId: string | null) => void
  /** The server reported a failure in-band (it saved a failed answer). */
  readonly onError: (message: string) => void
  /** The stream closed without `done` or `error`, for example when the connection dropped. */
  readonly onIncomplete: (message: string) => void
}

const FALLBACK = 'The answer could not be completed. Try again in a moment.'
export const ENDED_EARLY = 'The answer stopped before it was complete. Try again.'

function parseData(data: string): unknown {
  try {
    return JSON.parse(data) as unknown
  } catch {
    return null
  }
}

function field(value: unknown, name: string): unknown {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>)[name] : undefined
}

/** Returns true when the event ends the answer. */
function dispatch(event: SseEvent, handlers: AnswerHandlers): boolean {
  const data = parseData(event.data)
  switch (event.event) {
    case 'token': {
      const text = field(data, 'text')
      if (typeof text === 'string') handlers.onToken(text)
      return false
    }
    case 'citations':
      handlers.onCitations(readChatCitations(data))
      return false
    case 'done': {
      const id = field(data, 'message_id')
      handlers.onDone(typeof id === 'string' ? id : null)
      return true
    }
    case 'error': {
      const message = field(data, 'message')
      handlers.onError(typeof message === 'string' && message ? message : FALLBACK)
      return true
    }
    default:
      return false
  }
}

/**
 * Read a chat answer stream to its end, calling the handlers as events arrive. A stream that
 * closes without `done` or `error` is reported as incomplete, so the UI never waits forever.
 */
export async function readAnswerStream(stream: ReadableStream<Uint8Array>, handlers: AnswerHandlers): Promise<void> {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  const parser = createSseParser()
  let finished = false
  const handle = (events: readonly SseEvent[]) => {
    events.forEach((event) => {
      if (!finished) finished = dispatch(event, handlers)
    })
  }
  for (let chunk = await reader.read(); !chunk.done; chunk = await reader.read()) {
    handle(parser.push(decoder.decode(chunk.value, { stream: true })))
  }
  handle(parser.push(decoder.decode()))
  handle(parser.flush())
  if (!finished) handlers.onIncomplete(ENDED_EARLY)
}
