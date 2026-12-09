import type { Claim, FitReason, Memo } from '@/api/types'

/**
 * Memo sections, fit reasons and founder questions are typed loosely by the API
 * (`dict[str, Any]`). These readers keep only well-formed values, so a surprising shape
 * shows as missing text rather than a broken page.
 */

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string' && item.trim() !== '') : []
}

export interface CompanySnapshot {
  readonly name: string | null
  readonly website: string | null
  readonly oneLiner: string | null
  readonly stage: string | null
  readonly sector: string | null
  readonly geography: string | null
  readonly roundSizeUsd: number | null
}

export interface TriageSnapshot {
  readonly summary: string | null
  readonly company: CompanySnapshot
  readonly redFlags: readonly string[]
}

export function readSnapshot(memo: Memo): TriageSnapshot {
  const section = memo.sections[0]
  const company = isRecord(section) && isRecord(section.company) ? section.company : {}
  return {
    summary: isRecord(section) ? text(section.summary) : null,
    company: {
      name: text(company.name),
      website: text(company.website),
      oneLiner: text(company.one_liner),
      stage: text(company.stage),
      sector: text(company.sector),
      geography: text(company.geography),
      roundSizeUsd: typeof company.round_size_usd === 'number' ? company.round_size_usd : null,
    },
    redFlags: isRecord(section) ? strings(section.red_flags) : [],
  }
}

export interface MemoSection {
  readonly key: string
  readonly title: string
  readonly summary: string | null
}

export function readSections(memo: Memo): MemoSection[] {
  return memo.sections.filter(isRecord).flatMap((section) => {
    const key = text(section.key)
    return key ? [{ key, title: text(section.title) ?? key, summary: text(section.summary) }] : []
  })
}

export function readFitReasons(memo: { readonly fit_reasons: readonly unknown[] }): FitReason[] {
  return memo.fit_reasons.filter(isRecord).map((reason) => ({
    criterion: text(reason.criterion) ?? 'Criterion',
    assessment: text(reason.assessment) ?? 'unclear',
    explanation: text(reason.explanation) ?? '',
    citations: Array.isArray(reason.citations) ? (reason.citations as FitReason['citations']) : [],
  }))
}

export interface FounderQuestion {
  readonly question: string
  readonly about: string | null
  readonly fromConflict: boolean
}

export function readFounderQuestions(memo: Memo): FounderQuestion[] {
  return memo.founder_questions.filter(isRecord).flatMap((item) => {
    const question = text(item.question)
    return question ? [{ question, about: text(item.about), fromConflict: item.origin === 'conflict' }] : []
  })
}

export function claimsBySection(claims: readonly Claim[]): ReadonlyMap<string, readonly Claim[]> {
  return claims.reduce((groups, claim) => {
    const existing = groups.get(claim.section_key) ?? []
    return new Map(groups).set(claim.section_key, [...existing, claim])
  }, new Map<string, readonly Claim[]>())
}
