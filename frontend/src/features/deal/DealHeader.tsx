import type { Deal, DealStage } from '@/api/types'
import { InlineError } from '@/components/PageStates'
import { Select } from '@/components/ui/input'
import { lookup } from '@/lib/lookup'

import { FitBadge, FlagBadges } from './DealBadges'
import { STAGE_LABELS, STAGES } from './labels'
import { useUpdateStage } from './useDeal'

function StageSelect({ deal }: { readonly deal: Deal }) {
  const update = useUpdateStage(deal.id)
  const known = lookup(STAGE_LABELS, deal.stage) !== undefined
  return (
    <div className="flex items-center gap-2">
      <label htmlFor="deal-stage" className="text-sm text-ink-muted">
        Stage
      </label>
      <Select
        id="deal-stage"
        className="w-40"
        value={deal.stage}
        disabled={update.isPending}
        onChange={(event) => update.mutate(event.target.value as DealStage)}
      >
        {known ? null : <option value={deal.stage}>{deal.stage}</option>}
        {STAGES.map((stage) => (
          <option key={stage} value={stage}>
            {STAGE_LABELS[stage]}
          </option>
        ))}
      </Select>
      <InlineError error={update.error} />
    </div>
  )
}

export function DealHeader({ deal }: { readonly deal: Deal }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-xl font-semibold">{deal.name}</h1>
          <FitBadge label={deal.fit_label} />
          <FlagBadges flags={deal.flags} />
        </div>
        <p className="text-sm text-ink-muted">{deal.domain}</p>
        {deal.summary ? <p className="max-w-3xl text-sm">{deal.summary}</p> : null}
      </div>
      <StageSelect deal={deal} />
    </div>
  )
}
