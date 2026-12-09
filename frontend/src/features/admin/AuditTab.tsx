import type { AuditEntry } from '@/api/types'
import { EmptyState, ErrorState, InlineError, LoadingState } from '@/components/PageStates'
import { Section } from '@/components/Section'
import { Button } from '@/components/ui/button'
import { Table, Td, Th } from '@/components/ui/table'
import { formatDateTime } from '@/lib/format'

import { useAudit } from './useAdmin'

function detailText(detail: Readonly<Record<string, unknown>>): string {
  return Object.entries(detail)
    .map(([key, value]) => `${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`)
    .join(' · ')
}

function AuditRow({ entry }: { readonly entry: AuditEntry }) {
  return (
    <tr>
      <Td className="whitespace-nowrap text-ink-muted">{formatDateTime(entry.created_at)}</Td>
      <Td className="font-mono text-xs">{entry.action}</Td>
      <Td>
        {entry.entity_type}
        {entry.entity_id ? <span className="block font-mono text-xs text-ink-muted">{entry.entity_id}</span> : null}
      </Td>
      <Td className="font-mono text-xs text-ink-muted">{entry.actor_id ?? 'System'}</Td>
      <Td className="text-xs">{detailText(entry.detail)}</Td>
    </tr>
  )
}

export function AuditTab() {
  const audit = useAudit()
  if (audit.isPending) return <LoadingState label="Loading the audit log…" />
  if (!audit.data) return <ErrorState error={audit.error} title="Could not load the audit log." onRetry={() => void audit.refetch()} />
  const entries = audit.data.pages.flat()
  if (entries.length === 0) return <EmptyState title="Nothing recorded yet" />
  return (
    <Section title="Audit log">
      <Table aria-label="Audit log">
        <thead>
          <tr>
            <Th>When</Th>
            <Th>Action</Th>
            <Th>Entity</Th>
            <Th>Actor</Th>
            <Th>Detail</Th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <AuditRow key={entry.id} entry={entry} />
          ))}
        </tbody>
      </Table>
      <InlineError error={audit.isFetchNextPageError ? audit.error : null} />
      {audit.hasNextPage ? (
        <Button variant="secondary" onClick={() => void audit.fetchNextPage()} disabled={audit.isFetchingNextPage}>
          {audit.isFetchingNextPage ? 'Loading…' : 'Older entries'}
        </Button>
      ) : null}
    </Section>
  )
}
