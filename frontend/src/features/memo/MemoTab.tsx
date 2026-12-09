import type { Memo } from '@/api/types'
import { EmptyState, ErrorState, LoadingState } from '@/components/PageStates'
import { Section } from '@/components/Section'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { formatDateTime } from '@/lib/format'

import { FitBadge } from '../deal/DealBadges'
import { ClaimList } from './ClaimCard'
import { claimsBySection, readFitReasons, readFounderQuestions, readSections } from './memoModel'
import { isNotFound, useDealMemo } from './useDealMemo'

function FounderQuestions({ memo }: { readonly memo: Memo }) {
  const questions = readFounderQuestions(memo)
  if (questions.length === 0) return <p className="text-sm text-ink-muted">No questions.</p>
  return (
    <ol aria-label="Founder questions" className="list-decimal space-y-2 pl-6 text-sm">
      {questions.map((item, index) => (
        <li key={`${index}-${item.question}`}>
          {item.question}
          {item.about ? <span className="ml-2 text-xs text-ink-muted">({item.about})</span> : null}
          {item.fromConflict ? (
            <Badge tone="warning" className="ml-2">
              Sources disagree
            </Badge>
          ) : null}
        </li>
      ))}
    </ol>
  )
}

function MemoHeader({ memo }: { readonly memo: Memo }) {
  const rationale = readFitReasons(memo)[0]?.explanation
  return (
    <div className="space-y-2 rounded-lg border border-paper-line bg-paper p-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-medium">Recommendation</span>
        <FitBadge label={memo.fit_label} />
        <span className="ml-auto text-xs text-ink-muted">
          {formatDateTime(memo.created_at)} · thesis version {memo.thesis_version ?? '—'} · template version {memo.template_version ?? '—'}
        </span>
      </div>
      {rationale ? <p className="text-sm">{rationale}</p> : null}
      {memo.dropped_claims > 0 ? (
        <p className="text-sm text-ink-muted">
          {memo.dropped_claims} {memo.dropped_claims === 1 ? 'claim was' : 'claims were'} left out because they could not be verified.
        </p>
      ) : null}
    </div>
  )
}

function DeepMemo({ memo }: { readonly memo: Memo }) {
  const grouped = claimsBySection(memo.claims)
  return (
    <div className="space-y-6">
      <MemoHeader memo={memo} />
      {readSections(memo).map((section) => (
        <Section key={section.key} title={section.title}>
          {section.summary ? <p className="text-sm leading-relaxed">{section.summary}</p> : null}
          <ClaimList claims={grouped.get(section.key) ?? []} emptyText="No verified claims in this section." />
        </Section>
      ))}
      <Section title="Questions for the founders">
        <FounderQuestions memo={memo} />
      </Section>
    </div>
  )
}

interface MemoTabProps {
  readonly dealId: string
  /** Shown when no deep memo exists yet. */
  readonly onRunDeep: () => void
  readonly runDisabled: boolean
}

export function MemoTab({ dealId, onRunDeep, runDisabled }: MemoTabProps) {
  const memo = useDealMemo(dealId, 'deep')
  if (memo.isPending) return <LoadingState label="Loading the memo…" />
  if (isNotFound(memo.error)) {
    return (
      <EmptyState title="No investment memo yet">
        <p>Deep research reads the web and the data room, then writes a memo where every claim is checked against its sources.</p>
        <Button className="mt-3" onClick={onRunDeep} disabled={runDisabled}>
          Run deep research
        </Button>
      </EmptyState>
    )
  }
  if (memo.isError) return <ErrorState error={memo.error} title="Could not load the memo." onRetry={() => void memo.refetch()} />
  return <DeepMemo memo={memo.data} />
}
