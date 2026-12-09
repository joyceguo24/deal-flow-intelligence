import { Badge } from '@/components/ui/badge'
import { humanize } from '@/lib/format'
import { lookup } from '@/lib/lookup'

import { FIT_LABELS, FIT_TONES, FLAG_LABELS } from './labels'

export function FitBadge({ label }: { readonly label: string | null | undefined }) {
  if (!label) return <Badge tone="neutral">Untriaged</Badge>
  return <Badge tone={lookup(FIT_TONES, label) ?? 'neutral'}>{lookup(FIT_LABELS, label) ?? humanize(label)}</Badge>
}

export function FlagBadges({ flags }: { readonly flags: readonly string[] }) {
  if (flags.length === 0) return null
  return (
    <span className="flex flex-wrap gap-1">
      {flags.map((flag) => {
        const known = lookup(FLAG_LABELS, flag)
        return (
          <Badge key={flag} tone={known?.tone ?? 'warning'}>
            {known?.label ?? humanize(flag)}
          </Badge>
        )
      })}
    </span>
  )
}
