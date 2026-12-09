import type { BadgeTone } from '@/components/ui/badge'
import type { FeedbackVerdict } from '@/api/types'

export interface StatusInfo {
  readonly label: string
  /** Plain-language meaning, shown as a tooltip. */
  readonly description: string
  readonly tone: BadgeTone
}

export const CLAIM_STATUS: Readonly<Record<string, StatusInfo>> = {
  corroborated: { label: 'Corroborated', description: 'Two or more independent sources agree', tone: 'success' },
  single_source: { label: 'Single source', description: 'One independent source', tone: 'info' },
  founder_reported: { label: 'Founder reported', description: "Only the company's own materials", tone: 'neutral' },
  conflicting: { label: 'Conflicting', description: 'Sources disagree', tone: 'warning' },
  unverified: { label: 'Unverified', description: 'Nothing found', tone: 'neutral' },
}

export const FEEDBACK_OPTIONS: readonly { readonly verdict: FeedbackVerdict; readonly label: string }[] = [
  { verdict: 'correct', label: 'Correct' },
  { verdict: 'incorrect', label: 'Incorrect' },
  { verdict: 'unsupported', label: 'Unsupported' },
  { verdict: 'missing_context', label: 'Missing context' },
]

export const ASSESSMENT: Readonly<Record<string, { readonly label: string; readonly tone: BadgeTone }>> = {
  meets: { label: 'Meets', tone: 'success' },
  misses: { label: 'Misses', tone: 'danger' },
  unclear: { label: 'Unclear', tone: 'neutral' },
}
