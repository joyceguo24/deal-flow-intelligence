import { Tooltip } from '@/components/Tooltip'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/cn'
import { humanize } from '@/lib/format'
import { lookup } from '@/lib/lookup'

import { CLAIM_STATUS } from './claimLabels'

/** The evidence status of a claim, with its meaning on hover or focus. "Conflicting" stands out. */
export function ClaimStatusBadge({ status }: { readonly status: string }) {
  const info = lookup(CLAIM_STATUS, status)
  const conflicting = status === 'conflicting'
  return (
    <Tooltip text={info?.description ?? 'Status not recognised'}>
      <Badge
        tone={info?.tone ?? 'neutral'}
        data-status={status}
        className={cn(conflicting && 'border-amber-500 bg-amber-100 font-semibold text-amber-950')}
      >
        {conflicting ? <span aria-hidden="true">⚠ </span> : null}
        {info?.label ?? humanize(status)}
      </Badge>
    </Tooltip>
  )
}
