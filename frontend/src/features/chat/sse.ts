/** One server-sent event: its name (default "message") and its data lines joined by "\n". */
export interface SseEvent {
  readonly event: string
  readonly data: string
}

export interface SseParser {
  /** Feed the next piece of text; returns the events it completed. */
  push(chunk: string): SseEvent[]
  /** The stream ended: return a last event that had no trailing blank line, if any. */
  flush(): SseEvent[]
}

interface Pending {
  readonly event: string
  readonly data: readonly string[]
}

const EMPTY: Pending = { event: '', data: [] }

function readField(line: string): [string, string] {
  const colon = line.indexOf(':')
  if (colon === -1) return [line, '']
  const value = line.slice(colon + 1)
  return [line.slice(0, colon), value.startsWith(' ') ? value.slice(1) : value]
}

function applyLine(pending: Pending, line: string): Pending {
  if (line.startsWith(':')) return pending // a comment, such as a keep-alive
  const [field, value] = readField(line)
  if (field === 'event') return { ...pending, event: value }
  if (field === 'data') return { ...pending, data: [...pending.data, value] }
  return pending // id, retry and unknown fields are not used here
}

function toEvent(pending: Pending): SseEvent | null {
  if (pending.data.length === 0) return null
  return { event: pending.event || 'message', data: pending.data.join('\n') }
}

/**
 * A parser for the `text/event-stream` format that tolerates any chunking: an event, a line,
 * or a "\r\n" pair may be split across chunks. Events end at a blank line.
 */
export function createSseParser(): SseParser {
  let buffer = ''
  let pending: Pending = EMPTY

  const takeLines = (final: boolean): SseEvent[] => {
    const events: SseEvent[] = []
    // A trailing "\r" may be the first half of "\r\n": wait for the next chunk unless final.
    const pattern = /\r\n|\n|\r(?!$)/
    for (let match = pattern.exec(buffer); match; match = pattern.exec(buffer)) {
      const line = buffer.slice(0, match.index)
      buffer = buffer.slice(match.index + match[0].length)
      if (line === '') {
        const event = toEvent(pending)
        if (event) events.push(event)
        pending = EMPTY
      } else {
        pending = applyLine(pending, line)
      }
    }
    if (final && buffer.endsWith('\r')) buffer = buffer.slice(0, -1)
    return events
  }

  return {
    push(chunk) {
      buffer += chunk
      return takeLines(false)
    },
    flush() {
      const events = takeLines(true)
      if (buffer) pending = applyLine(pending, buffer)
      buffer = ''
      const last = toEvent(pending)
      pending = EMPTY
      return last ? [...events, last] : events
    },
  }
}
