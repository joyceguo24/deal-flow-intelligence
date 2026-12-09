import './zodConfig'

import type { z } from 'zod'

export type FieldErrors = Readonly<Record<string, string>>

export type Validation<T> =
  | { readonly ok: true; readonly data: T }
  | { readonly ok: false; readonly errors: FieldErrors }

/** Validate form input before it is sent. Returns the first message per field. */
export function validate<T>(schema: z.ZodType<T>, input: unknown): Validation<T> {
  const result = schema.safeParse(input)
  if (result.success) return { ok: true, data: result.data }
  const errors = result.error.issues.reduce<FieldErrors>((found, issue) => {
    const field = issue.path.map(String).join('.') || 'form'
    return field in found ? found : { ...found, [field]: issue.message }
  }, {})
  return { ok: false, errors }
}

/** Split a textarea into trimmed, non-empty lines. */
export function toLines(value: string): string[] {
  return value
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
}
