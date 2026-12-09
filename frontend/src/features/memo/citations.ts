import type { Citation, ReasonCitation } from '@/api/types'

/** A citation as the UI shows it, whether it came with a claim or with a fit reason. */
export interface CitationDisplay {
  readonly sourceId: string
  readonly title: string | null
  readonly kind: string | null
  readonly page: number | null
  readonly retrievedAt: string | null
  readonly founderMaterial: boolean
  readonly stance: string
  readonly quote: string
  readonly charStart: number
  readonly charEnd: number
}

export function fromClaimCitation(citation: Citation): CitationDisplay {
  return {
    sourceId: citation.source_id,
    title: citation.source_title,
    kind: citation.source_kind,
    page: citation.page,
    retrievedAt: citation.retrieved_at,
    founderMaterial: citation.founder_material,
    stance: citation.stance,
    quote: citation.quote,
    charStart: citation.char_start,
    charEnd: citation.char_end,
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Fit-reason citations are untyped JSON; keep only well-formed ones. */
export function fromReasonCitation(value: unknown): CitationDisplay | null {
  if (!isRecord(value) || typeof value.source_id !== 'string' || typeof value.quote !== 'string') return null
  const citation = value as unknown as ReasonCitation
  return {
    sourceId: citation.source_id,
    title: null,
    kind: null,
    page: typeof citation.page === 'number' ? citation.page : null,
    retrievedAt: null,
    founderMaterial: false,
    stance: typeof citation.stance === 'string' ? citation.stance : 'supports',
    quote: citation.quote,
    charStart: Number(citation.char_start) || 0,
    charEnd: Number(citation.char_end) || 0,
  }
}
