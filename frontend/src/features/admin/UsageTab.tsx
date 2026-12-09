import type { Usage } from '@/api/types'
import { ErrorState, LoadingState } from '@/components/PageStates'
import { Section } from '@/components/Section'
import { Table, Td, Th } from '@/components/ui/table'
import { formatPercent, formatUsd, humanize } from '@/lib/format'

import { useUsage } from './useAdmin'

function SpendMeter({ usage }: { readonly usage: Usage }) {
  const spend = Number(usage.month_spend_usd)
  const budget = Number(usage.monthly_budget_usd)
  const share = budget > 0 ? Math.min(spend / budget, 1) : 0
  return (
    <div className="space-y-2 rounded-lg border border-paper-line bg-paper p-4">
      <p className="text-sm">
        <span className="text-2xl font-semibold">{formatUsd(spend)}</span> <span className="text-ink-muted">of {formatUsd(budget)} this month</span>
      </p>
      <div role="meter" aria-label="Share of the monthly budget spent" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)} className="h-2 overflow-hidden rounded bg-paper-sunk">
        <div className={share >= 0.9 ? 'h-full bg-red-600' : 'h-full bg-brand'} style={{ width: `${share * 100}%` }} />
      </div>
    </div>
  )
}

function RunsByTier({ usage }: { readonly usage: Usage }) {
  const tiers = Object.keys(usage.runs_by_tier)
  if (tiers.length === 0) return <p className="text-sm text-ink-muted">No completed runs this month.</p>
  return (
    <Table aria-label="Runs by tier">
      <thead>
        <tr>
          <Th>Tier</Th>
          <Th>Completed runs</Th>
          <Th>Average cost</Th>
        </tr>
      </thead>
      <tbody>
        {tiers.map((tier) => (
          <tr key={tier}>
            <Td>{humanize(tier)}</Td>
            <Td>{usage.runs_by_tier[tier]}</Td>
            <Td>{formatUsd(usage.average_cost_by_tier[tier])}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  )
}

function Feedback({ counts }: { readonly counts: Readonly<Record<string, number>> }) {
  const entries = Object.entries(counts)
  if (entries.length === 0) return <p className="text-sm text-ink-muted">No feedback yet.</p>
  return (
    <dl className="grid grid-cols-4 gap-3">
      {entries.map(([verdict, count]) => (
        <div key={verdict} className="rounded-lg border border-paper-line bg-paper p-3">
          <dt className="text-xs text-ink-muted">{humanize(verdict)}</dt>
          <dd className="text-lg font-semibold">{count}</dd>
        </div>
      ))}
    </dl>
  )
}

export function UsageTab() {
  const usage = useUsage()
  if (usage.isPending) return <LoadingState label="Loading usage…" />
  if (!usage.data) return <ErrorState error={usage.error} title="Could not load usage." onRetry={() => void usage.refetch()} />
  return (
    <div className="space-y-8">
      <Section title="Spend">
        <SpendMeter usage={usage.data} />
      </Section>
      <Section title="Runs">
        <RunsByTier usage={usage.data} />
      </Section>
      <Section title="Citation quality">
        <p className="text-sm">
          Citation failure rate this month: <span className="font-semibold">{formatPercent(usage.data.citation_failure_rate)}</span>
          <span className="block text-xs text-ink-muted">Share of quotes the model gave that could not be found in the source (they are dropped).</span>
        </p>
      </Section>
      <Section title="Analyst feedback">
        <Feedback counts={usage.data.feedback_counts} />
      </Section>
    </div>
  )
}
