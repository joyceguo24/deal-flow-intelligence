import type { components } from './schema'

type Schemas = components['schemas']

export type User = Schemas['UserOut']
export type Me = Schemas['MeOut']
export type LoginInput = Schemas['LoginIn']
export type UserCreateInput = Schemas['UserCreate']
export type UserUpdateInput = Schemas['UserUpdate']

export type DealListItem = Schemas['DealListItem']
export type DealPage = Schemas['DealPage']
export type Deal = Schemas['DealOut']
export type DealUpdateInput = Schemas['DealUpdate']
export type DealDocument = Schemas['DocumentOut']
export type RunSummary = Schemas['RunSummary']
export type Run = Schemas['RunOut']
export type RunCreated = Schemas['RunCreated']
export type SubmitResult = Schemas['SubmitOut']

export type Memo = Schemas['MemoOut']
export type Claim = Schemas['ClaimView']
export type Citation = Schemas['CitationView']
export type Source = Schemas['SourceOut']
export type FeedbackInput = Schemas['FeedbackIn']
export type FeedbackVerdict = FeedbackInput['verdict']

export type Conversation = Schemas['ConversationOut']
export type ConversationDetail = Schemas['ConversationDetail']
export type Message = Schemas['MessageOut']

export type Thesis = Schemas['ThesisOut']
export type ThesisCriteria = Schemas['ThesisCriteria']
export type Template = Schemas['TemplateOut']
export type TemplateSection = Schemas['TemplateSection']
export type FirmSettings = Schemas['FirmSettingsOut']
export type FirmSettingsInput = Schemas['FirmSettingsIn']
export type Usage = Schemas['UsageOut']
export type AuditEntry = Schemas['AuditOut']

/** Values the API sends as plain strings; these unions name them. */
export type FitLabel = 'prioritize' | 'consider' | 'pass'
export type FitFilter = FitLabel | 'untriaged'
export type DealStage = NonNullable<DealUpdateInput['stage']>
export type DocumentKind = 'deck' | 'data_room' | 'call_notes' | 'other'
export type ClaimStatus = 'corroborated' | 'single_source' | 'founder_reported' | 'conflicting' | 'unverified'

/** One entry of `fit_reasons` (typed loosely by the API; read defensively). */
export interface FitReason {
  readonly criterion: string
  readonly assessment: string
  readonly explanation: string
  readonly citations: readonly ReasonCitation[]
}

/** A citation stored on a fit reason. It carries no source title; the viewer loads it. */
export interface ReasonCitation {
  readonly source_id: string
  readonly stance: string
  readonly quote: string
  readonly char_start: number
  readonly char_end: number
  readonly page: number | null
}

/** One citation of a chat answer (the `citations` event, and stored messages). */
export interface ChatCitation {
  readonly key: string
  readonly quote: string
  readonly verified: boolean
  readonly source_id: string | null
  readonly title: string | null
  readonly page: number | null
  readonly char_start: number | null
  readonly char_end: number | null
}
