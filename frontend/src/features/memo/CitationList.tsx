import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/cn'
import { formatDate, humanize } from '@/lib/format'

import { useOpenSource } from '../sources/sourceViewerContext'
import type { CitationDisplay } from './citations'

function CitationItem({ citation }: { readonly citation: CitationDisplay }) {
  const openSource = useOpenSource()
  const disagrees = citation.stance === 'contradicts'
  const details = [
    citation.kind ? humanize(citation.kind) : null,
    citation.page !== null ? `Page ${citation.page}` : null,
    citation.retrievedAt ? `Retrieved ${formatDate(citation.retrievedAt)}` : null,
  ].filter(Boolean)
  return (
    <li data-stance={citation.stance}>
      <button
        type="button"
        onClick={() => openSource({ sourceId: citation.sourceId, charStart: citation.charStart, charEnd: citation.charEnd })}
        className={cn(
          'block w-full rounded border-l-4 bg-paper px-3 py-2 text-left hover:bg-paper-sunk',
          disagrees ? 'border-red-600 bg-red-50/60' : 'border-paper-line',
        )}
      >
        <span className="flex flex-wrap items-center gap-2">
          {disagrees ? <Badge tone="danger">Disagrees</Badge> : <Badge tone="neutral">Supports</Badge>}
          <span className="font-medium">{citation.title ?? 'Source'}</span>
          {citation.founderMaterial ? <Badge tone="neutral">Founder material</Badge> : null}
          {details.length > 0 ? <span className="text-xs text-ink-muted">{details.join(' · ')}</span> : null}
        </span>
        <q className="mt-1 block text-sm italic text-ink">{citation.quote}</q>
        <span className="sr-only">Open the source</span>
      </button>
    </li>
  )
}

export function CitationList({ citations, label }: { readonly citations: readonly CitationDisplay[]; readonly label: string }) {
  if (citations.length === 0) return <p className="text-sm text-ink-muted">No citations.</p>
  return (
    <ul aria-label={label} className="space-y-2">
      {citations.map((citation, index) => (
        <CitationItem key={`${citation.sourceId}-${citation.charStart}-${index}`} citation={citation} />
      ))}
    </ul>
  )
}
