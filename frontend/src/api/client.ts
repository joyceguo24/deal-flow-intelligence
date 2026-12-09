import { networkError, toApiError } from './errors'

export const API_BASE = '/api/v1'
const CSRF_HEADER = 'X-Requested-With'
const CSRF_VALUE = 'vci'

/** Sent on every request. The API refuses any non-GET request without it (CSRF guard). */
export const CSRF_HEADERS: Readonly<Record<string, string>> = { [CSRF_HEADER]: CSRF_VALUE }

/** An array becomes a repeated parameter (`status=open&status=edited`). */
type QueryValue = string | number | boolean | readonly string[] | null | undefined

export interface RequestOptions {
  readonly method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  readonly query?: Readonly<Record<string, QueryValue>>
  /** Sent as JSON. */
  readonly json?: unknown
  /** Sent as multipart/form-data; the browser sets the boundary. */
  readonly form?: FormData
  /** Extra headers, such as Idempotency-Key. */
  readonly headers?: Readonly<Record<string, string>>
  readonly signal?: AbortSignal
}

export function buildUrl(path: string, query?: Readonly<Record<string, QueryValue>>): string {
  const params = new URLSearchParams()
  Object.entries(query ?? {}).forEach(([key, value]) => {
    if (Array.isArray(value)) value.forEach((item: string) => params.append(key, item))
    else if (value !== null && value !== undefined && value !== '') params.set(key, String(value))
  })
  const search = params.toString()
  return `${API_BASE}${path}${search ? `?${search}` : ''}`
}

function buildInit(options: RequestOptions): RequestInit {
  const base = { ...CSRF_HEADERS, Accept: 'application/json', ...options.headers }
  const headers = options.json === undefined ? base : { ...base, 'Content-Type': 'application/json' }
  const body = options.json === undefined ? options.form : JSON.stringify(options.json)
  return {
    method: options.method ?? 'GET',
    credentials: 'same-origin',
    headers,
    body,
    signal: options.signal,
  }
}

export async function readBody(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined
  const text = await response.text()
  if (!text) return undefined
  try {
    return JSON.parse(text) as unknown
  } catch {
    return undefined
  }
}

export async function send(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init)
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'AbortError') throw cause
    throw networkError()
  }
}

/**
 * The single entry point for API calls. Same-origin, cookie session, and the CSRF header on
 * every request. Throws ApiError for any non-2xx response or network failure.
 */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await send(buildUrl(path, options.query), buildInit(options))
  const body = await readBody(response)
  if (!response.ok) throw toApiError(response.status, body)
  return body as T
}
