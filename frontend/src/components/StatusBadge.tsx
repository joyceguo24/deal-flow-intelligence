import { humanize } from '@/lib/format'
import { lookup } from '@/lib/lookup'

import { Badge, type BadgeTone } from './ui/badge'

const TONES: Readonly<Record<string, BadgeTone>> = {
  // Runs
  queued: 'neutral',
  waiting_budget: 'warning',
  running: 'info',
  succeeded: 'success',
  failed: 'danger',
  cancelled: 'neutral',
  // Documents
  received: 'neutral',
  parsed: 'success',
}

/** Status as text, with a tone as secondary decoration. */
export function StatusBadge({ status }: { readonly status: string }) {
  return <Badge tone={lookup(TONES, status) ?? 'neutral'}>{humanize(status)}</Badge>
}
