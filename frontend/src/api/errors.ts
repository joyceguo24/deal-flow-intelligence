/** The one error type thrown by the API client. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Readonly<Record<string, unknown>>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

export const NETWORK_ERROR_STATUS = 0

const GENERIC_MESSAGE = 'Something went wrong. Try again.'

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

const TOO_LARGE = 413
const GATEWAY_STATUSES: ReadonlySet<number> = new Set([502, 503, 504])

/** The message for a response that did not come from the API itself (for example the proxy). */
function fallbackMessage(status: number): string {
  if (status === TOO_LARGE) return 'That upload is too large.'
  if (GATEWAY_STATUSES.has(status)) return `The server is not available right now (${status}). Try again in a moment.`
  return `The server returned an error (${status}).`
}

/** Build an ApiError from a non-2xx response body, tolerating bodies that are not ours. */
export function toApiError(status: number, body: unknown): ApiError {
  const error = isRecord(body) && isRecord(body.error) ? body.error : null
  const fallback = fallbackMessage(status)
  if (!error) return new ApiError(status, 'error', fallback)
  const code = typeof error.code === 'string' ? error.code : 'error'
  const message = typeof error.message === 'string' && error.message ? error.message : fallback
  const details = isRecord(error.details) ? error.details : {}
  return new ApiError(status, code, message, details)
}

export function networkError(): ApiError {
  return new ApiError(
    NETWORK_ERROR_STATUS,
    'network_error',
    'Could not reach the server. Check your connection and try again.',
  )
}

function fieldMessages(details: Readonly<Record<string, unknown>>): readonly string[] {
  const fields = details.fields
  if (!Array.isArray(fields)) return []
  return fields
    .filter(isRecord)
    .filter((item) => typeof item.message === 'string')
    .map((item) => (typeof item.field === 'string' ? `${item.field}: ${item.message}` : `${item.message}`))
}

/** A user-readable message for anything thrown by a query or mutation. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const fields = fieldMessages(error.details)
    return fields.length > 0 ? `${error.message} ${fields.join('; ')}` : error.message
  }
  return GENERIC_MESSAGE
}

export function isUnauthenticated(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401
}
