const DATE_TIME = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const DATE = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })
const USD = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2 })
const USD_WHOLE = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
const PERCENT = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 1 })

const BYTES_PER_MB = 1024 * 1024
export const EMPTY = '—'

function toDate(iso: string | null | undefined): Date | null {
  if (!iso) return null
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatDateTime(iso: string | null | undefined): string {
  const date = toDate(iso)
  return date ? DATE_TIME.format(date) : EMPTY
}

export function formatDate(iso: string | null | undefined): string {
  const date = toDate(iso)
  return date ? DATE.format(date) : EMPTY
}

/** Money arrives as a decimal string (or a number). */
export function formatUsd(value: string | number | null | undefined): string {
  const amount = typeof value === 'string' ? Number(value) : value
  return typeof amount === 'number' && Number.isFinite(amount) ? USD.format(amount) : EMPTY
}

export function formatUsdWhole(value: number | null | undefined): string {
  return typeof value === 'number' && Number.isFinite(value) ? USD_WHOLE.format(value) : EMPTY
}

export function formatPercent(value: number | null | undefined): string {
  return typeof value === 'number' && Number.isFinite(value) ? PERCENT.format(value) : EMPTY
}

export function formatMegabytes(bytes: number): string {
  return `${(bytes / BYTES_PER_MB).toFixed(1)} MB`
}

/** "data_room" -> "Data room". */
export function humanize(value: string): string {
  const words = value.replaceAll('_', ' ').trim()
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : EMPTY
}
