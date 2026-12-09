import { useState } from 'react'

import type { FitReason } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { lookup } from '@/lib/lookup'

import { ASSESSMENT } from './claimLabels'
import { CitationList } from './CitationList'
import { fromReasonCitation, type CitationDisplay } from './citations'

function FitReasonItem({ reason }: { readonly reason: FitReason }) {
  const [open, setOpen] = useState(false)
  const assessment = lookup(ASSESSMENT, reason.assessment) ?? { label: reason.assessment, tone: 'neutral' as const }
  const citations = reason.citations.map(fromReasonCitation).filter((c): c is CitationDisplay => c !== null)
  return (
    <li className="space-y-2 rounded-lg border border-paper-line bg-paper p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{reason.criterion}</span>
        <Badge tone={assessment.tone}>{assessment.label}</Badge>
      </div>
      {reason.explanation ? <p className="text-sm text-ink">{reason.explanation}</p> : null}
      {citations.length > 0 ? (
        <>
          <Button variant="link" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? 'Hide' : 'Show'} {citations.length} {citations.length === 1 ? 'citation' : 'citations'}
          </Button>
          {open ? <CitationList citations={citations} label={`Citations for ${reason.criterion}`} /> : null}
        </>
      ) : null}
    </li>
  )
}

export function FitReasons({ reasons }: { readonly reasons: readonly FitReason[] }) {
  if (reasons.length === 0) return <p className="text-sm text-ink-muted">No fit reasons were given.</p>
  return (
    <ul aria-label="Fit reasons" className="space-y-3">
      {reasons.map((reason, index) => (
        <FitReasonItem key={`${reason.criterion}-${index}`} reason={reason} />
      ))}
    </ul>
  )
}
