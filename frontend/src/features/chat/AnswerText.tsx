import type { ChatCitation } from '@/api/types'
import { cn } from '@/lib/cn'

import { useOpenSource } from '../sources/sourceViewerContext'
import { citationFor, parseCitationMarkers, type AnswerPart } from './citationMarkers'

type CitationPart = Extract<AnswerPart, { type: 'citation' }>

function chipTitle(part: CitationPart, citation: ChatCitation | null, pending: boolean): string {
  if (pending) return `Checking citation ${part.number}…`
  const where = citation?.title ? ` from ${citation.title}${citation.page ? `, page ${citation.page}` : ''}` : ''
  return citation?.verified ? `Verified quote${where}: “${citation.quote}”` : `Unverified: the quote “${part.quote}” was not found in the source`
}

function CitationChip({ part, citation, pending }: { readonly part: CitationPart; readonly citation: ChatCitation | null; readonly pending: boolean }) {
  const openSource = useOpenSource()
  const verified = citation?.verified === true
  const canOpen = Boolean(citation?.source_id)
  const title = chipTitle(part, citation, pending)
  return (
    <button
      type="button"
      title={title}
      aria-label={`Citation ${part.number}: ${title}`}
      disabled={!canOpen}
      data-verified={pending ? 'pending' : String(verified)}
      onClick={() =>
        citation?.source_id &&
        openSource({ sourceId: citation.source_id, charStart: citation.char_start, charEnd: citation.char_end })
      }
      className={cn(
        'mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded px-1 align-text-top text-[11px] font-semibold',
        pending && 'border border-paper-line bg-paper-sunk text-ink-faint',
        !pending && verified && 'bg-brand text-white hover:bg-brand-hover',
        !pending && !verified && 'border border-dashed border-amber-500 bg-amber-50 text-amber-900',
        !canOpen && 'cursor-default',
      )}
    >
      {part.number}
      {!pending && !verified ? <span className="ml-0.5 font-normal">unverified</span> : null}
    </button>
  )
}

interface AnswerTextProps {
  readonly text: string
  readonly citations: readonly ChatCitation[]
  /** True while the answer streams and its citations have not been checked yet. */
  readonly pending?: boolean
}

/** An answer as text nodes, with each [K3: "…"] marker shown as a numbered chip. */
export function AnswerText({ text, citations, pending = false }: AnswerTextProps) {
  return (
    <p className="whitespace-pre-wrap text-sm leading-relaxed">
      {parseCitationMarkers(text).map((part, index) =>
        part.type === 'text' ? (
          <span key={index}>{part.text}</span>
        ) : (
          <CitationChip key={index} part={part} citation={pending ? null : citationFor(citations, part)} pending={pending} />
        ),
      )}
    </p>
  )
}
