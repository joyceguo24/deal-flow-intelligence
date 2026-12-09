import type { ChatCitation } from '@/api/types'

/** The inline citation the chat model writes: [K3: "exact words"] (straight or curly quotes). */
const MARKER = /\[(K\d+):\s*["“]([\s\S]+?)["”]\]/g

export type AnswerPart =
  | { readonly type: 'text'; readonly text: string }
  | {
      readonly type: 'citation'
      /** 1-based position among the answer's citations, as shown on the chip. */
      readonly number: number
      readonly key: string
      readonly quote: string
    }

/** Split an answer into text and citation markers, in order. */
export function parseCitationMarkers(answer: string): AnswerPart[] {
  const parts: AnswerPart[] = []
  let last = 0
  let number = 0
  for (const match of answer.matchAll(MARKER)) {
    const index = match.index ?? 0
    if (index > last) parts.push({ type: 'text', text: answer.slice(last, index) })
    number += 1
    parts.push({ type: 'citation', number, key: match[1] ?? '', quote: match[2] ?? '' })
    last = index + match[0].length
  }
  if (last < answer.length) parts.push({ type: 'text', text: answer.slice(last) })
  return parts
}

/**
 * The checked citation for the n-th marker. The server checks markers in order, so the n-th
 * entry matches when its key agrees; otherwise fall back to the first entry with the same key.
 */
export function citationFor(
  citations: readonly ChatCitation[],
  part: Extract<AnswerPart, { type: 'citation' }>,
): ChatCitation | null {
  const byOrder = citations[part.number - 1]
  if (byOrder && byOrder.key === part.key) return byOrder
  return citations.find((citation) => citation.key === part.key) ?? null
}

/** Stored messages carry citations as loose JSON; keep well-formed entries only. */
export function readChatCitations(value: unknown): ChatCitation[] {
  if (!Array.isArray(value)) return []
  return value.flatMap((item: unknown) => {
    if (typeof item !== 'object' || item === null) return []
    const raw = item as Record<string, unknown>
    if (typeof raw.key !== 'string') return []
    const num = (field: unknown) => (typeof field === 'number' ? field : null)
    const str = (field: unknown) => (typeof field === 'string' ? field : null)
    return [
      {
        key: raw.key,
        quote: str(raw.quote) ?? '',
        verified: raw.verified === true,
        source_id: str(raw.source_id),
        title: str(raw.title),
        page: num(raw.page),
        char_start: num(raw.char_start),
        char_end: num(raw.char_end),
      },
    ]
  })
}
