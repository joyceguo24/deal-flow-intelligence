import { useMutation, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { putFeedback } from '@/api/evidence'
import { queryKeys } from '@/api/queryKeys'
import type { FeedbackInput, FeedbackVerdict, Memo } from '@/api/types'
import { InlineError } from '@/components/PageStates'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/input'
import { cn } from '@/lib/cn'

import { FEEDBACK_OPTIONS } from './claimLabels'

const NOTE_MAX = 2000

/** Record my verdict in every cached memo that holds this claim (immutably). */
function rememberVerdict(queryClient: QueryClient, claimId: string, verdict: FeedbackVerdict): void {
  queryClient.setQueriesData<Memo>({ queryKey: queryKeys.allMemos }, (memo) =>
    memo
      ? { ...memo, claims: memo.claims.map((claim) => (claim.id === claimId ? { ...claim, my_feedback: verdict } : claim)) }
      : memo,
  )
}

function useFeedback(claimId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: FeedbackInput) => putFeedback(claimId, input),
    onSuccess: (_, input) => rememberVerdict(queryClient, claimId, input.verdict),
  })
}

interface ClaimFeedbackProps {
  readonly claimId: string
  readonly current: string | null | undefined
}

export function ClaimFeedback({ claimId, current }: ClaimFeedbackProps) {
  const feedback = useFeedback(claimId)
  const [noteOpen, setNoteOpen] = useState(false)
  const [note, setNote] = useState('')
  const tooLong = note.length > NOTE_MAX
  const send = (verdict: FeedbackVerdict) => {
    if (tooLong) return
    feedback.mutate({ verdict, note: note.trim() || null })
  }
  return (
    <div className="space-y-2">
      <div role="group" aria-label="Your feedback on this claim" className="flex flex-wrap items-center gap-1">
        {FEEDBACK_OPTIONS.map((option) => (
          <Button
            key={option.verdict}
            size="sm"
            variant="secondary"
            aria-pressed={current === option.verdict}
            disabled={feedback.isPending}
            onClick={() => send(option.verdict)}
            className={cn('h-7', current === option.verdict && 'border-brand bg-brand-soft text-brand')}
          >
            {option.label}
          </Button>
        ))}
        <Button size="sm" variant="link" aria-expanded={noteOpen} onClick={() => setNoteOpen(!noteOpen)} className="ml-2">
          {noteOpen ? 'Hide note' : 'Add a note'}
        </Button>
      </div>
      {noteOpen ? (
        <Textarea
          aria-label="Note for your feedback (optional)"
          aria-invalid={tooLong}
          placeholder="Optional: what is wrong or missing? Sent with your next verdict."
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      ) : null}
      {tooLong ? <InlineError error={`Keep the note under ${NOTE_MAX} characters.`} /> : null}
      <InlineError error={feedback.error} />
    </div>
  )
}
