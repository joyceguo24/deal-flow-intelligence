import { Link } from 'react-router'

import type { DealListItem } from '@/api/types'
import { StatusBadge } from '@/components/StatusBadge'
import { Table, Td, Th } from '@/components/ui/table'
import { formatDate, humanize } from '@/lib/format'

import { FitBadge, FlagBadges } from '../deal/DealBadges'

function RunStatuses({ deal }: { readonly deal: DealListItem }) {
  if (!deal.triage_status && !deal.deep_status) return <span className="text-ink-faint">None yet</span>
  return (
    <div className="space-y-1">
      {deal.triage_status ? (
        <div className="flex items-center gap-1 text-xs text-ink-muted">
          Triage <StatusBadge status={deal.triage_status} />
        </div>
      ) : null}
      {deal.deep_status ? (
        <div className="flex items-center gap-1 text-xs text-ink-muted">
          Deep <StatusBadge status={deal.deep_status} />
        </div>
      ) : null}
    </div>
  )
}

function DealRow({ deal }: { readonly deal: DealListItem }) {
  return (
    <tr className="hover:bg-paper-sunk">
      <Td>
        <Link to={`/deals/${deal.id}`} className="font-medium text-brand hover:underline">
          {deal.name}
        </Link>
        <div className="text-xs text-ink-muted">{deal.domain}</div>
      </Td>
      <Td>
        <FitBadge label={deal.fit_label} />
      </Td>
      <Td>{humanize(deal.stage)}</Td>
      <Td>
        <RunStatuses deal={deal} />
      </Td>
      <Td>
        <FlagBadges flags={deal.flags} />
      </Td>
      <Td className="whitespace-nowrap text-ink-muted">{formatDate(deal.created_at)}</Td>
    </tr>
  )
}

export function DealsTable({ deals }: { readonly deals: readonly DealListItem[] }) {
  return (
    <Table aria-label="Deals">
      <thead>
        <tr>
          <Th>Company</Th>
          <Th>Fit</Th>
          <Th>Stage</Th>
          <Th>Runs</Th>
          <Th>Flags</Th>
          <Th>Received</Th>
        </tr>
      </thead>
      <tbody>
        {deals.map((deal) => (
          <DealRow key={deal.id} deal={deal} />
        ))}
      </tbody>
    </Table>
  )
}
