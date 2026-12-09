import type { ReactNode } from 'react'

import { Badge } from '@/components/ui/badge'
import { formatDateTime, humanize } from '@/lib/format'

export interface VersionEntry {
  readonly version: number
  readonly status: string
  readonly created_at: string
}

interface VersionHistoryProps<T extends VersionEntry> {
  readonly label: string
  readonly versions: readonly T[]
  readonly describe: (version: T) => ReactNode
}

/** Published versions, newest first, read-only. */
export function VersionHistory<T extends VersionEntry>({ label, versions, describe }: VersionHistoryProps<T>) {
  if (versions.length === 0) return <p className="text-sm text-ink-muted">No versions published yet.</p>
  return (
    <ol aria-label={label} className="space-y-2">
      {versions.map((version) => (
        <li key={version.version}>
          <details className="rounded-lg border border-paper-line bg-paper px-4 py-2">
            <summary className="flex cursor-pointer items-center gap-2 text-sm">
              <span className="font-medium">Version {version.version}</span>
              <Badge tone={version.status === 'active' ? 'success' : 'neutral'}>{humanize(version.status)}</Badge>
              <span className="text-xs text-ink-muted">{formatDateTime(version.created_at)}</span>
            </summary>
            <div className="mt-2 text-sm">{describe(version)}</div>
          </details>
        </li>
      ))}
    </ol>
  )
}
