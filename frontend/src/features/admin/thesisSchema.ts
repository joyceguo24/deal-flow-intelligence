import '@/lib/zodConfig'

import { z } from 'zod'

import type { ThesisCriteria } from '@/api/types'
import { toLines } from '@/lib/validation'

export const THESIS_STAGES = ['pre_seed', 'seed', 'series_a', 'series_b', 'growth'] as const

export const THESIS_STAGE_LABELS: Readonly<Record<(typeof THESIS_STAGES)[number], string>> = {
  pre_seed: 'Pre-seed',
  seed: 'Seed',
  series_a: 'Series A',
  series_b: 'Series B',
  growth: 'Growth',
}

const ITEM_MAX = 200

function lines(min: number, max: number, what: string) {
  return z
    .string()
    .transform(toLines)
    .pipe(
      z
        .array(z.string().max(ITEM_MAX, `Keep each line under ${ITEM_MAX} characters.`))
        .min(min, `Add at least ${min} ${what}, one per line.`)
        .max(max, `At most ${max} ${what}.`),
    )
}

const usd = (label: string) =>
  z
    .string()
    .trim()
    .regex(/^\d+$/, `Enter the ${label} as a whole number of dollars.`)
    .transform(Number)

export const thesisSchema = z
  .object({
    summary: z.string().trim().min(10, 'Write at least 10 characters.').max(1000, 'Keep the summary under 1000 characters.'),
    stages: z.array(z.enum(THESIS_STAGES)).min(1, 'Choose at least one stage.'),
    sectors: lines(1, 30, 'sector'),
    geographies: lines(1, 30, 'geography'),
    mustHaves: lines(0, 20, 'must-haves'),
    dealBreakers: lines(0, 20, 'deal-breakers'),
    checkMin: usd('minimum'),
    checkMax: usd('maximum'),
  })
  .refine((value) => value.checkMax >= value.checkMin, { path: ['checkMax'], message: 'The maximum must be at least the minimum.' })

export type ThesisForm = z.input<typeof thesisSchema>

export function toCriteria(data: z.output<typeof thesisSchema>): ThesisCriteria {
  return {
    summary: data.summary,
    stages: data.stages,
    sectors: data.sectors,
    geographies: data.geographies,
    must_haves: data.mustHaves,
    deal_breakers: data.dealBreakers,
    check_size: { min_usd: data.checkMin, max_usd: data.checkMax },
  }
}

function list(value: unknown): string {
  return Array.isArray(value) ? value.filter((item) => typeof item === 'string').join('\n') : ''
}

/** Prefill from the latest version's criteria (loosely typed by the API). */
export function initialThesisForm(criteria: Readonly<Record<string, unknown>> | undefined): ThesisForm {
  const size = (criteria?.check_size ?? {}) as Record<string, unknown>
  const stages = Array.isArray(criteria?.stages) ? criteria.stages : []
  return {
    summary: typeof criteria?.summary === 'string' ? criteria.summary : '',
    stages: THESIS_STAGES.filter((stage) => stages.includes(stage)),
    sectors: list(criteria?.sectors),
    geographies: list(criteria?.geographies),
    mustHaves: list(criteria?.must_haves),
    dealBreakers: list(criteria?.deal_breakers),
    checkMin: typeof size.min_usd === 'number' ? String(size.min_usd) : '',
    checkMax: typeof size.max_usd === 'number' ? String(size.max_usd) : '',
  }
}
