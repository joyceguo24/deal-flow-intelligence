import { useId, useState } from 'react'

import type { Claim } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/cn'

import { CitationList } from './CitationList'
import { fromClaimCitation } from './citations'
import { ClaimFeedback } from './ClaimFeedback'
import { ClaimStatusBadge } from './ClaimStatusBadge'

function citationToggleLabel(open: boolean, count: number, disagreeing: number): string {
  const noun = count === 1 ? 'citation' : 'citations'
  const extra = disagreeing > 0 ? ` (${disagreeing} disagree${disagreeing === 1 ? 's' : ''})` : ''
  return `${open ? 'Hide' : 'Show'} ${count} ${noun}${extra}`
}

export function ClaimCard({ claim }: { readonly claim: Claim }) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const conflicting = claim.status === 'conflicting'
  const disagreeing = claim.citations.filter((citation) => citation.stance === 'contradicts').length
  return (
    <article
      aria-label={claim.text}
      data-claim-id={claim.id}
      className={cn('space-y-2 rounded-lg border bg-paper p-4', conflicting ? 'border-amber-400 ring-1 ring-amber-300' : 'border-paper-line')}
    >
      <p className="text-sm text-ink">{claim.text}</p>
      <div className="flex flex-wrap items-center gap-2">
        <ClaimStatusBadge status={claim.status} />
        {claim.reviewer_verdict === 'supported' ? (
          <Badge tone="success" title="A second model reviewed this claim against its sources and found it supported.">
            ✓ Reviewed
          </Badge>
        ) : null}
        {claim.reviewer_verdict === 'unsupported' ? (
          <Badge tone="warning" title="A second model doubted this claim. It is kept because its sources disagree: check both.">
            Reviewer doubts
          </Badge>
        ) : null}
        {claim.high_stakes ? <Badge tone="info">High stakes</Badge> : null}
        {claim.normalized_value ? <span className="text-xs text-ink-muted">{claim.normalized_value}</span> : null}
        {claim.citations.length > 0 ? (
          <Button variant="link" size="sm" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen(!open)}>
            {citationToggleLabel(open, claim.citations.length, disagreeing)}
          </Button>
        ) : (
          <span className="text-xs text-ink-muted">No citations</span>
        )}
      </div>
      {open ? (
        <div id={panelId}>
          <CitationList citations={claim.citations.map(fromClaimCitation)} label="Citations" />
        </div>
      ) : null}
      <ClaimFeedback claimId={claim.id} current={claim.my_feedback} />
    </article>
  )
}

export function ClaimList({ claims, emptyText }: { readonly claims: readonly Claim[]; readonly emptyText: string }) {
  if (claims.length === 0) return <p className="text-sm text-ink-muted">{emptyText}</p>
  return (
    <div className="space-y-3">
      {claims.map((claim) => (
        <ClaimCard key={claim.id} claim={claim} />
      ))}
    </div>
  )
}
