import type { BadgeTone } from '@/components/ui/badge'
import type { DealStage, DocumentKind, FitLabel } from '@/api/types'

export const FIT_LABELS: Readonly<Record<FitLabel, string>> = {
  prioritize: 'Prioritize',
  consider: 'Consider',
  pass: 'Pass',
}

export const FIT_TONES: Readonly<Record<FitLabel, BadgeTone>> = {
  prioritize: 'success',
  consider: 'info',
  pass: 'neutral',
}

export const STAGES: readonly DealStage[] = ['new', 'screening', 'diligence', 'passed', 'invested']

export const STAGE_LABELS: Readonly<Record<DealStage, string>> = {
  new: 'New',
  screening: 'Screening',
  diligence: 'Diligence',
  passed: 'Passed',
  invested: 'Invested',
}

export const DOCUMENT_KINDS: readonly DocumentKind[] = ['deck', 'data_room', 'call_notes', 'other']

export const DOCUMENT_KIND_LABELS: Readonly<Record<DocumentKind, string>> = {
  deck: 'Deck',
  data_room: 'Data room',
  call_notes: 'Call notes',
  other: 'Other',
}

/** Known deal flags, in plain language. Unknown flags are shown humanized. */
export const FLAG_LABELS: Readonly<Record<string, { readonly label: string; readonly tone: BadgeTone }>> = {
  hidden_text: { label: 'Hidden text in deck', tone: 'warning' },
  domain_unresolved: { label: 'Domain not resolved', tone: 'warning' },
}

export const ACCEPTED_EXTENSIONS: readonly string[] = ['.pdf', '.pptx', '.docx', '.txt', '.md']

/** Run statuses that mean work is still to come; pages poll while any run is in one. */
export const ACTIVE_RUN_STATUSES: ReadonlySet<string> = new Set(['queued', 'running', 'waiting_budget'])

export function isActiveStatus(status: string | null | undefined): boolean {
  return typeof status === 'string' && ACTIVE_RUN_STATUSES.has(status)
}
