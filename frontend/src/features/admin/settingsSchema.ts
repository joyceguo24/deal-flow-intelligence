import '@/lib/zodConfig'

import { z } from 'zod'

import type { FirmSettings, FirmSettingsInput } from '@/api/types'

const BUDGET_MAX = 1_000_000
const RETENTION_MIN = 30
const RETENTION_MAX = 3650
const URL_MAX = 500
const SECRET_MIN = 16
const SECRET_MAX = 200

export const settingsSchema = z.object({
  budget: z
    .string()
    .trim()
    .regex(/^\d+(\.\d{1,2})?$/, 'Enter an amount in dollars, such as 500 or 499.50.')
    .refine((value) => Number(value) <= BUDGET_MAX, `The budget can be at most $${BUDGET_MAX.toLocaleString('en-US')}.`),
  autoDeep: z.boolean(),
  retention: z
    .string()
    .trim()
    .refine((value) => value === '' || (/^\d+$/.test(value) && Number(value) >= RETENTION_MIN && Number(value) <= RETENTION_MAX), `Enter a whole number of days from ${RETENTION_MIN} to ${RETENTION_MAX}, or leave it empty to keep everything.`),
  crmUrl: z
    .string()
    .trim()
    .max(URL_MAX, 'That address is too long.')
    .refine((value) => value === '' || /^https:\/\/[^\s/]+\.[^\s]+$/.test(value), 'The webhook address must start with https://.'),
  crmSecret: z
    .string()
    .refine((value) => value === '' || (value.length >= SECRET_MIN && value.length <= SECRET_MAX), `The signing secret must be ${SECRET_MIN} to ${SECRET_MAX} characters.`),
})

export type SettingsForm = z.infer<typeof settingsSchema>

export function initialSettingsForm(settings: FirmSettings): SettingsForm {
  return {
    budget: String(Number(settings.monthly_budget_usd)),
    autoDeep: settings.auto_deep_on_prioritize,
    retention: settings.retention_days === null ? '' : String(settings.retention_days),
    crmUrl: settings.crm_url ?? '',
    crmSecret: '',
  }
}

/** Only what changed. The secret is write-only: sent when typed, never read back. */
export function settingsChanges(form: SettingsForm, settings: FirmSettings): Partial<FirmSettingsInput> {
  const retention = form.retention === '' ? null : Number(form.retention)
  return {
    ...(Number(form.budget) !== Number(settings.monthly_budget_usd) ? { monthly_budget_usd: form.budget } : {}),
    ...(form.autoDeep !== settings.auto_deep_on_prioritize ? { auto_deep_on_prioritize: form.autoDeep } : {}),
    ...(retention !== settings.retention_days ? (retention === null ? { clear_retention: true } : { retention_days: retention }) : {}),
    ...(form.crmUrl !== '' && form.crmUrl !== settings.crm_url ? { crm_url: form.crmUrl } : {}),
    ...(form.crmSecret !== '' ? { crm_secret: form.crmSecret } : {}),
  }
}
