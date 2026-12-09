import type { Deal, RunSummary } from '@/api/types'
import { InlineError } from '@/components/PageStates'
import { Section } from '@/components/Section'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { formatDateTime, formatUsd, humanize } from '@/lib/format'

import { isActiveStatus } from './labels'
import { useCancelRun } from './useDeal'

function runNote(run: RunSummary): string | null {
  if (run.status === 'queued' || run.status === 'waiting_budget') {
    const waiting = run.status === 'waiting_budget' ? 'Waiting for budget' : 'Queued'
    return run.eta_minutes !== null && run.eta_minutes !== undefined ? `${waiting}, about ${run.eta_minutes} min` : waiting
  }
  if (run.status === 'running') return run.step ? `Running: ${humanize(run.step)}` : 'Running'
  return null
}

function RunRow({ run, onCancel, cancelling }: { readonly run: RunSummary; readonly onCancel: () => void; readonly cancelling: boolean }) {
  const note = runNote(run)
  return (
    <li className="flex flex-wrap items-center gap-3 border-b border-paper-line px-4 py-2 text-sm last:border-b-0" data-run-status={run.status}>
      <span className="w-20 font-medium">{run.tier === 'deep' ? 'Deep' : humanize(run.tier)}</span>
      <StatusBadge status={run.status} />
      {note ? <span className="text-ink-muted">{note}</span> : null}
      {run.error ? <span className="text-red-800">{run.error}</span> : null}
      <span className="ml-auto text-xs text-ink-muted">
        {formatDateTime(run.created_at)} · {formatUsd(run.cost_usd)}
      </span>
      {isActiveStatus(run.status) ? (
        <Button variant="secondary" size="sm" onClick={onCancel} disabled={cancelling}>
          Cancel
        </Button>
      ) : null}
    </li>
  )
}

export function RunPanel({ deal }: { readonly deal: Deal }) {
  const cancel = useCancelRun(deal.id)
  return (
    <Section title="Runs">
      {deal.runs.length === 0 ? (
        <p className="text-sm text-ink-muted">No runs yet.</p>
      ) : (
        <ul aria-label="Runs" className="rounded-lg border border-paper-line bg-paper">
          {deal.runs.map((run) => (
            <RunRow key={run.id} run={run} onCancel={() => cancel.mutate(run.id)} cancelling={cancel.isPending} />
          ))}
        </ul>
      )}
      <InlineError error={cancel.error} />
    </Section>
  )
}
