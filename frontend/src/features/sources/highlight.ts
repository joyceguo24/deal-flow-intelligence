export interface HighlightParts {
  readonly before: string
  readonly match: string
  readonly after: string
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}

/**
 * Split a source's text around the cited range [start, end). Offsets out of range are clamped,
 * and a missing or reversed range yields no match, so a bad offset never breaks the viewer.
 */
export function splitHighlight(text: string, start: number | null | undefined, end: number | null | undefined): HighlightParts {
  if (typeof start !== 'number' || typeof end !== 'number' || !Number.isFinite(start) || !Number.isFinite(end)) {
    return { before: text, match: '', after: '' }
  }
  const from = clamp(Math.floor(start), 0, text.length)
  const to = clamp(Math.floor(end), from, text.length)
  return { before: text.slice(0, from), match: text.slice(from, to), after: text.slice(to) }
}

/**
 * The 1-based page that contains a character offset. `pageStarts` lists where each page
 * begins; text before the first listed start counts as page 1. Null when the source has no
 * pages (web pages, plain text).
 */
export function pageAt(pageStarts: readonly number[], offset: number | null | undefined): number | null {
  if (pageStarts.length === 0 || typeof offset !== 'number') return null
  const index = pageStarts.reduce((found, start, i) => (start <= offset ? i : found), 0)
  return index + 1
}
