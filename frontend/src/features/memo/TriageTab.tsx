import type { Memo } from '@/api/types'
import { EmptyState, ErrorState, LoadingState } from '@/components/PageStates'
import { Section } from '@/components/Section'
import { formatDateTime, formatUsdWhole } from '@/lib/format'
import { safeExternalUrl } from '@/lib/safeNavigation'

import { FitBadge } from '../deal/DealBadges'
import { ClaimList } from './ClaimCard'
import { FitReasons } from './FitReasons'
import { readFitReasons, readSnapshot, type CompanySnapshot } from './memoModel'
import { isNotFound, useDealMemo } from './useDealMemo'

function SnapshotFacts({ company }: { readonly company: CompanySnapshot }) {
  const website = safeExternalUrl(company.website)
  const rows: readonly [string, string | null][] = [
    ['Stage', company.stage],
    ['Sector', company.sector],
    ['Geography', company.geography],
    ['Raising', company.roundSizeUsd !== null ? formatUsdWhole(company.roundSizeUsd) : null],
  ]
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-ink-muted">{label}</dt>
          <dd>{value ?? 'Not stated'}</dd>
        </div>
      ))}
      <dt className="text-ink-muted">Website</dt>
      <dd>
        {website ? (
          <a href={website} target="_blank" rel="noopener noreferrer" className="text-brand hover:underline">
            {company.website}
          </a>
        ) : (
          (company.website ?? 'Not stated')
        )}
      </dd>
    </dl>
  )
}

function RedFlags({ flags }: { readonly flags: readonly string[] }) {
  if (flags.length === 0) return <p className="text-sm text-ink-muted">None noted.</p>
  return (
    <ul aria-label="Red flags" className="list-disc space-y-1 rounded-lg border border-red-200 bg-red-50 p-4 pl-8 text-sm text-red-950">
      {flags.map((flag, index) => (
        <li key={`${index}-${flag}`}>{flag}</li>
      ))}
    </ul>
  )
}

function TriageMemo({ memo }: { readonly memo: Memo }) {
  const snapshot = readSnapshot(memo)
  return (
    <div className="space-y-6">
      <Section title="Company snapshot">
        <div className="space-y-3 rounded-lg border border-paper-line bg-paper p-4">
          <div className="flex items-center gap-2">
            <span className="font-medium">{snapshot.company.name ?? 'Unnamed company'}</span>
            <FitBadge label={memo.fit_label} />
          </div>
          {snapshot.company.oneLiner ? <p className="text-sm">{snapshot.company.oneLiner}</p> : null}
          <SnapshotFacts company={snapshot.company} />
        </div>
      </Section>
      <Section title="Red flags">
        <RedFlags flags={snapshot.redFlags} />
      </Section>
      <Section title="Fit with the thesis">
        <FitReasons reasons={readFitReasons(memo)} />
      </Section>
      <Section title="Key facts">
        <ClaimList claims={memo.claims} emptyText="No key facts could be verified." />
      </Section>
      <p className="text-xs text-ink-muted">
        Triage of {formatDateTime(memo.created_at)}
        {memo.thesis_version !== null ? ` · thesis version ${memo.thesis_version}` : ''}
        {memo.dropped_claims > 0 ? ` · ${memo.dropped_claims} facts were left out because they could not be verified` : ''}
      </p>
    </div>
  )
}

export function TriageTab({ dealId }: { readonly dealId: string }) {
  const memo = useDealMemo(dealId, 'triage')
  if (memo.isPending) return <LoadingState label="Loading the triage…" />
  if (isNotFound(memo.error)) {
    return <EmptyState title="No triage yet">Triage runs when documents are read. This page updates when it is ready.</EmptyState>
  }
  if (memo.isError) return <ErrorState error={memo.error} title="Could not load the triage." onRetry={() => void memo.refetch()} />
  return <TriageMemo memo={memo.data} />
}
