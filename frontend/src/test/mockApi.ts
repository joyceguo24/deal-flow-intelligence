import { vi, type Mock } from 'vitest'

/** A tiny fetch mock for unit tests: route by "METHOD /path" (without the /api/v1 prefix). */

export interface MockRequest {
  readonly method: string
  readonly path: string
  readonly query: URLSearchParams
  readonly json: unknown
  readonly form: FormData | null
  readonly headers: Readonly<Record<string, string>>
  readonly credentials: RequestCredentials | undefined
}

export interface MockReply {
  readonly __reply: true
  readonly status: number
  readonly body: unknown
}

type Result = MockReply | Promise<unknown> | unknown
export type Handler = Result | ((request: MockRequest) => Result)
export type Routes = Readonly<Record<string, Handler>>

export function reply(status: number, body?: unknown): MockReply {
  return { __reply: true, status, body }
}

export function apiError(status: number, message: string, code = 'error', details: Record<string, unknown> = {}): MockReply {
  return reply(status, { error: { code, message, details } })
}

/** A response that never arrives, for asserting loading states. */
export function pending(): Promise<never> {
  return new Promise<never>(() => {})
}

/** Answer with each value in turn, repeating the last one. */
export function sequence(...values: readonly unknown[]): () => unknown {
  let index = 0
  return () => {
    const value = values[Math.min(index, values.length - 1)]
    index += 1
    return value
  }
}

function isReply(value: unknown): value is MockReply {
  return typeof value === 'object' && value !== null && '__reply' in value
}

function toResponse(value: unknown): Response {
  // A route may answer with a ready Response, for example a file download.
  if (value instanceof Response) return value
  const { status, body } = isReply(value) ? value : { status: 200, body: value }
  if (status === 204 || body === undefined) return new Response(null, { status: body === undefined && status === 200 ? 204 : status })
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function toRequest(input: RequestInfo | URL, init: RequestInit = {}): MockRequest {
  const url = new URL(String(input), 'http://localhost')
  const body = init.body
  return {
    method: (init.method ?? 'GET').toUpperCase(),
    path: url.pathname.replace(/^\/api\/v1/, ''),
    query: url.searchParams,
    json: typeof body === 'string' ? (JSON.parse(body) as unknown) : undefined,
    form: body instanceof FormData ? body : null,
    headers: { ...(init.headers as Record<string, string> | undefined) },
    credentials: init.credentials,
  }
}

export interface MockApi {
  readonly fetch: Mock
  readonly calls: readonly MockRequest[]
  callsTo(key: string): readonly MockRequest[]
}

export function mockApi(routes: Routes): MockApi {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = toRequest(input, init)
    const key = `${request.method} ${request.path}`
    if (!(key in routes)) return toResponse(apiError(500, `No mock for ${key}`, 'unmocked'))
    const handler = routes[key]
    const result = typeof handler === 'function' ? (handler as (r: MockRequest) => Result)(request) : handler
    return toResponse(await result)
  })
  vi.stubGlobal('fetch', fetchMock)
  const recorded = (): readonly MockRequest[] => fetchMock.mock.calls.map(([input, init]) => toRequest(input, init))
  return {
    fetch: fetchMock,
    get calls() {
      return recorded()
    },
    callsTo: (key) => recorded().filter((call) => `${call.method} ${call.path}` === key),
  }
}
